#include <array>
#include <cmath>
#include <cstdint>
#include <iostream>
#include <vector>
#include "../src/dsp.hpp"

static bool validate_precision(const ca::Filter& filter, int bits) {
    constexpr int kBlocks = 96;
    constexpr int kFramesPerBlock = ca::Dsp::B_MAX * 8;
    std::array<int16_t, ca::Dsp::B_MAX * 2> silence{};
    std::array<int32_t, ca::Dsp::B_MAX * 16 * 2 + 128> a{}, b{}, off{};
    std::vector<int64_t> left, right, replay_left, replay_right;
    left.reserve(kBlocks * kFramesPerBlock);
    right.reserve(kBlocks * kFramesPerBlock);
    replay_left.reserve(kBlocks * kFramesPerBlock);
    replay_right.reserve(kBlocks * kFramesPerBlock);

    ca::DspParams params;
    params.bits = bits;
    params.drift = false;
    params.eq = "off";
    params.gain_db = 0.0;
    params.fade_ms = 40.0;
    params.seed = 0xC0FFEE1234567890ULL;
    params.dither = true;
    ca::Dsp first, replay;
    std::string error;
    if (!first.init(filter, params, error) || !replay.init(filter, params, error)) {
        std::cerr << bits << "-bit TPDF init failed: " << error << "\n";
        return false;
    }
    first.force_gain(1.0);
    replay.force_gain(1.0);
    const int shift = 32 - bits;
    const int64_t divisor = int64_t{1} << shift;
    for (int block = 0; block < kBlocks; ++block) {
        const int n_first = first.process(silence.data(), ca::Dsp::B_MAX, a.data());
        const int n_replay = replay.process(silence.data(), ca::Dsp::B_MAX, b.data());
        if (n_first != kFramesPerBlock || n_first != n_replay) {
            std::cerr << bits << "-bit TPDF block length invalid\n";
            return false;
        }
        for (int i = 0; i < n_first; ++i) {
            left.push_back(a[(size_t)i * 2] / divisor);
            right.push_back(a[(size_t)i * 2 + 1] / divisor);
            replay_left.push_back(b[(size_t)i * 2] / divisor);
            replay_right.push_back(b[(size_t)i * 2 + 1] / divisor);
        }
    }
    if (left != replay_left || right != replay_right) {
        std::cerr << bits << "-bit fixed-seed dither is not reproducible\n";
        return false;
    }

    const size_t count = left.size();
    double mean_l = 0.0, mean_r = 0.0;
    for (size_t i = 0; i < count; ++i) { mean_l += left[i]; mean_r += right[i]; }
    mean_l /= count;
    mean_r /= count;
    double var_l = 0.0, var_r = 0.0, covariance = 0.0;
    for (size_t i = 0; i < count; ++i) {
        const double dl = left[i] - mean_l, dr = right[i] - mean_r;
        var_l += dl * dl;
        var_r += dr * dr;
        covariance += dl * dr;
    }
    var_l /= count;
    var_r /= count;
    covariance /= count;
    const double rho = covariance / std::sqrt(var_l * var_r);
    const double rms_l = std::sqrt(var_l + mean_l * mean_l);
    const double rms_r = std::sqrt(var_r + mean_r * mean_r);
    if (std::fabs(mean_l) > 0.015 || std::fabs(mean_r) > 0.015 ||
        rms_l < 0.43 || rms_l > 0.57 || rms_r < 0.43 || rms_r > 0.57 ||
        std::fabs(rho) > 0.02) {
        std::cerr << bits << "-bit TPDF statistics outside limits: mean=" << mean_l << "/" << mean_r
                  << " RMS=" << rms_l << "/" << rms_r << " rho=" << rho << "\n";
        return false;
    }

    params.dither = false;
    ca::Dsp no_dither;
    if (!no_dither.init(filter, params, error)) {
        std::cerr << bits << "-bit no-dither init failed: " << error << "\n";
        return false;
    }
    no_dither.force_gain(1.0);
    const int n_off = no_dither.process(silence.data(), ca::Dsp::B_MAX, off.data());
    if (n_off != kFramesPerBlock || no_dither.dither_enabled()) {
        std::cerr << bits << "-bit dither-off state/output invalid\n";
        return false;
    }
    for (int i = 0; i < n_off * 2; ++i) {
        if (off[(size_t)i] != 0) {
            std::cerr << bits << "-bit dither-off silence is not zero\n";
            return false;
        }
    }

    ca::Pending live_off;
    live_off.has_dither = true;
    live_off.dither = false;
    first.request(live_off);
    first.service(false);
    first.reclaim_retired();
    if (first.dither_enabled()) {
        std::cerr << bits << "-bit live dither OFF was not applied\n";
        return false;
    }
    ca::Pending live_on;
    live_on.has_dither = true;
    live_on.dither = true;
    first.request(live_on);
    first.service(false);
    first.reclaim_retired();
    if (!first.dither_enabled()) {
        std::cerr << bits << "-bit live dither ON was not applied\n";
        return false;
    }

    std::cout << "PASS " << bits << "-bit TPDF: " << count
              << " samples/channel, RMS=" << rms_l << "/" << rms_r
              << ", L/R rho=" << rho << ", fixed seed and live toggle\n";
    return true;
}

