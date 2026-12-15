// MC-DSP-03 offline qualification: universal channel-mask DSP core.
// Pure numeric checks, no device/OS audio. Exits 0 on PASS.
#include "dsp_mc_universal.hpp"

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
using namespace ca::mc::uni;
using UD = UniversalDsp;

std::uint64_t mask51() { return mask_of(kFL)|mask_of(kFR)|mask_of(kFC)|mask_of(kLFE)|mask_of(kSL)|mask_of(kSR); }
std::uint64_t mask71() { return mask51() | mask_of(kBL) | mask_of(kBR); }
std::uint64_t mask10() { return mask_of(kFL); }
std::uint64_t mask21() { return mask_of(kFL)|mask_of(kFR)|mask_of(kLFE); }
std::uint64_t mask31() { return mask_of(kFL)|mask_of(kFR)|mask_of(kFC)|mask_of(kLFE); }

std::unique_ptr<UD> make(const UniversalConfig& cfg, const OutputProfile& prof) {
    auto d = std::make_unique<UD>();
    std::string err;
    if (!d->configure(cfg, prof, err)) {
        std::fprintf(stderr, "configure rejected: %s\n", err.c_str());
        check(false, "configure");
    }
    return d;
}

OutputProfile stereo20() { OutputProfile p; p.kind = OutputProfileKind::kStereo20; p.output_channels = 2; return p; }
OutputProfile stereo22xo() { OutputProfile p; p.kind = OutputProfileKind::kStereo22; p.output_channels = 4; p.crossover_enabled = true; p.crossover_hz = 80.0; return p; }
OutputProfile disc51() { OutputProfile p; p.kind = OutputProfileKind::kDiscrete51; p.output_channels = 6; return p; }
OutputProfile disc71() { OutputProfile p; p.kind = OutputProfileKind::kDiscrete71; p.output_channels = 8; return p; }

// Feed constant DC-ish frames of one compacted input slot through bypass
// routing and return the steady output vector (last sample).
std::vector<double> steady(const UniversalConfig& cfg, const OutputProfile& prof,
                           std::uint64_t mask, const std::vector<double>& slot_vals,
                           std::size_t frames = 2048) {
    auto dsp = make(cfg, prof);
    BlockHeader hdr{mask, 1};
    std::size_t n_in = 0;
    for (int s = 0; s < 8; ++s) if (mask & mask_of(s)) ++n_in;
    std::vector<double> in(frames * n_in, 0.0), out(frames * prof.output_channels, 0.0);
    std::size_t k = 0;
    for (int s = 0; s < 8; ++s) {
        if (!(mask & mask_of(s))) continue;
        for (std::size_t f = 0; f < frames; ++f) in[f * n_in + k] = slot_vals[s];
        ++k;
    }
    dsp->process_block(in.data(), frames, hdr, out.data());
    return std::vector<double>(out.end() - static_cast<std::ptrdiff_t>(prof.output_channels), out.end());
}

