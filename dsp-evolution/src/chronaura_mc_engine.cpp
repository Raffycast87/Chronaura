// ChronAura multichannel Engine (MC-ENG-01). SEPARATE binary from the
// qualified stereo chronaura_engine: different main, different DSP core
// (dsp_mc.hpp), different config keys, different status file, different
// systemd unit. The two engines are mutually exclusive (Conflicts= in the
// units and Studio-side refusal to start one while the other runs).
//
// Shared, unmodified contracts: ca::audio backend (channels already
// configurable in OpenRequest), ca::engine::EngineRuntime (channels already
// in EngineRuntimeConfig), pack_s32_samples_le() container packing.
// No stereo file is touched by this binary's construction.
//
// Scope: PCM multichannel on ONE ALSA device (single clock), extended by
// MC-ENG-02 multi-device follower sync: playback_devices[0] is the master
// (capture pace), devices 1..N are ASRC followers fed through bounded rings
// (dsp_mc_follower.hpp) whose XRUN/faults are isolated (silence+realign),
// never stopping the master. No FIR oversampling, no DSD/DoP, no compressed
// decoding in this binary. Capture is the same channel count as playback
// (matrix operates in the device channel space).
#include "audio_backend.hpp"
#include "dsp_mc.hpp"
#include "dsp_mc_follower.hpp"

#include <array>
#include <atomic>
#include <cerrno>
#include <chrono>
#include <csignal>
#include <cstdio>
#include <cmath>
#include <cstring>
#include <deque>
#include <fstream>
#include <memory>
#include <string>
#include <vector>