static bool validate_ns2(const ca::Filter& filter, int bits) {
    constexpr int kBlocks = 24;
    constexpr int kFramesPerBlock = ca::Dsp::B_MAX * 8;
    std::array<int16_t, ca::Dsp::B_MAX * 2> input{};
    std::array<int32_t, ca::Dsp::B_MAX * 16 * 2 + 128> a{}, b{};
    ca::DspParams params;
    params.bits = bits;
    params.drift = false;
    params.eq = "off";
    params.gain_db = 0.0;
    params.seed = 0xA11CE55E12345678ULL;
    params.dither = true;
    params.dither_mode = ca::PcmDitherMode::TpdfNs2;
    ca::Dsp first, replay;
    std::string error;
    if (!first.init(filter, params, error) || !replay.init(filter, params, error)) {
        std::cerr << bits << "-bit NS2 init failed: " << error << "\n";
        return false;
    }
    first.force_gain(1.0); replay.force_gain(1.0);
    const int shift = 32 - bits;
    const int64_t qlo = -(int64_t{1} << (bits - 1));
    const int64_t qhi = (int64_t{1} << (bits - 1)) - 1;
    uint64_t compared = 0;
    for (int block = 0; block < kBlocks; ++block) {
        for (int i = 0; i < ca::Dsp::B_MAX; ++i) {
            const double phase = 2.0 * 3.14159265358979323846 * 997.0 * (block * ca::Dsp::B_MAX + i) / 44100.0;
            const auto sample = static_cast<int16_t>(std::lrint(11000.0 * std::sin(phase)));
            input[(size_t)i * 2] = sample;
            input[(size_t)i * 2 + 1] = static_cast<int16_t>(std::lrint(7000.0 * std::sin(phase + 0.31)));
        }
        const int na = first.process(input.data(), ca::Dsp::B_MAX, a.data());
        const int nb = replay.process(input.data(), ca::Dsp::B_MAX, b.data());
        if (na != kFramesPerBlock || na != nb) {
            std::cerr << bits << "-bit NS2 block length invalid\n"; return false;
        }
        for (int i = 0; i < na * 2; ++i) {
            if (a[(size_t)i] != b[(size_t)i]) {
                std::cerr << bits << "-bit NS2 fixed-seed output not reproducible\n"; return false;
            }
            const int64_t q = static_cast<int64_t>(a[(size_t)i]) / (int64_t{1} << shift);
            if (q < qlo || q > qhi) {
                std::cerr << bits << "-bit NS2 output out of valid-bit range\n"; return false;
            }
            ++compared;
        }
    }
    if (first.dither_mode() != ca::PcmDitherMode::TpdfNs2 ||
        std::string(first.dither_mode_label()) != "tpdf_ns2" || first.clips() != 0) {
        std::cerr << bits << "-bit NS2 mode/status/clipping check failed\n"; return false;
    }
    ca::Pending switch_to_tpdf;
    switch_to_tpdf.has_dither_mode = true;
    switch_to_tpdf.dither_mode = ca::PcmDitherMode::Tpdf;
    first.request(switch_to_tpdf);
    first.service(false);
    if (first.dither_mode() != ca::PcmDitherMode::Tpdf) {
        std::cerr << bits << "-bit NS2 -> TPDF live transition failed\n"; return false;
    }
    std::cout << "PASS " << bits << "-bit TPDF+NS2: " << compared
              << " quantized channel samples, deterministic, bounded, no overload\n";
    return true;
}

