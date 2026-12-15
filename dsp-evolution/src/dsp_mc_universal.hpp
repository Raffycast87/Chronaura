// ChronAura UNIVERSAL hardware-agnostic multichannel DSP core (MC-DSP-03).
// New additive header: it does NOT replace dsp_mc.hpp (generic McDsp matrix
// core, MC-DSP-01) nor dsp_mc_tv_downmix.hpp (fixed 5.1/2.0 TV chain), and
// it never touches the frozen stereo path (dsp.hpp / chronaura.cpp).
//
// Pipeline (all stages sample-by-sample, zero allocation/locking/I-O in
// the realtime thread; configure()/apply_*() are non-RT and fail-closed):
//
//   DecodeRing block header {channelMask, generationId, frames}
//     -> canonical 8-slot bus FL FR FC LFE BL BR SL SR (mask-driven)
//     -> per-channel-type minimum-phase biquad chain (see below)
//     -> crossover split (optional LR4, per spec 80 Hz default)
//     -> deterministic output profile matrix (downmix/upmix/passthrough)
//     -> per-output trim + static delay (<= 50 ms, HAL multi-device sync)
//     -> brickwall limiter per output group (-0.5 dBFS, 50 ms release)
//
// Hardware independence: no device names, no fixed core counts, no OS or
// driver headers. `resample_ratio` is an ASRC *hook* (nominal 1.0): a slow
// external PI controller driven by DecodeRing fill actuates it; the actual
// sample-rate conversion is the HAL/feeder's job, not this core's.
// Inputs are abstract Transport Endpoints (BITSTREAM_CONTAINER decoded by
// an upstream worker, or PCM_DIRECT); outputs are abstract Output Bus
// Profiles mappable downstream to one multichannel DAC or M devices.
//
// Fail-closed: an underrun (frames==0 or mask==0 after a valid stream)
// produces clean silence with a 2 ms fade, never invented geometry.
#pragma once

#include "dsp_mc.hpp"

#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <string>