namespace {

volatile std::sig_atomic_t g_stop = 0;
void on_signal(int) noexcept { g_stop = 1; }

std::string trim(const std::string& s) {
    const std::size_t a = s.find_first_not_of(" \t\r\n");
    if (a == std::string::npos) return "";
    const std::size_t b = s.find_last_not_of(" \t\r\n");
    return s.substr(a, b - a + 1);
}

// Minimal key=value config reader (same conventions as the stereo engine
// config: "key = value" lines, '#' comments). Unknown keys are ignored so
// the MC engine never fails on stereo-only keys and vice versa.
struct McEngineConfig {
    std::string capture_device = "default";
    std::string playback_device = "default";
    unsigned sample_rate = 48000;
    unsigned period_frames = 1024;
    unsigned buffer_frames = 8192;
    // Multichannel block (validated fail-closed by parse_mc_block()).
    std::string mc_block;  // raw "mc = ..." value, empty when absent
    bool stereo_keys_present = false;
};

std::string value_of(const std::string& line) {
    const std::size_t eq = line.find('=');
    std::string v = eq == std::string::npos ? "" : trim(line.substr(eq + 1));
    if (v.size() >= 2 && v.front() == '"' && v.back() == '"')
        v = v.substr(1, v.size() - 2);
    return v;
}

bool load_config(const std::string& path, McEngineConfig& cfg, std::string& err) {
    std::ifstream in(path);
    if (!in) { err = "impossibile aprire config: " + path; return false; }
    std::string line;
    while (std::getline(in, line)) {
        const std::string t = trim(line);
        if (t.empty() || t[0] == '#') continue;
        const std::size_t eq = t.find('=');
        if (eq == std::string::npos) continue;
        const std::string key = trim(t.substr(0, eq));
        const std::string val = value_of(t);
        if (key == "mc_capture_device") cfg.capture_device = val;
        else if (key == "mc_playback_device") cfg.playback_device = val;
        else if (key == "mc_sample_rate") cfg.sample_rate = static_cast<unsigned>(std::stoul(val));
        else if (key == "mc_period_frames") cfg.period_frames = static_cast<unsigned>(std::stoul(val));
        else if (key == "mc_buffer_frames") cfg.buffer_frames = static_cast<unsigned>(std::stoul(val));
        else if (key == "mc") cfg.mc_block = val;
        else if (key == "path_mode" || key == "output_mode" || key == "filter" ||
                 key == "dsd_modulator" || key == "eq")
            cfg.stereo_keys_present = true;
    }
    err.clear();
    return true;
}

// Parse the "mc" block: tokens separated by ';', key=value pairs, e.g.
//   mc = channels=6; crossover_hz=80; bass_management=1; lfe_gain_db=-3;
//        ch3_delay=12; downmix=stereo
// Fail-closed: unknown token, malformed pair or out-of-range value aborts
// startup with a readable reason. No defaults are silently invented for
// missing required keys (channels is required).
// MC-PATCH-01 physical binding: logical output -> hardware slot on the
// single playback device. -1 = unassigned (silent, declared by config).
// MC-ENG-02 multi-device: per-logical (device_index, slot); device 0 is
// the master clock, devices 1..N are ASRC followers (dsp_mc_follower.hpp).
struct McOutputAssignment {
    bool enabled = false;
    std::string endpoint;
    std::array<int, ca::mc::MC_MAX_OUT_CHANNELS> hw_of_logical{};
    // Multi-device form (empty = legacy single-device behaviour).
    std::vector<std::string> devices;  // index 0 = master
    std::array<int, ca::mc::MC_MAX_OUT_CHANNELS> dev_of_logical{};
    std::array<int, ca::mc::MC_MAX_OUT_CHANNELS> dev_channels{};  // per-device ch count
    McOutputAssignment() {
        hw_of_logical.fill(-1);
        dev_of_logical.fill(-1);
    }
};

bool parse_mc_block(const McEngineConfig& cfg, ca::mc::McConfig& mc,
                    McOutputAssignment& oa, std::string& err) {
    if (cfg.mc_block.empty()) {
        err = "MC: blocco 'mc' assente nella configurazione; channels e' richiesto";
        return false;
    }
    long channels = -1;
    double crossover_hz = 80.0;
    bool bass_management = false;
    bool downmix_stereo = false;
    double lfe_gain_db = 0.0;
    long output_channels = -1;
    double matrix_high[ca::mc::MC_MAX_OUT_CHANNELS][ca::mc::MC_MAX_IN_CHANNELS]{};
    double matrix_low[ca::mc::MC_MAX_OUT_CHANNELS][ca::mc::MC_MAX_IN_CHANNELS]{};
    bool matrix_seen = false;
    bool matrix_low_seen = false;
    std::string playback_endpoint;
    std::vector<std::string> playback_devices;  // MC-ENG-02, 0 = master
    std::array<int, ca::mc::MC_MAX_OUT_CHANNELS> oa_map{};
    std::array<int, ca::mc::MC_MAX_OUT_CHANNELS> oa_dev_map{};
    bool oa_seen = false;
    oa_map.fill(-1);
    oa_dev_map.fill(-1);
    std::array<double, ca::mc::MC_MAX_IN_CHANNELS> gains{};
    std::array<std::size_t, ca::mc::MC_MAX_IN_CHANNELS> delays{};
    gains.fill(0.0);
    delays.fill(0);
    const auto fail = [&err](const std::string& msg) { err = "MC: " + msg; return false; };
    std::size_t pos = 0;
    while (pos <= cfg.mc_block.size()) {
        const std::size_t semi = cfg.mc_block.find(';', pos);
        const std::string tok = trim(cfg.mc_block.substr(
            pos, semi == std::string::npos ? std::string::npos : semi - pos));
        pos = semi == std::string::npos ? cfg.mc_block.size() + 1 : semi + 1;
        if (tok.empty()) continue;
        const std::size_t eq = tok.find('=');
        if (eq == std::string::npos) return fail("token senza '=': " + tok);
        const std::string key = trim(tok.substr(0, eq));
        const std::string val = trim(tok.substr(eq + 1));
        try {
            if (key == "channels") channels = std::stol(val);
            else if (key == "crossover_hz") crossover_hz = std::stod(val);
            else if (key == "bass_management") bass_management = (val == "1" || val == "true");
            else if (key == "downmix") {
                if (val != "stereo") return fail("downmix non supportato: " + val);
                downmix_stereo = true;
            } else if (key == "playback_endpoint") {
                if (val.empty()) return fail("playback_endpoint vuoto");
                if (!playback_devices.empty())
                    return fail("playback_endpoint e playback_devices alternativi");
                playback_endpoint = val;
            } else if (key == "playback_devices") {
                // MC-ENG-02: ep0|ep1|... (index 0 = master clock), max 8.
                if (!playback_endpoint.empty() || !playback_devices.empty())
                    return fail("playback_devices duplicato o alternativo a playback_endpoint");
                if (val.empty()) return fail("playback_devices vuoto");
                std::size_t p = 0;
                while (true) {
                    const std::size_t bar = val.find('|', p);
                    const std::string ep = trim(val.substr(
                        p, bar == std::string::npos ? std::string::npos : bar - p));
                    if (ep.empty()) return fail("playback_devices: endpoint vuoto");
                    playback_devices.push_back(ep);
                    if (bar == std::string::npos) break;
                    p = bar + 1;
                }
                if (playback_devices.size() < 2 ||
                    playback_devices.size() > ca::mc::MC_MAX_OUT_CHANNELS)
                    return fail("playback_devices: attesi 2..8 endpoint (0=master)");
                for (std::size_t i = 0; i < playback_devices.size(); ++i)
                    for (std::size_t j = i + 1; j < playback_devices.size(); ++j)
                        if (playback_devices[i] == playback_devices[j])
                            return fail("playback_devices: endpoint duplicato");
            } else if (key.rfind("oa", 0) == 0 && key.size() > 2) {
                // MC-PATCH-01: oa<logical>=<hw_slot>; MC-ENG-02 multi-device:
                // oa<logical>=<device_index>.<hw_slot>. The '<dev>.' form
                // requires playback_devices and is duplicate-checked per
                // (device, slot) pair.
                const long idx = std::stol(key.substr(2));
                if (idx < 0 || idx >= static_cast<long>(ca::mc::MC_MAX_OUT_CHANNELS))
                    return fail("indice oa fuori range: " + key);
                const std::size_t dot = val.find('.');
                if (dot != std::string::npos) {
                    const long dev = std::stol(val.substr(0, dot));
                    const long slot = std::stol(val.substr(dot + 1));
                    if (dev < 0 ||
                        dev >= static_cast<long>(playback_devices.size()))
                        return fail("device oa fuori range: " + key);
                    if (slot < 0 || slot >= static_cast<long>(ca::mc::MC_MAX_OUT_CHANNELS))
                        return fail("slot oa fuori range: " + key);
                    for (std::size_t i = 0; i < oa_map.size(); ++i)
                        if (oa_map[i] == static_cast<int>(slot) &&
                            static_cast<int>(i) >= 0 &&
                            oa_dev_map[i] == static_cast<int>(dev))
                            return fail("slot oa duplicato: " + key);
                    oa_map[static_cast<std::size_t>(idx)] = static_cast<int>(slot);
                    oa_dev_map[static_cast<std::size_t>(idx)] = static_cast<int>(dev);
                } else {
                    const long slot = std::stol(val);
                    if (slot < 0 || slot >= static_cast<long>(ca::mc::MC_MAX_OUT_CHANNELS))
                        return fail("slot oa fuori range: " + key);
                    for (int s : oa_map)
                        if (s == static_cast<int>(slot))
                            return fail("slot oa duplicato: " + key);
                    oa_map[static_cast<std::size_t>(idx)] = static_cast<int>(slot);
                    oa_dev_map[static_cast<std::size_t>(idx)] = 0;
                }
                oa_seen = true;
            } else if (key == "lfe_gain_db") lfe_gain_db = std::stod(val);
            else if (key == "output_channels") {
                output_channels = std::stol(val);
            } else if ((key.rfind("mh", 0) == 0 || key.rfind("ml", 0) == 0) &&
                     key.find('_') != std::string::npos) {
                // MC-ROUTE-01 explicit matrix tokens: mh<row>_<col>=v (high)
                // and ml<row>_<col>=v (low). Indices range-checked now;
                // final shape is validated after channels/output are known.
                const bool is_low = (key[1] == 'l');
                const std::size_t us = key.find('_');
                const long row = std::stol(key.substr(2, us - 2));
                const long col = std::stol(key.substr(us + 1));
                if (row < 0 || row >= static_cast<long>(ca::mc::MC_MAX_OUT_CHANNELS) ||
                    col < 0 || col >= static_cast<long>(ca::mc::MC_MAX_IN_CHANNELS))
                    return fail("indice matrice fuori range: " + key);
                const double v = std::stod(val);
                if (!std::isfinite(v) || v < -4.0 || v > 4.0)
                    return fail("coefficiente matrice fuori range: " + key);
                if (is_low) {
                    matrix_low[row][col] = v;
                    matrix_low_seen = true;
                } else {
                    matrix_high[row][col] = v;
                }
                matrix_seen = true;
            }
            if (false) {  // (chain anchor kept for the ch*_delay branch below)
            } else if (key.rfind("ch", 0) == 0 && key.size() > 6 &&
                     key.compare(key.size() - 6, 6, "_delay") == 0) {
                const long idx = std::stol(key.substr(2, key.size() - 8));
                if (idx < 0 || idx >= static_cast<long>(ca::mc::MC_MAX_IN_CHANNELS))
                    return fail("indice canale ritardo fuori range: " + key);
                const long d = std::stol(val);
                if (d < 0) return fail("ritardo negativo: " + key);
                delays[static_cast<std::size_t>(idx)] = static_cast<std::size_t>(d);
            } else if (key.rfind("ch", 0) == 0 && key.size() > 6 &&
                       key.compare(key.size() - 6, 6, "_gain_db") == 0) {
                const long idx = std::stol(key.substr(2, key.size() - 8));
                if (idx < 0 || idx >= static_cast<long>(ca::mc::MC_MAX_IN_CHANNELS))
                    return fail("indice canale gain fuori range: " + key);
                gains[static_cast<std::size_t>(idx)] = std::stod(val);
            } else {
                return fail("chiave sconosciuta nel blocco mc: " + key);
            }
        } catch (const std::exception&) {
            return fail("valore non valido per chiave: " + key);
        }
    }
    if (channels <= 0) return fail("channels mancante o non positivo");
    if (channels == 2) {
        // Explicit refusal: 2 channels belong to the stereo engine. This
        // binary never silently substitutes the stereo path.
        return fail("channels=2: usa chronaura_engine (stereo qualificato); "
                    "il motore MC richiede channels>=3");
    }
    if (channels < 3 || channels > static_cast<long>(ca::mc::MC_MAX_IN_CHANNELS))
        return fail("channels fuori range supportato (3..8)");
    if (matrix_seen) {
        // MC-ROUTE-01: explicit validated matrices from the Control Plane.
        // output_channels is required; the crossover split is enabled iff
        // low-band coefficients are present. Factory topologies below are
        // mutually exclusive with matrix tokens (fail-closed).
        if (bass_management || downmix_stereo)
            return fail("token matrice incompatibili con bass_management/downmix");
        if (output_channels < 1 ||
            output_channels > static_cast<long>(ca::mc::MC_MAX_OUT_CHANNELS))
            return fail("output_channels mancante o fuori range (1..8) per matrice esplicita");
        if (channels > static_cast<long>(ca::mc::MC_MAX_IN_CHANNELS) ||
            channels < 1)
            return fail("channels fuori range per matrice esplicita");
        for (long r = 0; r < output_channels; ++r)
            for (long c = channels; c < static_cast<long>(ca::mc::MC_MAX_IN_CHANNELS); ++c)
                if (matrix_high[r][c] != 0.0 || matrix_low[r][c] != 0.0)
                    return fail("coefficiente matrice oltre channels dichiarato");
        for (long r = output_channels; r < static_cast<long>(ca::mc::MC_MAX_OUT_CHANNELS); ++r)
            for (long c = 0; c < static_cast<long>(ca::mc::MC_MAX_IN_CHANNELS); ++c)
                if (matrix_high[r][c] != 0.0 || matrix_low[r][c] != 0.0)
                    return fail("coefficiente matrice oltre output_channels dichiarato");
        mc = ca::mc::McConfig{};
        mc.input_channels = static_cast<std::size_t>(channels);
        mc.output_channels = static_cast<std::size_t>(output_channels);
        mc.crossover_enabled = matrix_low_seen;
        mc.crossover_hz = crossover_hz;
        mc.lfe_output = -1;
        for (long r = 0; r < output_channels; ++r)
            for (long c = 0; c < channels; ++c) {
                mc.matrix_high[static_cast<std::size_t>(r)][static_cast<std::size_t>(c)] =
                    matrix_high[r][c];
                mc.matrix_low[static_cast<std::size_t>(r)][static_cast<std::size_t>(c)] =
                    matrix_low[r][c];
            }
    } else if (output_channels >= 0) {
        return fail("output_channels presente senza token matrice (mh/ml)");
    } else if (downmix_stereo) {
        if (channels != 6) return fail("downmix=stereo richiede channels=6 (layout 5.1)");
        mc = ca::mc::config_5_1_to_stereo_downmix();
    } else if (bass_management) {
        if (channels != 6) return fail("bass_management richiede channels=6 (layout 5.1)");
        mc = ca::mc::config_5_1_bass_managed(crossover_hz);
    } else {
        // Identity routing at the requested channel count (passthrough with
        // per-channel gain/delay). Crossover/dsp blocks require an explicit
        // factory above; identity never invents a topology.
        mc = ca::mc::McConfig{};
        mc.input_channels = static_cast<std::size_t>(channels);
        mc.output_channels = static_cast<std::size_t>(channels);
        mc.crossover_enabled = false;
        mc.lfe_output = -1;
        for (std::size_t ch = 0; ch < mc.input_channels; ++ch)
            mc.matrix_high[ch][ch] = 1.0;
    }
    // MC-PATCH-01 pairing (mirror of multichannel.py): endpoint(s) and
    // assignment appear together. Legacy slots must stay inside
    // output_channels; MC-ENG-02 slots stay inside the per-device channel
    // count derived from the assignments themselves (max slot + 1).
    const bool has_binding = !playback_endpoint.empty() || !playback_devices.empty();
    if (has_binding != oa_seen)
        return fail("binding playback e token oa devono essere presenti insieme");
    if (!playback_devices.empty()) {
        oa.enabled = true;
        oa.devices = playback_devices;
        std::array<int, ca::mc::MC_MAX_OUT_CHANNELS> dev_channels{};
        dev_channels.fill(0);
        for (std::size_t i = 0; i < oa.hw_of_logical.size(); ++i) {
            oa.hw_of_logical[i] = oa_map[i];
            oa.dev_of_logical[i] = oa_dev_map[i];
            if (oa_dev_map[i] >= 0 &&
                oa_map[i] + 1 > dev_channels[static_cast<std::size_t>(oa_dev_map[i])])
                dev_channels[static_cast<std::size_t>(oa_dev_map[i])] = oa_map[i] + 1;
        }
        oa.dev_channels = dev_channels;
    } else if (!playback_endpoint.empty()) {
        oa.enabled = true;
        oa.endpoint = playback_endpoint;
        for (std::size_t i = 0; i < oa.hw_of_logical.size(); ++i) {
            oa.hw_of_logical[i] = oa_map[i];
            if (i < mc.output_channels && oa_map[i] >= static_cast<int>(mc.output_channels))
                return fail("slot oa oltre output_channels del device");
        }
    }
    if (mc.lfe_output >= 0)
        mc.gain_db[static_cast<std::size_t>(mc.lfe_output)] = lfe_gain_db;
    for (std::size_t i = 0; i < mc.input_channels && i < gains.size(); ++i) {
        if (gains[i] != 0.0) mc.gain_db[i] = gains[i];
        mc.delay_samples[i] = delays[i];
    }
    err.clear();
    return true;
}

struct McRuntimeState {
    ca::mc::McDsp dsp;
    std::vector<double> in_f64;
    std::vector<double> out_f64;
    std::vector<std::int32_t> out_s32;
    std::vector<std::uint8_t> out_bytes;
    bool discontinuity_pending = false;
};

bool write_status(const std::string& path, const std::string& text) {
    std::ofstream out(path, std::ios::trunc);
    if (!out) return false;
    out << text;
    return static_cast<bool>(out);
}

} // namespace