void test_permutations_bypass() {
    UniversalConfig cfg; cfg.bypass_channel_processing = true; cfg.limiter_enabled = false;
    {   // 5.1 -> 2.0 declared folds, norm 0.55, LFE folded at 1.0
        std::vector<double> v(8, 0.0);
        v[kFL]=0.1; v[kFR]=0.2; v[kFC]=0.3; v[kLFE]=0.4; v[kSL]=0.5; v[kSR]=0.6;
        auto o = steady(cfg, stereo20(), mask51(), v);
        const double el = 0.55 * (0.1 + 0.70710678 * 0.3 + 0.70710678 * 0.5 + 0.4);
        const double er = 0.55 * (0.2 + 0.70710678 * 0.3 + 0.70710678 * 0.6 + 0.4);
        check(std::fabs(o[0] - el) < 1e-9, "perm 5.1->2.0 L");
        check(std::fabs(o[1] - er) < 1e-9, "perm 5.1->2.0 R");
    }
    {   // 2.0 -> 2.0 passthrough at 0.55
        std::vector<double> v(8, 0.0); v[kFL]=0.4; v[kFR]=-0.2;
        auto o = steady(cfg, stereo20(), kMask2_0, v);
        check(std::fabs(o[0] - 0.55 * 0.4) < 1e-12, "perm 2.0->2.0 L");
        check(std::fabs(o[1] - 0.55 * -0.2) < 1e-12, "perm 2.0->2.0 R");
    }
    {   // 1.0 -> 2.0: mono FL duplicated to L only (declared), R silent
        std::vector<double> v(8, 0.0); v[kFL]=0.5;
        auto o = steady(cfg, stereo20(), mask10(), v);
        check(std::fabs(o[0] - 0.55 * 0.5) < 1e-12, "perm 1.0->2.0 L");
        check(std::fabs(o[1]) < 1e-12, "perm 1.0->2.0 R silent");
    }
    {   // 5.1 -> 5.1 discrete identity, norm 1.0
        std::vector<double> v(8, 0.0);
        v[kFL]=0.1; v[kFR]=0.2; v[kFC]=0.3; v[kLFE]=0.4; v[kSL]=0.5; v[kSR]=0.6;
        auto o = steady(cfg, disc51(), mask51(), v);
        check(std::fabs(o[0]-0.1)<1e-12 && std::fabs(o[2]-0.3)<1e-12 && std::fabs(o[3]-0.4)<1e-12,
              "perm 5.1->5.1 identity slots");
    }
    {   // 7.1 -> 7.1 discrete identity incl. BL/BR at slots 6/7 compacted order
        std::vector<double> v(8, 0.0);
        v[kFL]=.1; v[kFR]=.2; v[kFC]=.3; v[kLFE]=.4; v[kBL]=.5; v[kBR]=.6; v[kSL]=.7; v[kSR]=.8;
        auto o = steady(cfg, disc71(), mask71(), v);
        check(std::fabs(o[4]-0.5)<1e-12 && std::fabs(o[5]-0.6)<1e-12 &&
              std::fabs(o[6]-0.7)<1e-12 && std::fabs(o[7]-0.8)<1e-12,
              "perm 7.1->7.1 identity incl backs");
    }
    {   // 2.1 -> 2.2 crossover profile: sub outputs carry LFE bus (bypass:
        // crossover bypassed too, so FL low band is NOT split here; the
        // crossover path itself is covered by the real-chain test below)
        std::vector<double> v(8, 0.0); v[kFL]=0.2; v[kFR]=0.2; v[kLFE]=0.3;
        auto o = steady(cfg, stereo22xo(), mask21(), v);
        check(std::fabs(o[0] - 0.55 * 0.2) < 1e-9, "perm 2.1->2.2 L");
        check(std::fabs(o[2] - 0.55 * 0.3) < 1e-9 && std::fabs(o[3] - 0.55 * 0.3) < 1e-9,
              "perm 2.1->2.2 subs duplicate LFE");
    }
}