namespace ca::mc::uni {

// Canonical bus slots (SMPTE/ITU order used by this project).
enum BusChannel : int { kFL = 0, kFR = 1, kFC = 2, kLFE = 3,
                        kBL = 4, kBR = 5, kSL = 6, kSR = 7 };
inline constexpr std::size_t kBusChannels = 8;
inline constexpr std::uint64_t kMask1_0 = (1ull << kFL);
inline constexpr std::uint64_t kMask2_0 = (1ull << kFL) | (1ull << kFR);
inline constexpr std::uint64_t mask_of(int ch) noexcept { return 1ull << ch; }

enum class TransportEndpoint { kBitstreamContainer, kPcmDirect };
enum class OutputProfileKind { kStereo20, kStereo21, kStereo22,
                               kDiscrete51, kDiscrete71, kCustom };

struct OutputProfile {
    OutputProfileKind kind = OutputProfileKind::kStereo20;
    std::size_t output_channels = 2;       // 1..8
    bool crossover_enabled = false;        // meaningful for .1/.2 profiles
    double crossover_hz = 80.0;            // LR4, parametric
    std::array<double, 8> trim_db{};       // per logical output channel
    std::array<double, 8> delay_ms{};      // per logical output, <= 50 ms
    double resample_ratio = 1.0;           // ASRC hook, nominal 1.0
    std::string name;                      // declarative label only (no HW)
};

struct BlockHeader {                       // POD carried by DecodeRing
    std::uint64_t channel_mask = 0;        // bits over canonical bus slots
    std::uint64_t generation_id = 0;       // increments on geometry change
};

struct UniversalConfig {
    double sample_rate = 48000.0;
    TransportEndpoint endpoint = TransportEndpoint::kBitstreamContainer;
    bool bypass_channel_processing = false;  // diagnostics: exact routing
    double exciter_mix = 0.065;              // spec default 6.5%
    // MC-LOGIC-07: the ONE admitted enhancer parameter (Pareto gate
    // 13-12-2026): stereo -> discrete steering expansion. 0.0 (default)
    // is the exact historic behaviour (null-test); automatic bypass on
    // already-discrete input (mask with >=3 slots). Never a preset name.
    double spatial_amount = 0.0;             // validated 0..1 in configure()
    double lfe_gain_db = -4.5;
    bool limiter_enabled = true;
    double limiter_threshold_dbfs = -0.5;
    double limiter_release_ms = 50.0;
    std::size_t fade_samples = 96;           // 2 ms @48k anti-pop ramp
};

namespace detail {
inline BiquadState rbj_bandpass_u(double freq_hz, double fs, double q) noexcept {
    const double w = 2.0 * kPi * freq_hz / fs;
    const double al = std::sin(w) / (2.0 * q);
    const double c = std::cos(w);
    BiquadState b;
    const double a0 = 1.0 + al;
    b.b0 = al / a0; b.b1 = 0.0; b.b2 = -al / a0;
    b.a1 = (-2.0 * c) / a0; b.a2 = (1.0 - al) / a0;
    return b;
}
struct EnvU {
    double state = 0.0, attack = 0.0, release = 0.0;
    void configure(double fs, double a_ms, double r_ms) noexcept {
        attack = 1.0 - std::exp(-1.0 / (a_ms * 1e-3 * fs));
        release = 1.0 - std::exp(-1.0 / (r_ms * 1e-3 * fs));
    }
    void reset() noexcept { state = 0.0; }
    double run(double x) noexcept {
        const double a = std::fabs(x);
        state += ((a > state) ? attack : release) * (a - state);
        return state;
    }
};
struct ExciterU {
    BiquadState hp1, hp2;
    double mix = 0.065;
    void reset() noexcept { hp1.reset(); hp2.reset(); }
    double run(double x) noexcept {
        double hp = hp2.run(hp1.run(x));
        double gen = hp * std::fabs(hp);
        gen = gen / (1.0 + std::fabs(gen));
        return x + mix * gen;
    }
};
struct LimiterU {
    double ceiling = 0.9438743126816940, release_coeff = 0.0, gain = 1.0;
    std::uint64_t limited = 0;
    void configure(double fs, double thr_db, double rel_ms) noexcept {
        ceiling = std::pow(10.0, thr_db / 20.0);
        release_coeff = std::exp(-1.0 / (rel_ms * 1e-3 * fs));
        gain = 1.0; limited = 0;
    }
    void reset() noexcept { gain = 1.0; }
    double process_group(const double* vals, std::size_t n) noexcept {
        double peak = 0.0;
        for (std::size_t i = 0; i < n; ++i) peak = std::max(peak, std::fabs(vals[i]));
        double target = 1.0;
        if (peak > ceiling) target = ceiling / peak;
        if (target < gain) { gain = target; ++limited; }
        else { gain = std::min(1.0, target + (gain - target) * release_coeff); }
        return gain;
    }
};

// ---------------------------------------------------------------------------
} // namespace detail

struct ChannelChain {
    // centre (FC) only; front states live in UniversalDsp members
    BiquadState deesser_bp{};          // centre de-esser detector
    detail::EnvU deesser_env{};
    // centre (FC)
    detail::EnvU centre_env{}, centre_fast{}, centre_slow{};
    // surrounds/back (SL,SR,BL,BR): two BiquadState stages each
    std::array<std::array<BiquadState, 2>, 4> lpf11{};
    // LFE
    BiquadState lfe_lp{};
    void reset_all() noexcept {
        deesser_bp.reset(); deesser_env.reset();
        centre_env.reset(); centre_fast.reset(); centre_slow.reset();
        for (auto& row : lpf11) for (auto& b : row) b.reset();
        lfe_lp.reset();
    }
    void reset_slot(int slot) noexcept {  // only filters owned by this slot
        if (slot == kFL || slot == kFR) {
            // front sub-chain is reset in UniversalDsp::apply_geometry
            // (front states are members there, not in ChannelChain).
        } else if (slot == kFC) {
            centre_env.reset(); centre_fast.reset(); centre_slow.reset();
            deesser_bp.reset(); deesser_env.reset();
        } else if (slot == kLFE) {
            lfe_lp.reset();
        } else {  // BL,BR,SL,SR -> indices 0..3
            const std::size_t i = static_cast<std::size_t>(slot - kBL);
            for (auto& b : lpf11[i]) b.reset();
        }
    }
};

class UniversalDsp {
public:
    static constexpr std::size_t kMaxBlockFrames = 8192;
    static constexpr std::size_t kMaxDelaySamples = 2400;  // 50 ms @48k