int main(int argc, char** argv) {
    std::string config_path;
    std::string status_path = "/run/chronaura-mc/status.json";
    for (int i = 1; i < argc; ++i) {
        const std::string a = argv[i];
        if (a == "--config" && i + 1 < argc) config_path = argv[++i];
        else if (a == "--status" && i + 1 < argc) status_path = argv[++i];
        else if (a == "--list") {
            std::printf("chronaura_mc_engine: multichannel PCM engine (MC-ENG-01)\n");
            std::printf("stereo engine unaffected; mutually exclusive by systemd Conflicts=\n");
            return 0;
        } else if (a == "--help") {
            std::printf("usage: chronaura_mc_engine --config FILE [--status FILE]\n");
            return 0;
        } else {
            std::fprintf(stderr, "argomento non riconosciuto: %s\n", a.c_str());
            return 64;
        }
    }
    if (config_path.empty()) {
        std::fprintf(stderr, "MC: --config richiesto\n");
        return 64;
    }
    std::signal(SIGINT, on_signal);
    std::signal(SIGTERM, on_signal);

    McEngineConfig cfg;
    std::string err;
    if (!load_config(config_path, cfg, err)) {
        std::fprintf(stderr, "%s\n", err.c_str());
        return 2;
    }
    if (cfg.mc_block.empty() && cfg.stereo_keys_present) {
        // Refuse to impersonate the stereo engine on a stereo config file.
        std::fprintf(stderr,
            "MC: configurazione stereo senza blocco 'mc'; usare chronaura_engine\n");
        return 78;
    }
    ca::mc::McConfig mc_cfg;
    McOutputAssignment oa;
    if (!parse_mc_block(cfg, mc_cfg, oa, err)) {
        std::fprintf(stderr, "%s\n", err.c_str());
        return 78;
    }
    // McDsp holds ~512 KiB of delay lines: heap-allocate, never on stack.
    auto dsp_holder = std::make_unique<ca::mc::McDsp>();
    ca::mc::McDsp& dsp = *dsp_holder;
    if (!dsp.configure(mc_cfg, static_cast<double>(cfg.sample_rate), err)) {
        std::fprintf(stderr, "%s\n", err.c_str());
        return 78;
    }

    std::string backend_err;
    auto backend = ca::audio::make_audio_backend("alsa", backend_err);
    if (!backend) {
        std::fprintf(stderr, "MC: backend non disponibile: %s\n", backend_err.c_str());
        return 2;
    }
    ca::audio::OpenRequest cap_req;
    cap_req.device = cfg.capture_device;
    cap_req.direction = ca::audio::Direction::Capture;
    cap_req.format = ca::audio::SampleFormat::S16_LE;
    cap_req.valid_bits = 16;
    cap_req.rate = cfg.sample_rate;
    cap_req.channels = static_cast<unsigned>(mc_cfg.input_channels);
    cap_req.period_frames = cfg.period_frames;
    cap_req.buffer_frames = cfg.buffer_frames;
    ca::audio::Negotiated cap_neg;
    int cap_err_code = 0;
    std::string cap_err;
    auto capture = backend->open(cap_req, cap_neg, cap_err_code, cap_err);
    if (!capture) {
        std::fprintf(stderr, "MC: apertura cattura fallita (%d): %s\n", cap_err_code, cap_err.c_str());
        return 2;
    }
    if (cap_neg.channels != cap_req.channels || cap_neg.rate != cap_req.rate) {
        std::fprintf(stderr,
            "MC: negoziazione cattura divergente (richiesti %u ch @ %u Hz, negoziati %u ch @ %u Hz): avvio rifiutato, nessun fallback\n",
            cap_req.channels, cap_req.rate, cap_neg.channels, cap_neg.rate);
        return 2;
    }
    // Playback streams: legacy single device, or MC-ENG-02 multi-device
    // (device 0 = master at capture pace; 1..N followers via rings below).
    // Strict negotiation on every stream at startup: fail-fast, no fallback.
    struct PlayDev {
        std::string device;
        unsigned channels = 0;
        std::unique_ptr<ca::audio::PcmStream> stream;
        ca::audio::Negotiated neg;
    };
    std::vector<PlayDev> play_devs;
    {
        const bool multi = oa.enabled && !oa.devices.empty();
        const std::size_t n_dev = multi ? oa.devices.size() : 1;
        for (std::size_t d = 0; d < n_dev; ++d) {
            PlayDev pd;
            pd.device = multi ? oa.devices[d] : cfg.playback_device;
            pd.channels = multi
                ? static_cast<unsigned>(
                      oa.dev_channels[d] > 0 ? oa.dev_channels[d] : 1)
                : static_cast<unsigned>(mc_cfg.output_channels);
            ca::audio::OpenRequest play_req;
            play_req.device = pd.device;
            play_req.direction = ca::audio::Direction::Playback;
            play_req.format = ca::audio::SampleFormat::S32_LE;
            play_req.valid_bits = 32;
            play_req.rate = cfg.sample_rate;
            play_req.channels = pd.channels;
            play_req.period_frames = cfg.period_frames;
            play_req.buffer_frames = cfg.buffer_frames;
            int play_err_code = 0;
            std::string play_err;
            pd.stream = backend->open(play_req, pd.neg, play_err_code, play_err);
            if (!pd.stream) {
                std::fprintf(stderr, "MC: apertura playback[%zu] %s fallita (%d): %s\n",
                             d, pd.device.c_str(), play_err_code, play_err.c_str());
                return 2;
            }
            if (pd.neg.channels != pd.channels || pd.neg.rate != cfg.sample_rate) {
                std::fprintf(stderr,
                    "MC: negoziazione playback[%zu] divergente (%s: richiesti %u ch @ %u Hz, negoziati %u ch @ %u Hz): avvio rifiutato, nessun fallback\n",
                    d, pd.device.c_str(), pd.channels, cfg.sample_rate,
                    pd.neg.channels, pd.neg.rate);
                return 2;
            }
            play_devs.push_back(std::move(pd));
        }
    }
    if (capture->prepare() < 0 || capture->start() < 0) {
        std::fprintf(stderr, "MC: prepare/start cattura falliti\n");
        return 2;
    }
    for (auto& pd : play_devs) {
        if (pd.stream->prepare() < 0 || pd.stream->start() < 0) {
            std::fprintf(stderr, "MC: prepare/start playback %s falliti\n",
                         pd.device.c_str());
            return 2;
        }
    }
    // MC-ENG-02 follower state (heap: rings are 8192 frames x float x ch).
    struct FollowerCtx {
        std::unique_ptr<ca::mc::FollowerRing> ring;
        std::unique_ptr<ca::mc::FollowerSync> sync;
        std::vector<float> staged;   // per-device f32 scratch (prealloc)
        std::vector<std::int32_t> s32;
        std::vector<std::uint8_t> bytes;
        std::uint64_t xruns = 0;
        std::uint64_t underruns = 0;
    };
    std::deque<FollowerCtx> followers;  // stable addresses across push_back
    for (std::size_t d = 1; d < play_devs.size(); ++d) {
        FollowerCtx ctx;
        ctx.ring = std::make_unique<ca::mc::FollowerRing>();
        ctx.sync = std::make_unique<ca::mc::FollowerSync>(*ctx.ring);
        const std::size_t dch = play_devs[d].channels;
        if (!ctx.sync->configure(dch, static_cast<double>(cfg.sample_rate))) {
            std::fprintf(stderr, "MC: follower %s non configurabile (canali %zu)\n",
                         play_devs[d].device.c_str(), dch);
            return 2;
        }
        ctx.staged.assign(cfg.period_frames * dch, 0.0f);
        ctx.s32.assign(cfg.period_frames * dch, 0);
        ctx.bytes.assign(cfg.period_frames * dch *
                             ca::audio::sample_format_bytes(ca::audio::SampleFormat::S32_LE),
                         0);
        followers.push_back(std::move(ctx));
    }
    const std::size_t period = cfg.period_frames;
    const std::size_t n_in = mc_cfg.input_channels;
    const std::size_t n_out = mc_cfg.output_channels;
    std::vector<double> tmp_f64(period * n_out);  // MC-PATCH-01 prealloc
    std::vector<double> master_f64(period * 8);  // MC-ENG-02 master scratch
    std::vector<std::int16_t> cap_buf(period * n_in);
    std::vector<double> in_f64(period * n_in);
    std::vector<double> out_f64(period * n_out);
    std::vector<std::int32_t> out_s32(period * n_out);
    std::vector<std::uint8_t> out_bytes(period * n_out *
                                        ca::audio::sample_format_bytes(ca::audio::SampleFormat::S32_LE));
    bool discontinuity = false;
    std::uint64_t blocks = 0, frames_done = 0, xruns = 0;
    std::fprintf(stderr,
        "MC: in ascolto %s (capture %u ch S16_LE @ %u) -> %s (playback %u ch S32_LE @ %u) + %zu follower\n",
        cfg.capture_device.c_str(), cap_req.channels, cap_req.rate,
        play_devs[0].device.c_str(), play_devs[0].channels, cfg.sample_rate,
        followers.size());

    while (!g_stop) {
        const long got = capture->read_s16(cap_buf.data(), period);
        if (got == -EAGAIN || got == -EINTR) continue;
        if (got < 0) {
            const int e = static_cast<int>(got);
            if (e == -EPIPE || e == -ESTRPIPE) {
                ++xruns;
                if (capture->recover(e, 1) < 0 || capture->start() < 0) {
                    std::fprintf(stderr, "MC: recovery cattura fallita (%d)\n", e);
                    return 2;
                }
                discontinuity = true;
                continue;
            }
            std::fprintf(stderr, "MC: lettura cattura fallita (%ld)\n", got);
            return 2;
        }
        if (got == 0) continue;
        const std::size_t frames = static_cast<std::size_t>(got);
        if (discontinuity) { dsp.reset_stream(); discontinuity = false; }
        ca::mc::s16_interleaved_to_double(cap_buf.data(), frames, n_in, in_f64.data());
        const std::size_t done = dsp.process(in_f64.data(), frames, out_f64.data());
        if (done != frames) {
            std::fprintf(stderr, "MC: blocco DSP incompleto (%zu/%zu)\n", done, frames);
            return 2;
        }
        // MC-PATCH-01: physical slot permutation before packing. Zero
        // memcpy (preallocated tmp), unassigned logical channels are
        // silent on their hardware slot (declared in config, fail-closed).
        if (oa.enabled && oa.devices.empty()) {
            std::fill(tmp_f64.begin(), tmp_f64.end(), 0.0);
            for (std::size_t f = 0; f < frames; ++f)
                for (std::size_t c = 0; c < n_out; ++c) {
                    const int hw = oa.hw_of_logical[c];
                    if (hw >= 0)
                        tmp_f64[f * n_out + static_cast<std::size_t>(hw)] =
                            out_f64[f * n_out + c];
                }
            std::copy(tmp_f64.begin(), tmp_f64.end(), out_f64.begin());
        }
        // Downmix case: output channel count differs from input; the DSP
        // contract above already produced n_out interleaved samples/frame.
        const std::size_t out_frames = frames;
        auto write_block = [&](ca::audio::PcmStream* stream,
                               const std::uint8_t* data, std::size_t nframes,
                               std::size_t nch) -> int {
            // 0 ok, 1 xrun-recovered (discard rest), -1 fatal.
            std::size_t remaining = nframes;
            const std::uint8_t* cursor = data;
            const std::size_t stride = nch * ca::audio::sample_format_bytes(
                ca::audio::SampleFormat::S32_LE);
            while (remaining > 0) {
                const long w = stream->write_frames(cursor, remaining);
                if (w > 0) {
                    cursor += static_cast<std::size_t>(w) * stride;
                    remaining -= static_cast<std::size_t>(w);
                    continue;
                }
                if (w == 0 || w == -EAGAIN) {
                    if (stream->wait(50) < 0) return -1;
                    continue;
                }
                const int e = static_cast<int>(w);
                if (e == -EINTR) continue;
                if (e == -EPIPE || e == -ESTRPIPE) {
                    if (stream->recover(e, 1) < 0) return -1;
                    return 1;
                }
                return -1;
            }
            return 0;
        };
        if (!oa.enabled || oa.devices.empty()) {
            // Legacy single-device path (unchanged semantics).
            ca::mc::double_to_s32_left_aligned(out_f64.data(), out_frames, n_out, out_s32.data());
            if (!ca::audio::pack_s32_samples_le(
                    out_s32.data(), out_frames * n_out, 32U,
                    ca::audio::SampleFormat::S32_LE,
                    out_bytes.data(), out_bytes.size())) {
                std::fprintf(stderr, "MC: packing S32_LE fallito\n");
                return 2;
            }
            const int rc = write_block(play_devs[0].stream.get(),
                                       out_bytes.data(), out_frames, n_out);
            if (rc < 0) {
                std::fprintf(stderr, "MC: scrittura playback master fallita\n");
                return 2;
            }
            if (rc == 1) { ++xruns; discontinuity = true; }
        } else {
            // MC-ENG-02 multi-device: master (device 0) written directly at
            // capture pace; followers receive their channels into rings and
            // are pulled/resampled at their own pace. A follower fault is
            // isolated: silence + realign on that device only.
            const std::size_t n_dev = play_devs.size();
            {
                const std::size_t mch = play_devs[0].channels;
                std::fill(master_f64.begin(), master_f64.end(), 0.0);
                for (std::size_t f = 0; f < frames; ++f)
                    for (std::size_t c = 0; c < n_out; ++c)
                        if (oa.dev_of_logical[c] == 0 && oa.hw_of_logical[c] >= 0)
                            master_f64[f * mch +
                                       static_cast<std::size_t>(oa.hw_of_logical[c])] =
                                out_f64[f * n_out + c];
                ca::mc::double_to_s32_left_aligned(master_f64.data(), frames, mch,
                                                   out_s32.data());
                if (!ca::audio::pack_s32_samples_le(
                        out_s32.data(), frames * mch, 32U,
                        ca::audio::SampleFormat::S32_LE,
                        out_bytes.data(), out_bytes.size())) {
                    std::fprintf(stderr, "MC: packing master S32_LE fallito\n");
                    return 2;
                }
                const int rc = write_block(play_devs[0].stream.get(),
                                           out_bytes.data(), frames, mch);
                if (rc < 0) {
                    std::fprintf(stderr, "MC: scrittura playback master fallita\n");
                    return 2;
                }
                if (rc == 1) { ++xruns; discontinuity = true; }
            }
            // Followers: stage -> ring (producer side, master pace).
            for (std::size_t d = 1; d < n_dev; ++d) {
                FollowerCtx& ctx = followers[d - 1];
                const std::size_t dch = play_devs[d].channels;
                std::fill(ctx.staged.begin(), ctx.staged.end(), 0.0f);
                for (std::size_t f = 0; f < frames; ++f)
                    for (std::size_t c = 0; c < n_out; ++c)
                        if (oa.dev_of_logical[c] == static_cast<int>(d) &&
                            oa.hw_of_logical[c] >= 0)
                            ctx.staged[f * dch +
                                       static_cast<std::size_t>(oa.hw_of_logical[c])] =
                                static_cast<float>(out_f64[f * n_out + c]);
                ctx.ring->push(ctx.staged.data(), frames);
            }
            // Followers: pull at device pace; faults isolated per device.
            for (std::size_t d = 1; d < n_dev; ++d) {
                FollowerCtx& ctx = followers[d - 1];
                const std::size_t dch = play_devs[d].channels;
                const auto st_before = ctx.sync->state();
                ctx.sync->pull(ctx.staged.data(), period);
                if (ctx.sync->state() != st_before &&
                    ctx.sync->state() == ca::mc::FollowerState::Realigning)
                    ++ctx.underruns;
                ca::mc::double_to_s32_left_aligned_f32(ctx.staged.data(), period,
                                                       dch, ctx.s32.data());
                if (!ca::audio::pack_s32_samples_le(ctx.s32.data(), period * dch,
                                                    32U, ca::audio::SampleFormat::S32_LE,
                                                    ctx.bytes.data(), ctx.bytes.size())) {
                    ctx.sync->on_fault();
                    continue;
                }
                const int rc = write_block(play_devs[d].stream.get(),
                                           ctx.bytes.data(), period, dch);
                if (rc == 1) {  // XRUN on this follower only
                    ++ctx.xruns;
                    ctx.sync->on_fault();
                } else if (rc < 0) {  // fatal write: isolate this device
                    ++ctx.xruns;
                    ctx.sync->on_fault();
                    std::fprintf(stderr,
                                 "MC: follower %s in fault isolato (master continua)\n",
                                 play_devs[d].device.c_str());
                }
            }
        }
        ++blocks;
        frames_done += frames;
        if (blocks % 200 == 0) {
            char buf[1024];
            std::snprintf(buf, sizeof(buf),
                "{\"engine\":\"chronaura_mc\",\"state\":\"running\","
                "\"input_channels\":%zu,\"output_channels\":%zu,\"sample_rate\":%u,"
                "\"capture\":{\"rate_hz\":%u,\"channels\":%u,\"period_frames\":%llu},"
                "\"playback\":{\"rate_hz\":%u,\"channels\":%u,\"period_frames\":%llu},"
                "\"playback_devices\":%zu,\"follower_xruns\":%llu,\"follower_underruns\":%llu,"
                "\"blocks\":%llu,\"frames\":%llu,\"xruns\":%llu,\"dsp_clips\":%llu}\n",
                n_in, n_out, cfg.sample_rate,
                cap_neg.rate, cap_neg.channels,
                static_cast<unsigned long long>(cfg.period_frames),
                play_devs[0].neg.rate, play_devs[0].neg.channels,
                static_cast<unsigned long long>(cfg.period_frames),
                play_devs.size(),
                static_cast<unsigned long long>(
                    [&] { std::uint64_t s = 0; for (auto& c : followers) s += c.xruns; return s; }()),
                static_cast<unsigned long long>(
                    [&] { std::uint64_t s = 0; for (auto& c : followers) s += c.underruns; return s; }()),
                static_cast<unsigned long long>(blocks),
                static_cast<unsigned long long>(frames_done),
                static_cast<unsigned long long>(xruns),
                static_cast<unsigned long long>(dsp.clips()));
            write_status(status_path, buf);
        }
    }
    std::fprintf(stderr, "MC: arresto pulito dopo %llu blocchi (%llu frame)\n",
                 static_cast<unsigned long long>(blocks),
                 static_cast<unsigned long long>(frames_done));
    return 0;
}