static bool validate_new_modes(const ca::Filter& filter, int bits) {
    const std::array<ca::PcmDitherMode, 7> modes = {
        ca::PcmDitherMode::Off, ca::PcmDitherMode::Tpdf, ca::PcmDitherMode::HpTpdf,
        ca::PcmDitherMode::TpdfNs1, ca::PcmDitherMode::TpdfNs2,
        ca::PcmDitherMode::HpTpdfNs1, ca::PcmDitherMode::HpTpdfNs2
    };
    std::array<int16_t, ca::Dsp::B_MAX * 2> silence{};
    std::array<int32_t, ca::Dsp::B_MAX * 16 * 2 + 128> a{}, b{};
    for (const auto mode : modes) {
        ca::DspParams params; params.bits = bits; params.drift = false; params.eq = "off";
        params.gain_db = 0.0; params.seed = 0x123456789ABCDEF0ULL; params.dither = mode != ca::PcmDitherMode::Off;
        params.dither_mode = mode;
        ca::Dsp first, replay; std::string error;
        if (!first.init(filter, params, error) || !replay.init(filter, params, error)) return false;
        first.force_gain(1.0); replay.force_gain(1.0);
        const int na = first.process(silence.data(), ca::Dsp::B_MAX, a.data());
        const int nb = replay.process(silence.data(), ca::Dsp::B_MAX, b.data());
        if (na != nb || na != ca::Dsp::B_MAX * filter.L ||
            !std::equal(a.begin(), a.begin() + na * 2, b.begin()) ||
            std::string(first.dither_mode_label()) != ca::pcm_dither_mode_name(mode)) {
            std::cerr << bits << "-bit dither profile failed deterministic/status test: "
                      << ca::pcm_dither_mode_name(mode) << "\n"; return false;
        }
        const int64_t lo = -(int64_t{1} << (bits - 1));
        const int64_t hi = (int64_t{1} << (bits - 1)) - 1;
        const int shift = 32 - bits;
        for (int i = 0; i < na * 2; ++i) {
            const int64_t q = static_cast<int64_t>(a[(size_t)i]) / (int64_t{1} << shift);
            if (q < lo || q > hi) { std::cerr << "quantizer out of range\n"; return false; }
        }
    }
    // The DSP block must use nearest-even internally and restore the caller's mode.
    ca::DspParams round_params; round_params.bits = bits; round_params.drift = false;
    round_params.eq = "off"; round_params.gain_db = 0.0; round_params.dither = false;
    ca::Dsp rounding_dsp; std::string rounding_error;
    if (!rounding_dsp.init(filter, round_params, rounding_error)) return false;
    const int old_round = std::fegetround();
    if (old_round != -1) {
        std::fesetround(FE_DOWNWARD);
        rounding_dsp.force_gain(1.0);
        (void)rounding_dsp.process(silence.data(), ca::Dsp::B_MAX, a.data());
        const int after_round = std::fegetround();
        std::fesetround(old_round);
        if (after_round != FE_DOWNWARD) { std::cerr << "rounding mode was not restored\n"; return false; }
    }
    ca::PcmDitherMode parsed{};
    for (const char* name : {"off", "tpdf", "tpdf_ns1", "tpdf_ns2", "hp_tpdf", "hp_tpdf_ns1", "hp_tpdf_ns2"})
        if (!ca::parse_pcm_dither_mode(name, parsed) || std::string(ca::pcm_dither_mode_name(parsed)) != name) return false;
    if (ca::parse_pcm_dither_mode("shibata_magic", parsed)) return false;
    std::cout << "PASS " << bits << "-bit: seven dither/NS profiles deterministic and bounded\n";
    return true;
}

int main(int argc, char** argv) {
    if (argc != 2) {
        std::cerr << "usage: test_dither_toggle <filter.caf>\n";
        return 2;
    }
    ca::Filter filter;
    std::string error;
    if (!filter.load(argv[1], error)) {
        std::cerr << "filter load failed: " << error << "\n";
        return 1;
    }
    for (const int bits : {16, 24, 32}) {
        if (!validate_precision(filter, bits)) return 1;
        if (!validate_ns2(filter, bits)) return 1;
        if (!validate_new_modes(filter, bits)) return 1;
    }
    return 0;
}