    // Non-RT, fail-closed. Validates config + profile, pre-allocates all
    // filters/delay lines and recomputes the deterministic routing matrix.
    bool configure(const UniversalConfig& cfg, const OutputProfile& prof,
                   std::string& err) {
        const auto fail = [&err](const char* m) { err = m; return false; };
        if (!(cfg.sample_rate > 0.0) || !std::isfinite(cfg.sample_rate))
            return fail("UNI-DSP: sample_rate non valido");
        if (cfg.sample_rate < 24000.0)
            return fail("UNI-DSP: sample_rate troppo basso per i filtri HF");
        if (!std::isfinite(cfg.exciter_mix) || cfg.exciter_mix < 0.0 || cfg.exciter_mix > 0.25)
            return fail("UNI-DSP: exciter_mix fuori range (0..0.25)");
        if (!std::isfinite(cfg.spatial_amount) || cfg.spatial_amount < 0.0 || cfg.spatial_amount > 1.0)
            return fail("UNI-DSP: spatial_amount fuori range (0..1)");
        if (!std::isfinite(cfg.lfe_gain_db) || cfg.lfe_gain_db < -12.0 || cfg.lfe_gain_db > 6.0)
            return fail("UNI-DSP: lfe_gain_db fuori range (-12..+6)");
        if (!std::isfinite(cfg.limiter_threshold_dbfs) ||
            cfg.limiter_threshold_dbfs > 0.0 || cfg.limiter_threshold_dbfs < -24.0)
            return fail("UNI-DSP: limiter_threshold_dbfs fuori range (-24..0)");
        if (!std::isfinite(cfg.limiter_release_ms) || cfg.limiter_release_ms <= 0.0 ||
            cfg.limiter_release_ms > 1000.0)
            return fail("UNI-DSP: limiter_release_ms fuori range (0..1000]");
        if (cfg.fade_samples == 0 || cfg.fade_samples > 48000)
            return fail("UNI-DSP: fade_samples fuori range");
        if (prof.output_channels == 0 || prof.output_channels > 8)
            return fail("UNI-DSP: output_channels fuori range (1..8)");
        if (prof.crossover_enabled) {
            const double nyq = cfg.sample_rate * 0.5;
            if (!std::isfinite(prof.crossover_hz) || prof.crossover_hz < 10.0 ||
                prof.crossover_hz >= nyq * 0.9)
                return fail("UNI-DSP: crossover_hz fuori range valido");
        }
        for (std::size_t o = 0; o < prof.output_channels; ++o) {
            if (!std::isfinite(prof.trim_db[o]) || prof.trim_db[o] < -24.0 || prof.trim_db[o] > 12.0)
                return fail("UNI-DSP: trim_db fuori range (-24..+12)");
            const double dmax = 1000.0 * static_cast<double>(kMaxDelaySamples) / cfg.sample_rate;
            if (!std::isfinite(prof.delay_ms[o]) || prof.delay_ms[o] < 0.0 || prof.delay_ms[o] > dmax)
                return fail("UNI-DSP: delay_ms fuori range (0..50 ms @48k)");
        }
        if (!std::isfinite(prof.resample_ratio) || prof.resample_ratio < 0.9 || prof.resample_ratio > 1.1)
            return fail("UNI-DSP: resample_ratio fuori range (0.9..1.1)");
        cfg_ = cfg; prof_ = prof; fs_ = cfg.sample_rate;
        n_out_ = prof.output_channels;
        build_chain();
        rebuild_matrix(kMask2_0);
        configured_ = true;
        reset_stream();
        err.clear();
        return true;
    }


    bool configured() const noexcept { return configured_; }
    const UniversalConfig& config() const noexcept { return cfg_; }
    const OutputProfile& profile() const noexcept { return prof_; }
    std::uint64_t channel_mask() const noexcept { return mask_; }
    std::uint64_t generation_id() const noexcept { return generation_; }
    std::uint64_t clips() const noexcept { return clips_; }
    std::uint64_t underruns() const noexcept { return underruns_; }
    double resample_ratio() const noexcept { return prof_.resample_ratio; }
    double norm_gain() const noexcept { return norm_gain_; }
    double spatial_amount() const noexcept { return cfg_.spatial_amount; }
    // True when steering expansion is actually generating channels for the
    // current geometry (stereo mask -> discrete profile, amount > 0).
    bool spatial_active() const noexcept {
        if (!(cfg_.spatial_amount > 0.0)) return false;
        if (prof_.kind != OutputProfileKind::kDiscrete51 &&
            prof_.kind != OutputProfileKind::kDiscrete71 &&
            prof_.kind != OutputProfileKind::kCustom) return false;
        int n = 0;
        for (int s = 0; s < 8; ++s) if (mask_ & mask_of(s)) ++n;
        return n >= 1 && n <= 2;
    }

