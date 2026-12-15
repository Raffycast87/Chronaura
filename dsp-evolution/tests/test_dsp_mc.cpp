// MC-DSP-01 offline qualification for the multichannel DSP core.
// Pure numeric checks: no device, no OS audio API. Exits 0 on PASS.
#include "dsp_mc.hpp"

#include <cmath>
#include <cstdio>
#include <limits>
#include <memory>
#include <vector>

namespace {

int failures = 0;
void check(bool ok, const char* what) {
    if (!ok) { std::fprintf(stderr, "FAIL: %s\n", what); ++failures; }
}

double mag_db(double lin) { return 20.0 * std::log10(std::max(lin, 1e-300)); }

// Feed a steady sine at freq_hz through a 1-in/1-out profile and return the
// steady-state amplitude ratio measured over the last quarter of samples.
double steady_gain(ca::mc::McConfig& cfg, double fs, double freq) {
    auto dsp_holder = std::make_unique<ca::mc::McDsp>(); ca::mc::McDsp& dsp = *dsp_holder;
    std::string err;
    if (!dsp.configure(cfg, fs, err)) return -1.0;
    const std::size_t n_in = cfg.input_channels;
    const std::size_t n_out = cfg.output_channels;
    const std::size_t n = 48000;
    std::vector<double> in(n * n_in, 0.0), out(n * n_out, 0.0);
    for (std::size_t i = 0; i < n; ++i) {
        const double t = static_cast<double>(i) / fs;
        // Drive input channel 0 only; the caller selects which output row
        // carries the measured band through its matrices.
        in[i * n_in] = 0.5 * std::sin(2.0 * ca::mc::kPi * freq * t);
    }
    for (std::size_t off = 0; off < n; off += 4096) {
        const std::size_t take = std::min<std::size_t>(4096, n - off);
        dsp.process(in.data() + off * n_in, take, out.data() + off * n_out);
    }
    // Measure the output channel with the largest steady-state peak.
    double best = 0.0;
    for (std::size_t o = 0; o < n_out; ++o) {
        double peak = 0.0;
        for (std::size_t i = n - n / 4; i < n; ++i)
            peak = std::max(peak, std::fabs(out[i * n_out + o]));
        best = std::max(best, peak);
    }
    return best / 0.5;
}

void test_identity_6ch() {
    ca::mc::McConfig cfg;
    cfg.input_channels = 6;
    cfg.output_channels = 6;
    for (std::size_t ch = 0; ch < 6; ++ch) { cfg.matrix_high[ch][ch] = 1.0; cfg.gain_db[ch] = 0.0; }
    auto dsp_holder = std::make_unique<ca::mc::McDsp>(); ca::mc::McDsp& dsp = *dsp_holder;
    std::string err;
    check(dsp.configure(cfg, 48000.0, err), "identity 6ch configure");
    std::vector<double> in(64 * 6), out(64 * 6);
    for (std::size_t i = 0; i < in.size(); ++i) in[i] = 0.25 * std::sin(static_cast<double>(i) * 0.01);
    const std::size_t done = dsp.process(in.data(), 64, out.data());
    check(done == 64, "identity 6ch processed frames");
    double max_err = 0.0;
    for (std::size_t i = 0; i < in.size(); ++i) max_err = std::max(max_err, std::fabs(in[i] - out[i]));
    check(max_err < 1e-12, "identity 6ch sample-exact");
}

void test_s16_roundtrip_exact() {
    const std::int16_t in[4] = {0, 16384, -16384, 32767};
    double mid[4];
    ca::mc::s16_interleaved_to_double(in, 4, 1, mid);
    std::int32_t out[4];
    ca::mc::double_to_s32_left_aligned(mid, 4, 1, out);
    check(out[0] == 0, "roundtrip zero");
    check(out[1] == (16384 << 16), "roundtrip 16384");
    check(out[2] == static_cast<std::int32_t>(static_cast<std::uint32_t>(-16384) << 16),
          "roundtrip -16384");
    check(out[3] == (32767 << 16), "roundtrip 32767 top-16 exact");
}

void test_lr4_crossover_bands() {
    ca::mc::McConfig bass = ca::mc::config_5_1_bass_managed(80.0);
    // High band passes 1 kHz on FL, strongly rejects 30 Hz.
    ca::mc::McConfig hi = bass;
    hi.matrix_high.fill({});
    hi.matrix_low.fill({});
    hi.matrix_high[0][0] = 1.0;
    const double g_hi_1k = steady_gain(hi, 48000.0, 1000.0);
    const double g_hi_30 = steady_gain(hi, 48000.0, 30.0);
    check(g_hi_1k > 0.99 && g_hi_1k < 1.01, "LR4 high band pass at 1 kHz");
    // LR4 (24 dB/oct): 30 Hz is ~1.42 octaves below the 80 Hz crossover,
    // so ~-34 dB is the physically correct expectation (not -50 dB).
    check(mag_db(g_hi_30) < -30.0 && mag_db(g_hi_30) > -40.0,
          "LR4 high band rejects 30 Hz (~-34 dB)");
    const double g_hi_20 = steady_gain(hi, 48000.0, 20.0);
    check(mag_db(g_hi_20) < -44.0, "LR4 high band rejects 20 Hz (< -44 dB)");
    // Low band passes 30 Hz onto the LFE output, rejects 1 kHz.
    ca::mc::McConfig lo = bass;
    lo.matrix_high.fill({});
    lo.matrix_low.fill({});
    lo.matrix_low[3][0] = 1.0;  // FL low -> LFE
    const double g_lo_30 = steady_gain(lo, 48000.0, 30.0);
    const double g_lo_1k = steady_gain(lo, 48000.0, 1000.0);
    // 30 Hz is well inside the LP passband: magnitude ~1 (small bilinear
    // droop allowed), not exactly unity.
    check(g_lo_30 > 0.97 && g_lo_30 < 1.01, "LR4 low band pass at 30 Hz");
    check(mag_db(g_lo_1k) < -50.0, "LR4 low band rejects 1 kHz (< -50 dB)");
    // Complementarity at crossover: HP+LP sum magnitude ~1 at 80 Hz (LR4).
    ca::mc::McConfig both = bass;
    both.matrix_high.fill({});
    both.matrix_low.fill({});
    both.matrix_high[0][0] = 1.0;
    both.matrix_low[0][0] = 1.0;
    const double g_sum = steady_gain(both, 48000.0, 80.0);
    check(g_sum > 0.98 && g_sum < 1.02, "LR4 HP+LP sum ~unity at crossover");
}

void test_bass_management_routing() {
    auto cfg = ca::mc::config_5_1_bass_managed(80.0);
    auto dsp_holder = std::make_unique<ca::mc::McDsp>(); ca::mc::McDsp& dsp = *dsp_holder;
    std::string err;
    check(dsp.configure(cfg, 48000.0, err), "bass mgmt configure");
    const std::size_t n = 48000;
    std::vector<double> in(n * 6, 0.0), out(n * 6, 0.0);
    for (std::size_t i = 0; i < n; ++i)
        in[i * 6 + 0] = 0.5 * std::sin(2.0 * ca::mc::kPi * 30.0 * static_cast<double>(i) / 48000.0);
    for (std::size_t off = 0; off < n; off += 4096) {
        const std::size_t take = std::min<std::size_t>(4096, n - off);
        dsp.process(in.data() + off * 6, take, out.data() + off * 6);
    }
    double fl_peak = 0.0, lfe_peak = 0.0;
    for (std::size_t i = n - n / 4; i < n; ++i) {
        fl_peak = std::max(fl_peak, std::fabs(out[i * 6 + 0]));
        lfe_peak = std::max(lfe_peak, std::fabs(out[i * 6 + 3]));
    }
    check(mag_db(fl_peak / 0.5) < -30.0, "bass mgmt: FL rejects 30 Hz (~-34 dB)");
    check(lfe_peak / 0.5 > 0.98 && lfe_peak / 0.5 < 1.02, "bass mgmt: LFE carries 30 Hz");
}

void test_downmix_coefficients() {
    auto cfg = ca::mc::config_5_1_to_stereo_downmix();
    auto dsp_holder = std::make_unique<ca::mc::McDsp>(); ca::mc::McDsp& dsp = *dsp_holder;
    std::string err;
    check(dsp.configure(cfg, 48000.0, err), "downmix configure");
    const double in[6] = {0.1, 0.2, 0.3, 0.9, 0.4, 0.5};
    double out[2] = {0.0, 0.0};
    check(dsp.process(in, 1, out) == 1, "downmix one frame");
    const double k = 0.70710678118654752440;
    check(std::fabs(out[0] - (0.1 + k * 0.3 + k * 0.4)) < 1e-12, "downmix L exact");
    check(std::fabs(out[1] - (0.2 + k * 0.3 + k * 0.5)) < 1e-12, "downmix R exact");
}

void test_delay_and_gain() {
    ca::mc::McConfig cfg;
    cfg.input_channels = 1;
    cfg.output_channels = 1;
    cfg.matrix_high[0][0] = 1.0;
    cfg.delay_samples[0] = 3;
    auto dsp_holder = std::make_unique<ca::mc::McDsp>(); ca::mc::McDsp& dsp = *dsp_holder;
    std::string err;
    check(dsp.configure(cfg, 48000.0, err), "delay configure");
    const double in[6] = {0.5, 0.0, 0.0, 0.0, 0.0, 0.0};
    double out[6] = {};
    dsp.process(in, 6, out);
    check(out[0] == 0.0 && out[1] == 0.0 && out[2] == 0.0, "delay: silence before tap");
    check(std::fabs(out[3] - 0.5) < 1e-12, "delay: impulse at sample 3 exact");
    check(out[4] == 0.0 && out[5] == 0.0, "delay: nothing after impulse");

    ca::mc::McConfig g;
    g.input_channels = 1;
    g.output_channels = 1;
    g.matrix_high[0][0] = 1.0;
    g.gain_db[0] = -6.020599913279624;
    auto dsp2_holder = std::make_unique<ca::mc::McDsp>(); ca::mc::McDsp& dsp2 = *dsp2_holder;
    check(dsp2.configure(g, 48000.0, err), "gain configure");
    const double one = 0.8;
    double og = 0.0;
    dsp2.process(&one, 1, &og);
    check(std::fabs(og - 0.4) < 1e-9, "gain -6.02 dB halves amplitude");
}


void test_fail_closed_validation() {
    std::string err;
    auto dsp_holder = std::make_unique<ca::mc::McDsp>(); ca::mc::McDsp& dsp = *dsp_holder;
    ca::mc::McConfig bad;
    bad.input_channels = 6;
    bad.output_channels = 6;
    bad.matrix_high[0][0] = std::numeric_limits<double>::quiet_NaN();
    check(!dsp.configure(bad, 48000.0, err), "NaN coefficient rejected");
    check(!err.empty(), "NaN rejection carries a reason");
    check(!dsp.configured(), "rejected config leaves DSP unconfigured");

    ca::mc::McConfig bad2;
    bad2.input_channels = 3;
    bad2.output_channels = 3;
    bad2.matrix_high[0][0] = 1.0;
    check(!dsp.configure(bad2, 0.0, err), "zero sample rate rejected");

    ca::mc::McConfig bad3 = ca::mc::config_5_1_bass_managed(30000.0);
    check(!dsp.configure(bad3, 48000.0, err), "crossover above Nyquist rejected");

    ca::mc::McConfig bad4;
    bad4.input_channels = 9;
    bad4.output_channels = 2;
    check(!dsp.configure(bad4, 48000.0, err), "9 input channels rejected (max 8)");

    ca::mc::McConfig bad5;
    bad5.input_channels = 1;
    bad5.output_channels = 1;
    bad5.matrix_high[0][0] = 1.0;
    bad5.gain_db[0] = 30.0;
    check(!dsp.configure(bad5, 48000.0, err), "gain +30 dB rejected (> +12)");
}

void test_nonfinite_and_clamp_guard() {
    ca::mc::McConfig cfg;
    cfg.input_channels = 1;
    cfg.output_channels = 1;
    cfg.matrix_high[0][0] = 10.0;
    auto dsp_holder = std::make_unique<ca::mc::McDsp>(); ca::mc::McDsp& dsp = *dsp_holder;
    std::string err;
    check(dsp.configure(cfg, 48000.0, err), "guard configure");
    const double nan = std::numeric_limits<double>::quiet_NaN();
    const double in[3] = {nan, 0.5, -0.5};
    double out[3] = {};
    dsp.process(in, 3, out);
    check(out[0] == 0.0, "NaN input produces silence");
    check(out[1] < 1.0 && out[1] > 0.99, "positive overload clamped below FS");
    check(out[2] == -1.0, "negative overload clamped at -1.0");
    check(dsp.clips() >= 3, "clips counted (NaN + 2 clamps)");
}

void test_block_invariance() {
    auto cfg = ca::mc::config_5_1_bass_managed(80.0);
    auto a_holder = std::make_unique<ca::mc::McDsp>(); auto b_holder = std::make_unique<ca::mc::McDsp>(); ca::mc::McDsp& a = *a_holder; ca::mc::McDsp& b = *b_holder;
    std::string err;
    check(a.configure(cfg, 48000.0, err) && b.configure(cfg, 48000.0, err),
          "block invariance configure");
    const std::size_t n = 8192;
    std::vector<double> in(n * 6), oa(n * 6), ob(n * 6);
    for (std::size_t i = 0; i < in.size(); ++i)
        in[i] = 0.3 * std::sin(static_cast<double>(i) * 0.003);
    a.process(in.data(), n, oa.data());
    for (std::size_t f = 0; f < n; f += 17) {
        const std::size_t take = std::min<std::size_t>(17, n - f);
        b.process(in.data() + f * 6, take, ob.data() + f * 6);
    }
    double max_err = 0.0;
    for (std::size_t i = 0; i < in.size(); ++i)
        max_err = std::max(max_err, std::fabs(oa[i] - ob[i]));
    check(max_err == 0.0, "block invariance bit-exact (whole vs split)");
}

} // namespace

int main() {
    test_identity_6ch();
    test_s16_roundtrip_exact();
    test_lr4_crossover_bands();
    test_bass_management_routing();
    test_downmix_coefficients();
    test_delay_and_gain();
    test_fail_closed_validation();
    test_nonfinite_and_clamp_guard();
    test_block_invariance();
    if (failures != 0) {
        std::fprintf(stderr, "MC DSP TEST FAIL: %d failure(s)\n", failures);
        return 1;
    }
    std::printf("PASS MC DSP: identity, LR4 bands, bass mgmt, downmix, delay/gain, "
                "fail-closed validation, guards, block invariance\n");
    return 0;
}
