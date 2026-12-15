// MC-DSP-01 (TV downmix core) offline qualification.
// Pure numeric checks: no device, no OS audio API. Exits 0 on PASS.
#include "dsp_mc_tv_downmix.hpp"

#include <cmath>
#include <cstdio>
#include <limits>
#include <memory>
#include <string>
#include <vector>

namespace {

int failures = 0;
void check(bool ok, const char* what) {
    if (!ok) { std::fprintf(stderr, "FAIL: %s\n", what); ++failures; }
}
double mag_db(double lin) { return 20.0 * std::log10(std::max(lin, 1e-300)); }

using Tv = ca::mc::tv::TvToStereoDsp;
using Cfg = ca::mc::tv::TvDownmixConfig;

std::unique_ptr<Tv> make(const Cfg& cfg) {
    auto d = std::make_unique<Tv>();
    std::string err;
    if (!d->configure(cfg, err)) {
        std::fprintf(stderr, "configure rejected: %s\n", err.c_str());
        check(false, "configure");
    }
    return d;
}

void test_exact_downmix_bypass() {
    Cfg cfg; cfg.bypass_channel_processing = true; cfg.limiter_enabled = false;
    auto dsp = make(cfg);
    const double in[6] = {0.1, 0.2, 0.3, 0.4, 0.5, 0.6};
    double out[2] = {0.0, 0.0};
    check(dsp->process_block(in, 1, out) == 1, "bypass one frame");
    const double el = ca::mc::tv::kDownmixNorm * (0.1 + 0.707 * 0.3 + 0.707 * 0.5 + 0.4);
    const double er = ca::mc::tv::kDownmixNorm * (0.2 + 0.707 * 0.3 + 0.707 * 0.6 + 0.4);
    check(std::fabs(out[0] - el) < 1e-12, "exact downmix L (spec matrix incl LFE)");
    check(std::fabs(out[1] - er) < 1e-12, "exact downmix R (spec matrix incl LFE)");
}

void test_stereo_passthrough_bypass() {
    Cfg cfg; cfg.input_channels = 2;
    cfg.bypass_channel_processing = true; cfg.limiter_enabled = false;
    auto dsp = make(cfg);
    const double in[4] = {0.25, -0.5, 0.1, 0.2};
    double out[4] = {};
    dsp->process_block(in, 2, out);
    check(std::fabs(out[0] - 0.55 * 0.25) < 1e-12, "2.0 bypass L = 0.55*L");
    check(std::fabs(out[2] - 0.55 * 0.1) < 1e-12, "2.0 bypass second frame");
}

// Steady sine into one input channel; measure peak on one output channel
// over the last quarter (states settled). freq_hz; channel indices 0..5.
double steady_peak(const Cfg& cfg, int in_ch, int out_ch, double freq, double amp) {
    auto dsp = make(cfg);
    const std::size_t n_in = static_cast<std::size_t>(cfg.input_channels);
    const std::size_t n = 48000;
    std::vector<double> in(n * n_in, 0.0), out(n * 2, 0.0);
    for (std::size_t i = 0; i < n; ++i) {
        const double t = static_cast<double>(i) / 48000.0;
        in[i * n_in + static_cast<std::size_t>(in_ch)] =
            amp * std::sin(2.0 * ca::mc::kPi * freq * t);
    }
    for (std::size_t off = 0; off < n; off += 2048) {
        const std::size_t take = std::min<std::size_t>(2048, n - off);
        dsp->process_block(in.data() + off * n_in, take, out.data() + off * 2);
    }
    double peak = 0.0;
    for (std::size_t i = n - n / 4; i < n; ++i)
        peak = std::max(peak, std::fabs(out[i * 2 + static_cast<std::size_t>(out_ch)]));
    return peak;
}

void test_real_chain_filters() {
    Cfg cfg;  // real chain, limiter on, amp small enough to stay below it
    // Front HP30: 1 kHz passes (~-0 dB referred to 0.55 norm), 15 Hz cut.
    const double g1k = steady_peak(cfg, 0, 0, 1000.0, 0.2) / (0.2 * 0.55);
    check(g1k > 0.9 && g1k < 1.25, "front HP30 passes 1 kHz");
    const double g15 = steady_peak(cfg, 0, 0, 15.0, 0.2) / (0.2 * 0.55);
    // LR4 HP @30 Hz: one octave below cutoff is ~-24.6 dB (2x Butterworth-2).
    check(mag_db(g15) < -20.0 && mag_db(g15) > -32.0,
          "front HP30 @15 Hz ~-24.6 dB (24 dB/oct LR4)");
    // Surround LPF 11 kHz: 1 kHz passes, 18 kHz strongly cut.
    const double s1k = steady_peak(cfg, 4, 0, 1000.0, 0.2) / (0.2 * 0.55 * 0.707);
    check(s1k > 0.9 && s1k < 1.1, "surround LPF passes 1 kHz");
    const double s18 = steady_peak(cfg, 4, 0, 18000.0, 0.2) / (0.2 * 0.55 * 0.707);
    // 0.71 oct above 11 kHz, 24 dB/oct, plus bilinear warping near Nyquist.
    check(mag_db(s18) < -12.0, "surround LPF rejects 18 kHz");
    // LFE: LP 85 Hz + -4.5 dB: 40 Hz ~ -4.5 dB, 500 Hz far below.
    const double lfe_g = std::pow(10.0, ca::mc::tv::kLfeGainDb / 20.0);
    const double l40 = steady_peak(cfg, 3, 0, 40.0, 0.2) / (0.2 * 0.55 * lfe_g);
    // Single Butterworth-2 @85 Hz: |H(40)| ~= 0.98 (bilinear droop allowed).
    check(l40 > 0.92 && l40 < 1.05, "LFE LP85+(-4.5 dB) passes 40 Hz at nominal gain");
    const double l500 = steady_peak(cfg, 3, 0, 500.0, 0.2) / (0.2 * 0.55 * lfe_g);
    // Single Butterworth-2 @85 Hz (12 dB/oct): 500 Hz is ~-30 dB.
    check(mag_db(l500) < -25.0 && mag_db(l500) > -40.0,
          "LFE LP85 @500 Hz ~-30 dB (12 dB/oct)");
    // Centre at 1 kHz (below de-esser band) passes at nominal fold gain.
    const double c1k = steady_peak(cfg, 2, 0, 1000.0, 0.2) / (0.2 * 0.55 * 0.707);
    check(c1k > 0.7 && c1k < 1.4, "centre passes 1 kHz (de-esser band is 6 kHz)");
    // Centre sibilance: steady 6 kHz must be ducked vs the no-processing ref.
    Cfg ref = cfg; ref.centre_processing = false; ref.front_exciter = false;
    const double c6 = steady_peak(cfg, 2, 0, 6000.0, 0.2);
    const double c6r = steady_peak(ref, 2, 0, 6000.0, 0.2);
    check(c6 < 0.97 * c6r, "centre de-esser ducks steady 6 kHz");
}

void test_limiter_never_exceeds_ceiling() {
    Cfg cfg;
    auto dsp = make(cfg);
    const double in[6] = {0.9, 0.9, 0.9, 0.9, 0.9, 0.9};
    double out[2] = {0.0, 0.0};
    dsp->process_block(in, 1, out);
    const double ceil = std::pow(10.0, -0.5 / 20.0);
    check(std::fabs(out[0]) <= ceil + 1e-12, "limiter caps hot frame L at -0.5 dBFS");
    check(std::fabs(out[1]) <= ceil + 1e-12, "limiter caps hot frame R at -0.5 dBFS");
    check(dsp->limited_samples() >= 1, "limiter activity counted");
}


void test_layout_switch_no_click() {
    Cfg cfg; cfg.bypass_channel_processing = true; cfg.limiter_enabled = false;
    auto dsp = make(cfg);
    // Constant 5.1 input, then switch to 2.0 at a block boundary. After the
    // 96-sample anti-pop ramp the C/LFE/surround contribution must be gone
    // and the per-sample step during the ramp must stay small (no click).
    const std::size_t n = 4096;
    std::vector<double> in6(n * 6), in2(n * 2), out(n * 2);
    for (std::size_t i = 0; i < n; ++i) {
        in6[i * 6 + 0] = 0.2; in6[i * 6 + 1] = 0.2; in6[i * 6 + 2] = 0.5;
        in6[i * 6 + 3] = 0.4; in6[i * 6 + 4] = 0.3; in6[i * 6 + 5] = 0.3;
        in2[i * 2 + 0] = 0.2; in2[i * 2 + 1] = 0.2;
    }
    dsp->process_block(in6.data(), n, out.data());
    const double steady51 = out[(n - 1) * 2];
    check(dsp->set_input_channels(2), "switch 6->2 accepted");
    check(!dsp->set_input_channels(3), "invalid layout 3 rejected");
    dsp->process_block(in2.data(), n, out.data());
    double max_step = 0.0;
    for (std::size_t i = 1; i < n; ++i)
        max_step = std::max(max_step, std::fabs(out[i * 2] - out[(i - 1) * 2]));
    check(max_step < 0.01, "no click: ramp steps are tiny");
    check(std::fabs(out[(n - 1) * 2] - 0.55 * 0.2) < 1e-12,
          "after ramp, 2.0 output has no extra-channel contribution");
    check(steady51 > 0.11 + 0.55 * (0.707 * 0.5 + 0.707 * 0.3 + 0.4) - 1e-9,
          "5.1 steady state includes extras");
    check(dsp->set_input_channels(6), "switch 2->6 accepted");
}

void test_block_invariance_and_guards() {
    Cfg cfg;
    auto a = make(cfg); auto b = make(cfg);
    const std::size_t n = 8192;
    std::vector<double> in(n * 6), oa(n * 2), ob(n * 2);
    for (std::size_t i = 0; i < in.size(); ++i)
        in[i] = 0.3 * std::sin(static_cast<double>(i) * 0.003);
    a->process_block(in.data(), n, oa.data());
    for (std::size_t f = 0; f < n; f += 17) {
        const std::size_t take = std::min<std::size_t>(17, n - f);
        b->process_block(in.data() + f * 6, take, ob.data() + f * 2);
    }
    double max_err = 0.0;
    for (std::size_t i = 0; i < oa.size(); ++i)
        max_err = std::max(max_err, std::fabs(oa[i] - ob[i]));
    check(max_err == 0.0, "block invariance bit-exact (whole vs split)");

    const double nan = std::numeric_limits<double>::quiet_NaN();
    const double bad[6] = {nan, 0.1, 0.1, 0.1, 0.1, 0.1};
    double o2[2] = {9.0, 9.0};
    a->process_block(bad, 1, o2);
    bool finite = std::isfinite(o2[0]) && std::isfinite(o2[1]);
    check(finite, "NaN input produces finite output");
    std::string err;
    Cfg badcfg; badcfg.input_channels = 4;
    check(!a->configure(badcfg, err) && !err.empty(), "4ch input rejected fail-closed");
    Cfg badcfg2; badcfg2.sample_rate = 12000.0;
    check(!a->configure(badcfg2, err), "12 kHz sample rate rejected (HF filters)");
}

} // namespace

int main() {
    test_exact_downmix_bypass();
    test_stereo_passthrough_bypass();
    test_real_chain_filters();
    test_limiter_never_exceeds_ceiling();
    test_layout_switch_no_click();
    test_block_invariance_and_guards();
    if (failures != 0) {
        std::fprintf(stderr, "TV DSP TEST FAIL: %d failure(s)\n", failures);
        return 1;
    }
    std::printf("PASS TV DSP: exact downmix, real chain filters, limiter ceiling, "
                "layout switch w/o click, block invariance, fail-closed\n");
    return 0;
}