    // Non-RT ASRC hook update (slow external PI on DecodeRing fill).
    bool set_resample_ratio(double ratio) noexcept {
        if (!configured_ || !std::isfinite(ratio) || ratio < 0.9 || ratio > 1.1)
            return false;
        prof_.resample_ratio = ratio;
        return true;
    }

    void reset_stream() noexcept {
        chain_.reset_all();
        for (auto& row : front_hp_) for (auto& b : row) b.reset();
        for (auto& e : front_exc_) e.reset();
        for (auto& b : front_bp_) b.reset();
        for (auto& e : front_env_) e.reset();
        for (auto& row : xover_hp_) for (auto& b : row) b.reset();
        for (auto& row : xover_lp_) for (auto& b : row) b.reset();
        for (auto& b : sp_allpass_) b.reset();
        for (auto& line : delay_) line.fill(0.0);
        delay_pos_.fill(0);
        limiter_.reset();
        fade_active_ = false; fade_pos_ = 0; fade_gain_ = 1.0;
        ghost_fade_ = 1.0;  // recomputed per block from mask
    }

    // Non-RT geometry announcement between blocks (also called implicitly
    // by process_block when the header changes). Resets only the filters
    // of slots whose active state changed, then starts the 2 ms fade.
    bool apply_geometry(const BlockHeader& hdr) noexcept {
        if (!configured_) return false;
        if (hdr.channel_mask == 0) return false;  // fail-closed: no geometry
        if (hdr.channel_mask == mask_ && hdr.generation_id == generation_)
            return true;
        const std::uint64_t changed = hdr.channel_mask ^ mask_;
        for (int s = 0; s < 8; ++s) {
            if (!(changed & mask_of(s))) continue;
            chain_.reset_slot(s);
            if (s == kFL || s == kFR) {  // front sub-chain lives here
                const std::size_t i = (s == kFL) ? 0u : 1u;
                for (auto& b : front_hp_[i]) b.reset();
                front_exc_[i].reset(); front_bp_[i].reset(); front_env_[i].reset();
            }
            for (auto& b : xover_hp_[s]) b.reset();
            for (auto& b : xover_lp_[s]) b.reset();
        }
        for (auto& b : sp_allpass_) b.reset();  // generated-slot states
        mask_ = hdr.channel_mask;
        generation_ = hdr.generation_id;
        rebuild_matrix(mask_);
        fade_pos_ = 0; fade_active_ = true;
        return true;
    }