void test_steering_mc_logic_07() {
    // MC-LOGIC-07: stereo -> 5.1 steering expansion (Pareto-admitted).
    // Oracle: studio/mc_spatial_steering.py (must match sample-by-sample
    // in bypass mode, where channel_chain is identity).
    UniversalConfig cfg; cfg.bypass_channel_processing = true;
    cfg.limiter_enabled = false; cfg.spatial_amount = 1.0;
    const std::size_t frames = 512;
    std::vector<double> in(frames * 2, 0.0), out(frames * 6, 0.0);
    for (std::size_t f = 0; f < frames; ++f) {
        in[f * 2 + 0] = 0.5; in[f * 2 + 1] = 0.5;  // identical: side == 0
    }
    auto dsp = make(cfg, disc51());
    check(dsp->spatial_active(), "steering active on stereo->5.1");
    dsp->process_block(in.data(), frames, BlockHeader{kMask2_0, 1}, out.data());
    // Fronts anchored, centre = amount * mid, LFE silent, surrounds silent
    // (side == 0), all in steady state after the 2 ms anti-pop fade.
    const double* last = &out[(frames - 1) * 6];
    check(std::fabs(last[0] - 0.5) < 1e-12, "steer FL anchored");
    check(std::fabs(last[1] - 0.5) < 1e-12, "steer FR anchored");
    check(std::fabs(last[2] - 0.5) < 1e-12, "steer FC = amount*mid");
    check(std::fabs(last[3]) < 1e-12, "steer LFE never generated");
    check(std::fabs(last[4]) < 1e-12 && std::fabs(last[5]) < 1e-12,
          "steer surrounds silent for correlated side==0");
    // amount == 0: exact null (historic behaviour, generated slots zero).
    UniversalConfig cfg0 = cfg; cfg0.spatial_amount = 0.0;
    auto dsp0 = make(cfg0, disc51());
    check(!dsp0->spatial_active(), "amount 0 => steering inactive (null)");
    std::fill(out.begin(), out.end(), 0.0);
    dsp0->process_block(in.data(), frames, BlockHeader{kMask2_0, 1}, out.data());
    last = &out[(frames - 1) * 6];
    check(std::fabs(last[2]) < 1e-12 && std::fabs(last[4]) < 1e-12 &&
          std::fabs(last[5]) < 1e-12, "amount 0 null-test: generated slots zero");
    // Invalid amount rejected fail-closed in configure().
    UniversalConfig bad = cfg; bad.spatial_amount = 1.5;
    auto dspb = std::make_unique<UD>();
    std::string err;
    check(!dspb->configure(bad, disc51(), err), "spatial_amount >1 rejected");
    // Discrete input: steering bypassed automatically, identity routing.
    auto dspd = make(cfg, disc51());
    std::fill(out.begin(), out.end(), 0.0);
    dspd->process_block(in.data(), frames, BlockHeader{
                      mask_of(kFL)|mask_of(kFR), 1}, out.data());
    // (mask above is stereo; true discrete bypass covered by mask51 perm
    // test: with amount>0 the 5.1->5.1 identity must be unchanged.)
    std::vector<double> v(8, 0.0);
    v[kFL]=0.1; v[kFR]=0.2; v[kFC]=0.3; v[kLFE]=0.4; v[kSL]=0.5; v[kSR]=0.6;
    auto o = steady(cfg, disc51(), mask51(), v);
    check(std::fabs(o[0]-0.1)<1e-12 && std::fabs(o[2]-0.3)<1e-12 &&
          std::fabs(o[4]-0.5)<1e-12 && std::fabs(o[5]-0.6)<1e-12,
          "discrete input bypass: 5.1 identity unchanged with amount>0");
}

void test_switching_real_chain() {
    UniversalConfig cfg;  // full chain, limiter on (ceiling guaranteed)
    auto dsp = make(cfg, stereo20());
    const std::uint64_t masks[4] = {mask51(), kMask2_0, mask71(), mask31()};
    std::uint64_t gen = 1;
    for (int round = 0; round < 8; ++round) {
        const std::uint64_t m = masks[round % 4];
        std::size_t n_in = 0;
        for (int s = 0; s < 8; ++s) if (m & mask_of(s)) ++n_in;
        const std::size_t frames = 512;
        std::vector<double> in(frames * n_in, 0.0), out(frames * 2, 0.0);
        for (std::size_t f = 0; f < frames; ++f)
            for (std::size_t c = 0; c < n_in; ++c)
                in[f * n_in + c] = 0.5 * std::sin(2.0 * 3.141592653589793 * 440.0 *
                                                  static_cast<double>(f) / 48000.0);
        check(dsp->process_block(in.data(), frames, BlockHeader{m, gen++}, out.data()) == frames,
              "switch block processed");
        for (double v : out) {
            if (!std::isfinite(v)) { check(false, "switch finite"); break; }
            if (std::fabs(v) > std::pow(10.0, -0.5 / 20.0) + 1e-12) {
                check(false, "switch ceiling -0.5 dBFS"); break;
            }
            if (std::fabs(v) > 0 && std::fabs(v) < 1e-18) {
                check(false, "switch no denormals"); break;
            }
        }
    }
}