    // Realtime-safe. in: interleaved double, channels in canonical bus
    // order for the bits set in the *current* mask (compacted, like
    // FFmpeg's channel layout: only active slots are present, in bus
    // order). frames==0 or a zero mask => clean silence (underrun).
    // out: interleaved double, prof.output_channels per frame.
    std::size_t process_block(const double* in, std::size_t frames,
                              const BlockHeader& hdr, double* out) noexcept {
        if (!configured_ || !out) return 0;
        const std::size_t em = frames < kMaxBlockFrames ? frames : kMaxBlockFrames;
        if ((frames == 0 || hdr.channel_mask == 0) && mask_ != 0) {
            ++underruns_;
            apply_geometry(BlockHeader{mask_, generation_});  // no-op safeguard
            fade_pos_ = 0; fade_active_ = true;
            for (std::size_t f = 0; f < em; ++f)
                for (std::size_t o = 0; o < n_out_; ++o) out[f * n_out_ + o] = 0.0;
            return em;  // silence; limiter/delay states keep decaying via run below? no: explicit zeros
        }
        if (!in && frames > 0) { ++clips_; return 0; }
        if (!apply_geometry(hdr)) {
            ++underruns_;
            for (std::size_t f = 0; f < em; ++f)
                for (std::size_t o = 0; o < n_out_; ++o) out[f * n_out_ + o] = 0.0;
            return em;
        }
        // Compacted input slot index for each canonical slot (or -1).
        std::array<int, 8> src_idx{}; src_idx.fill(-1);
        int k = 0;
        for (int s = 0; s < 8; ++s) if (mask_ & mask_of(s)) src_idx[s] = k++;
        const bool bypass = cfg_.bypass_channel_processing;
        const bool fc_active = (mask_ & mask_of(kFC)) != 0;
        for (std::size_t f = 0; f < em; ++f) {
            std::array<double, 8> bus{};
            bus.fill(0.0);
            for (int s = 0; s < 8; ++s) {
                if (src_idx[s] < 0) continue;
                double x = in[f * static_cast<std::size_t>(k) + static_cast<std::size_t>(src_idx[s])];
                if (!std::isfinite(x)) { x = 0.0; ++clips_; }
                bus[s] = channel_chain(s, x, fc_active, bypass);
            }

            // Optional LR4 crossover split before routing (profile .1/.2):
            // satellites keep the high band, low band sums into LFE slot.
            if (prof_.crossover_enabled && !bypass) {
                double low_sum = bus[kLFE];
                for (int s = 0; s < 8; ++s) {
                    if (s == kLFE) continue;
                    if (!(mask_ & mask_of(s))) continue;
                    const double lo = xover_lp_[s][1].run(xover_lp_[s][0].run(bus[s]));
                    const double hi = xover_hp_[s][1].run(xover_hp_[s][0].run(bus[s]));
                    bus[s] = hi;
                    low_sum += lo;
                }
                bus[kLFE] = low_sum;
            }
            // MC-LOGIC-07 steering expansion (Pareto-admitted enhancer):
            // stereo/mono source -> discrete profile. FL/FR pass through
            // untouched (centre ANCHORED: no front energy is moved); the
            // generated centre is the correlated part only, (L+R)/2 scaled
            // by spatial_amount; surrounds are the side signal decorrelated
            // by one 1st-order allpass each (|H|=1: never hotter than the
            // source). spatial_amount==0 skips this stage entirely, so the
            // historic matrix below is bit-identical (null-test). Already
            // discrete input (>=3 mask slots) never reaches here because
            // spatial_active() is false: declared bypass.
            if (spatial_active() && !bypass) {
                const double amt = cfg_.spatial_amount;
                const bool fl = (mask_ & mask_of(kFL)) != 0;
                const bool fr = (mask_ & mask_of(kFR)) != 0;
                if (fl && fr) {
                    const double mid = 0.5 * (bus[kFL] + bus[kFR]);
                    const double side = 0.5 * (bus[kFL] - bus[kFR]);
                    if (!(mask_ & mask_of(kFC)))
                        bus[kFC] = amt * mid;
                    const double g = amt * 0.70710678118654752440;
                    if (!(mask_ & mask_of(kSL))) bus[kSL] = g * sp_allpass_[2].run(side);
                    if (!(mask_ & mask_of(kSR))) bus[kSR] = -g * sp_allpass_[3].run(side);
                    if (!(mask_ & mask_of(kBL))) bus[kBL] = g * sp_allpass_[0].run(bus[kFL]);
                    if (!(mask_ & mask_of(kBR))) bus[kBR] = g * sp_allpass_[1].run(bus[kFR]);
                } else if (fl || fr) {
                    const double mono = fl ? bus[kFL] : bus[kFR];
                    if (!(mask_ & mask_of(kFL))) bus[kFL] = mono;
                    if (!(mask_ & mask_of(kFR))) bus[kFR] = mono;
                    if (!(mask_ & mask_of(kFC))) bus[kFC] = amt * mono;
                    const double g = amt * 0.70710678118654752440;
                    if (!(mask_ & mask_of(kSL))) bus[kSL] = g * sp_allpass_[2].run(mono);
                    if (!(mask_ & mask_of(kSR))) bus[kSR] = -g * sp_allpass_[3].run(mono);
                    if (!(mask_ & mask_of(kBL))) bus[kBL] = g * sp_allpass_[0].run(mono);
                    if (!(mask_ & mask_of(kBR))) bus[kBR] = g * sp_allpass_[1].run(mono);
                }
            }
            // Deterministic output matrix + normGain.
            std::array<double, 8> y{};
            y.fill(0.0);
            for (std::size_t o = 0; o < n_out_; ++o) {
                double acc = 0.0;
                for (int s = 0; s < 8; ++s) acc += mat_[o][s] * bus[s];
                y[o] = acc * norm_gain_;
            }
            // Per-output trim + static delay (pre-allocated circular lines).
            for (std::size_t o = 0; o < n_out_; ++o) {
                y[o] *= trim_lin_[o];
                const std::size_t d = delay_samples_[o];
                if (d > 0) {
                    auto& line = delay_[o];
                    const std::size_t pos = delay_pos_[o];
                    line[pos] = y[o];
                    const std::size_t src =
                        (pos + kMaxDelaySamples - (d % kMaxDelaySamples)) % kMaxDelaySamples;
                    y[o] = line[src];
                    delay_pos_[o] = (pos + 1) % kMaxDelaySamples;
                }
                if (!std::isfinite(y[o])) { y[o] = 0.0; ++clips_; }
            }
            // Brickwall limiter per output group.
            if (cfg_.limiter_enabled) {
                const double g = limiter_.process_group(y.data(), n_out_);
                for (std::size_t o = 0; o < n_out_; ++o) y[o] *= g;
            } else {
                for (std::size_t o = 0; o < n_out_; ++o) {
                    if (y[o] >= 1.0) { y[o] = 1.0 - 1.0 / 2147483648.0; ++clips_; }
                    else if (y[o] <= -1.0) { y[o] = -1.0; ++clips_; }
                }
            }
            // Anti-pop fade (2 ms) after geometry change / underrun entry.
            double fg = 1.0;
            if (fade_active_) {
                fg = static_cast<double>(fade_pos_) / static_cast<double>(cfg_.fade_samples);
                if (fade_pos_ + 1 >= cfg_.fade_samples) { fade_active_ = false; fg = 1.0; }
                else ++fade_pos_;
            }
            for (std::size_t o = 0; o < n_out_; ++o) out[f * n_out_ + o] = y[o] * fg;
        }
        ++blocks_;
        return em;
    }

private:
    void build_chain() noexcept {
        const BiquadState hp30 = detail::butterworth2(30.0, fs_, true);
        for (int i = 0; i < 2; ++i) {
            front_hp_[i][0] = hp30; front_hp_[i][1] = hp30;
            front_exc_[i].hp1 = detail::butterworth2(10000.0, fs_, true);
            front_exc_[i].hp2 = front_exc_[i].hp1;
            front_exc_[i].mix = cfg_.exciter_mix;
            front_env_[i].configure(fs_, 1.0, 80.0);
            front_bp_[i] = detail::rbj_bandpass_u(6000.0, fs_, 1.0);
        }
        const BiquadState bp = detail::rbj_bandpass_u(6000.0, fs_, 1.0);
        chain_.deesser_bp = bp;
        chain_.deesser_env.configure(fs_, 1.0, 80.0);
        chain_.centre_env.configure(fs_, 1.0, 60.0);
        chain_.centre_fast.configure(fs_, 0.2, 120.0);
        chain_.centre_slow.configure(fs_, 15.0, 80.0);
        const BiquadState lp11 = detail::butterworth2(11000.0, fs_, false);
        for (auto& row : chain_.lpf11) { row[0] = lp11; row[1] = lp11; }
        chain_.lfe_lp = detail::butterworth2(85.0, fs_, false);
        lfe_gain_ = std::pow(10.0, cfg_.lfe_gain_db / 20.0);
        if (prof_.crossover_enabled) {
            const BiquadState hp = detail::butterworth2(prof_.crossover_hz, fs_, true);
            const BiquadState lp = detail::butterworth2(prof_.crossover_hz, fs_, false);
            for (int s = 0; s < 8; ++s) {
                xover_hp_[s][0] = hp; xover_hp_[s][1] = hp;
                xover_lp_[s][0] = lp; xover_lp_[s][1] = lp;
            }
        }
        for (std::size_t o = 0; o < 8; ++o) {
            trim_lin_[o] = std::pow(10.0, prof_.trim_db[o] / 20.0);
            const double d = std::llround(prof_.delay_ms[o] * 1e-3 * fs_);
            delay_samples_[o] = (d > 0 && d < static_cast<double>(kMaxDelaySamples))
                                    ? static_cast<std::size_t>(d) : 0;
        }
        limiter_.configure(fs_, cfg_.limiter_threshold_dbfs, cfg_.limiter_release_ms);
        // MC-LOGIC-07: 1st-order allpass decorrelators for generated
        // surrounds (Pascal bilinear, fc = 700 Hz; |H|=1 at all f,
        // so a generated surround can never exceed its source level).
        {
            const double w = 2.0 * kPi * 700.0 / fs_;
            const double tn = std::tan(w * 0.5);
            const double a = (1.0 - tn) / (1.0 + tn);
            BiquadState ap;
            ap.b0 = -a; ap.b1 = 1.0; ap.b2 = 0.0;
            ap.a1 = a; ap.a2 = 0.0;
            for (auto& b : sp_allpass_) b = ap;
        }
    }


    // Deterministic routing matrix for (mask -> profile). Rules:
    //  - identity by canonical slot where present in the profile layout;
    //  - absent FC folds 0.707 into FL/FR (ghost centre);
    //  - absent surrounds fold 0.707 into FL/FR (Lo/Ro declared folds);
    //  - LFE folds at 1.0 into FL/FR only for stereo profiles (.0),
    //    otherwise it feeds the LFE output slot;
    //  - .1/.2 stereo profiles: LFE output = bus LFE (post-crossover sum);
    //  - normGain = 0.55 for stereo downmix profiles, 1.0 for discrete.
    void rebuild_matrix(std::uint64_t mask) noexcept {
        mat_.fill({});
        constexpr double kSide = 0.70710678118654752440;
        const bool has_fc = (mask & mask_of(kFC)) != 0;
        const bool has_lfe = (mask & mask_of(kLFE)) != 0;
        const bool has_bl = (mask & mask_of(kBL)) != 0;
        const bool has_br = (mask & mask_of(kBR)) != 0;
        const bool has_sl = (mask & mask_of(kSL)) != 0;
        const bool has_sr = (mask & mask_of(kSR)) != 0;
        auto at = [&](std::size_t o, int s) -> double& { return mat_[o][static_cast<std::size_t>(s)]; };
        switch (prof_.kind) {
            case OutputProfileKind::kStereo20:
            case OutputProfileKind::kStereo21:
            case OutputProfileKind::kStereo22: {
                norm_gain_ = 0.55;
                at(0, kFL) = 1.0; at(1, kFR) = 1.0;
                if (has_fc) { at(0, kFC) = kSide; at(1, kFC) = kSide; }
                if (has_bl) { at(0, kBL) = kSide; }
                if (has_br) { at(1, kBR) = kSide; }
                if (has_sl) { at(0, kSL) = kSide; }
                if (has_sr) { at(1, kSR) = kSide; }
                if (!has_lfe) { /* nothing to fold */ }
                else if (prof_.kind == OutputProfileKind::kStereo20) {
                    at(0, kLFE) = 1.0; at(1, kLFE) = 1.0;   // declared fold
                } else {
                    // sub outputs duplicate post-crossover LFE bus
                    at(2, kLFE) = 1.0;
                    if (prof_.kind == OutputProfileKind::kStereo22) at(3, kLFE) = 1.0;
                }
                break;
            }
            case OutputProfileKind::kDiscrete51:
            case OutputProfileKind::kDiscrete71: {
                norm_gain_ = 1.0;
                // Canonical profile slot order (fixed, not mask-compacted):
                // 5.1 = FL FR FC LFE SL SR ; 7.1 = FL FR FC LFE BL BR SL SR.
                // Discrete input: identity by slot (absent slot = declared
                // silence, historic behaviour). Stereo input + steering:
                // generated bus slots (FC/SL/SR/BL/BR) reach their outputs.
                static constexpr int k51[6] = {kFL, kFR, kFC, kLFE, kSL, kSR};
                static constexpr int k71[8] = {kFL, kFR, kFC, kLFE, kBL, kBR, kSL, kSR};
                const int* slots = (prof_.kind == OutputProfileKind::kDiscrete51) ? k51 : k71;
                const std::size_t ns = (prof_.kind == OutputProfileKind::kDiscrete51) ? 6u : 8u;
                for (std::size_t o = 0; o < ns && o < n_out_; ++o)
                    at(o, slots[o]) = 1.0;
                break;
            }
            case OutputProfileKind::kCustom: {
                norm_gain_ = 1.0;
                // Identity into profile slots in canonical order, skipping
                // absent slots (compacted like the input convention).
                std::size_t o = 0;
                for (int s = 0; s < 8 && o < n_out_; ++s) {
                    if (!(mask & mask_of(s))) continue;
                    at(o, s) = 1.0; ++o;
                }
                break;
            }
        }
        (void)mask;
    }