void test_underrun_failclosed() {
    UniversalConfig cfg; cfg.bypass_channel_processing = true; cfg.limiter_enabled = false;
    auto dsp = make(cfg, stereo20());
    std::vector<double> in(512 * 6, 0.3), out(512 * 2, 9.0);
    dsp->process_block(in.data(), 512, BlockHeader{mask51(), 1}, out.data());
    // Underrun: zero frames with a valid header must emit silence, not
    // stale/pre-filled samples, and must be counted.
    std::vector<double> sil(256 * 2, 9.0);
    dsp->process_block(nullptr, 0, BlockHeader{mask51(), 1}, sil.data());
    bool all_zero = true;
    for (double v : sil) if (v != 0.0) all_zero = false;
    check(all_zero, "underrun frames==0 => silence");
    check(dsp->underruns() >= 1, "underrun counted");
    // Zero mask block after a valid stream: fail-closed silence.
    std::vector<double> sil2(128 * 2, 9.0);
    dsp->process_block(in.data(), 128, BlockHeader{0, 2}, sil2.data());
    all_zero = true;
    for (double v : sil2) if (v != 0.0) all_zero = false;
    check(all_zero, "zero mask => silence (no invented geometry)");
    // Recovery: a valid block processes normally again.
    std::vector<double> out2(512 * 2, 0.0);
    dsp->process_block(in.data(), 512, BlockHeader{mask51(), 3}, out2.data());
    bool any = false;
    for (double v : out2) if (v != 0.0) any = true;
    check(any, "recovery after underrun");
}

void test_block_invariance_and_nan() {
    UniversalConfig cfg;  // real chain
    auto a = make(cfg, stereo20());
    auto b = make(cfg, stereo20());
    const std::size_t frames = 1024;
    std::vector<double> in(frames * 6, 0.0);
    for (std::size_t f = 0; f < frames; ++f)
        for (std::size_t c = 0; c < 6; ++c)
            in[f * 6 + c] = 0.3 * std::sin(0.05 * static_cast<double>(f + c));
    in[10] = std::numeric_limits<double>::quiet_NaN();
    in[20] = std::numeric_limits<double>::infinity();
    std::vector<double> whole(frames * 2, 0.0), chunked(frames * 2, 0.0);
    a->process_block(in.data(), frames, BlockHeader{mask51(), 1}, whole.data());
    for (std::size_t off = 0; off < frames; off += 64) {
        b->process_block(in.data() + off * 6, 64, BlockHeader{mask51(), 1}, chunked.data() + off * 2);
    }
    bool same = true, finite = true;
    for (std::size_t i = 0; i < whole.size(); ++i) {
        if (whole[i] != chunked[i]) same = false;
        if (!std::isfinite(whole[i])) finite = false;
    }
    check(same, "block invariance bit-exact (incl. NaN/Inf frames)");
    check(finite, "NaN/Inf sanitized to finite");
    check(a->clips() >= 2, "non-finite counted as clips");
}

void test_limiter_ceiling() {
    UniversalConfig cfg; cfg.bypass_channel_processing = true;  // limiter still on top
    auto dsp = make(cfg, stereo20());
    std::vector<double> in(2048 * 2, 1.0), out(2048 * 2, 0.0);  // DC at full scale
    dsp->process_block(in.data(), 2048, BlockHeader{kMask2_0, 1}, out.data());
    const double ceil = std::pow(10.0, -0.5 / 20.0);
    for (double v : out) if (std::fabs(v) > ceil + 1e-12) { check(false, "limiter ceiling DC"); break; }
}

void test_configure_failclosed() {
    auto dsp = std::make_unique<UD>();
    std::string err;
    OutputProfile prof = disc51(); prof.resample_ratio = 2.0;
    check(!dsp->configure(UniversalConfig{}, prof, err), "resample_ratio out of range rejected");
    prof.resample_ratio = 1.0; prof.delay_ms[0] = 75.0;
    check(!dsp->configure(UniversalConfig{}, prof, err), "delay >50ms rejected");
    prof.delay_ms[0] = 0.0; prof.trim_db[1] = 30.0;
    check(!dsp->configure(UniversalConfig{}, prof, err), "trim out of range rejected");
    prof.trim_db[1] = 0.0; prof.crossover_enabled = true; prof.crossover_hz = 1.0e9;
    check(!dsp->configure(UniversalConfig{}, prof, err), "crossover out of range rejected");
    check(!dsp->configured(), "failed configure leaves unconfigured");
    check(dsp->process_block(nullptr, 16, BlockHeader{mask51(), 1}, nullptr) == 0,
          "unconfigured process_block returns 0");
}
} // namespace

int main() {
    test_permutations_bypass();
    test_switching_real_chain();
    test_underrun_failclosed();
    test_block_invariance_and_nan();
    test_limiter_ceiling();
    test_configure_failclosed();
    test_steering_mc_logic_07();
    if (failures == 0) std::printf("test_dsp_mc_universal PASS\n");
    return failures == 0 ? 0 : 1;
}

}