    double deesser_apply(double x, BiquadState& bp, detail::EnvU& env,
                         double duck_max) noexcept {
        const double band = bp.run(x);
        const double e = env.run(band);
        const double duck = 1.0 - duck_max * std::min(1.0, e * 4.0);
        return x + (x - band) * (duck - 1.0);
    }

    double channel_chain(int slot, double x, bool fc_active, bool bypass) noexcept {
        if (slot == kFL || slot == kFR) {
            const std::size_t i = (slot == kFL) ? 0u : 1u;
            double y = x;
            if (!bypass) {
                y = front_hp_[i][1].run(front_hp_[i][0].run(y));
                // Fallback rule: no FC in mask => fronts carry ghost-voice
                // protection (light de-esser) in addition to the exciter.
                if (!fc_active) y = deesser_apply(y, front_bp_[i], front_env_[i], 0.22);
                y = front_exc_[i].run(y);
            }
            return y;
        }
        if (slot == kFC) {
            if (bypass) return x;
            double y = deesser_apply(x, chain_.deesser_bp, chain_.deesser_env, 0.25);
            const double ef = chain_.centre_fast.run(y);
            const double es = chain_.centre_slow.run(y);
            const double tr = std::max(0.0, ef - es);
            y *= 1.0 + 0.19 * std::min(1.0, tr * 8.0);  // <= +1.5 dB
            return y;
        }
        if (slot == kLFE) {
            if (bypass) return x;
            return chain_.lfe_lp.run(x) * lfe_gain_;
        }
        // BL/BR/SL/SR
        if (bypass) return x;
        const std::size_t i = static_cast<std::size_t>(slot - kBL);
        return chain_.lpf11[i][1].run(chain_.lpf11[i][0].run(x));
    }

    // --- state -------------------------------------------------------------
    UniversalConfig cfg_{};
    OutputProfile prof_{};
    double fs_ = 0.0;
    std::size_t n_out_ = 2;
    bool configured_ = false;
    std::uint64_t mask_ = kMask2_0;
    std::uint64_t generation_ = 0;
    ChannelChain chain_{};
    // fronts (separate states L/R)
    std::array<std::array<BiquadState, 2>, 2> front_hp_{};
    std::array<detail::ExciterU, 2> front_exc_{};
    std::array<BiquadState, 2> front_bp_{};
    std::array<detail::EnvU, 2> front_env_{};
    double lfe_gain_ = 1.0;
    // crossover (LR4, per canonical slot, 2 stages each)
    std::array<std::array<BiquadState, 2>, 8> xover_hp_{};
    std::array<std::array<BiquadState, 2>, 8> xover_lp_{};
    // MC-LOGIC-07 steering: one 1st-order allpass per generated surround
    // slot (BL,BR,SL,SR -> indices 0..3); coefficients built in build_chain.
    BiquadState sp_allpass_[4];
    // routing
    std::array<std::array<double, 8>, 8> mat_{};
    double norm_gain_ = 0.55;
    // per-output trim/delay
    std::array<double, 8> trim_lin_{};
    std::array<std::size_t, 8> delay_samples_{};
    std::array<std::array<double, kMaxDelaySamples>, 8> delay_{};
    std::array<std::size_t, 8> delay_pos_{};
    detail::LimiterU limiter_{};
    bool fade_active_ = false;
    std::size_t fade_pos_ = 0;
    double fade_gain_ = 1.0;
    double ghost_fade_ = 1.0;
    std::uint64_t clips_ = 0;
    std::uint64_t underruns_ = 0;
    std::uint64_t blocks_ = 0;
};

} // namespace ca::mc::uni

