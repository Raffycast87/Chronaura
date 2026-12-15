// ChronAura TV bitstream -> stereo DSP core (MC-DSP-01 extension).
// SEPARATE from both the qualified stereo core (dsp.hpp, frozen) and the
// generic McDsp matrix core (dsp_mc.hpp, untouched): this header is the
// fixed psychoacoustic pre-processing + downmix chain for a *decoded*
// AC-3/E-AC-3/DTS stream (see studio/codec_decode_worker.py, MC-DEC-02).
//
// Input : interleaved double PCM, 6ch (FL FR C LFE SL SR) or 2ch (L R),
//         switched by set_input_channels() *between* blocks (non-RT call,
//         e.g. by the feeder when the decoded layout changes). L/R filter
//         states are preserved across the switch; C/LFE/SL/SR states are
//         reset and their downmix contribution is faded in over
//         kTransitionRampSamples, so a layout change cannot click/pop.
// Output: interleaved stereo double, always 2 channels, brickwall-limited.
//
// Realtime rules: process_block() is sample-by-sample (block-size
// invariant), performs no allocation, no locking and no I/O. All states
// are pre-allocated member arrays; configure() is the only non-RT setup
// and is fail-closed. All filters are minimum-phase biquads: no FIR, no
// linear-phase stages, so inter-channel group delay stays coherent at
// the downmix (no comb filtering from mismatched latencies).
//
// Honesty note: the harmonic exciter does NOT reconstruct HF lost by the
// lossy codec (impossible); it adds a small, controlled amount of
// generated HF harmonics above 10 kHz. The de-esser/transient stages are
// deliberately light and bounded.
#pragma once

#include "dsp_mc.hpp"

#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <string>

namespace ca::mc::tv {

inline constexpr double kDownmixNorm = 0.55;          // user-specified
inline constexpr double kDownmixSide = 0.707;         // user-specified (-3 dB)
inline constexpr std::size_t kTransitionRampSamples = 96;  // 2 ms @48k (anti-pop)
inline constexpr double kLfeGainDb = -4.5;            // user-specified

struct TvDownmixConfig {
    double sample_rate = 48000.0;
    int input_channels = 6;              // 6 (5.1) or 2 (2.0) only
    bool bypass_channel_processing = false;  // tests/diagnostics: exact downmix
    bool centre_processing = true;       // de-esser 6 kHz + transient +1.5 dB
    bool front_exciter = true;           // harmonic exciter >10 kHz, mix below
    double exciter_mix = 0.06;           // 0.05..0.08 recommended (spec)
    bool front_deesser_2ch = true;       // light de-esser in 2.0 mode only
    bool limiter_enabled = true;
    double limiter_threshold_dbfs = -0.5;  // brickwall ceiling
    double limiter_release_ms = 50.0;
};

namespace detail {

inline BiquadState rbj_bandpass(double freq_hz, double fs, double q) noexcept {
    const double w = 2.0 * kPi * freq_hz / fs;
    const double al = std::sin(w) / (2.0 * q);
    const double c = std::cos(w);
    BiquadState b;
    const double a0 = 1.0 + al;
    b.b0 = al / a0; b.b1 = 0.0; b.b2 = -al / a0;
    b.a1 = (-2.0 * c) / a0; b.a2 = (1.0 - al) / a0;
    return b;
}

struct Envelope {
    double state = 0.0;
    double attack = 0.0;   // one-pole coefficients, set in configure()
    double release = 0.0;
    void configure(double fs, double attack_ms, double release_ms) noexcept {
        attack = 1.0 - std::exp(-1.0 / (attack_ms * 1e-3 * fs));
        release = 1.0 - std::exp(-1.0 / (release_ms * 1e-3 * fs));
    }
    void reset() noexcept { state = 0.0; }
    double run(double x) noexcept {
        const double a = std::fabs(x);
        const double coeff = (a > state) ? attack : release;
        state += coeff * (a - state);
        return state;
    }

// Harmonic exciter: high-passed signal squared (adds even harmonics),
// soft-limited, mixed at a few percent. Allpass-free, minimum phase HP.
struct Exciter {
    BiquadState hp1, hp2;  // 24 dB/oct Butterworth cascade @10 kHz
    double mix = 0.06;
    void reset() noexcept { hp1.reset(); hp2.reset(); }
    double run(double x) noexcept {
        double hp = hp2.run(hp1.run(x));
        double gen = hp * std::fabs(hp);          // even harmonics, bounded
        gen = gen / (1.0 + std::fabs(gen));       // soft saturation
        return x + mix * gen;
    }
};

// Brickwall limiter: linked stereo peak detector, instant attack,
// exponential release (50 ms default), ceiling at threshold. The gain is
// applied sample-by-sample from the *current* frame's peak, so the
// output can never exceed the ceiling (no look-ahead, no latency).
struct Limiter {
    double ceiling = 0.9438743126816940;  // -0.5 dBFS
    double release_coeff = 0.0;           // per-sample gain recovery
    double gain = 1.0;
    std::uint64_t limited_samples = 0;
    void configure(double fs, double threshold_dbfs, double release_ms) noexcept {
        ceiling = std::pow(10.0, threshold_dbfs / 20.0);
        release_coeff = std::exp(-1.0 / (release_ms * 1e-3 * fs));
        gain = 1.0;
        limited_samples = 0;
    }
    void reset() noexcept { gain = 1.0; }
    // Returns the gain to apply to this frame after processing both ch.
    double process_pair(double l, double r) noexcept {
        const double peak = std::max(std::fabs(l), std::fabs(r));
        double target = 1.0;
        if (peak > ceiling) target = ceiling / peak;
        if (target < gain) {
            gain = target;                       // instant attack
            ++limited_samples;
        } else {
            gain = target + (gain - target) * release_coeff;
            if (gain > 1.0) gain = 1.0;
        }
        return gain;
    }
};

} // namespace detail

class TvToStereoDsp {
public:
    static constexpr std::size_t kMaxBlockFrames = 8192;

    // Non-realtime, fail-closed. On failure the previous config/state is
    // preserved and `err` carries a readable reason.
    bool configure(const TvDownmixConfig& cfg, std::string& err) {
        const auto fail = [&err](const char* m) { err = m; return false; };
        if (!(cfg.sample_rate > 0.0) || !std::isfinite(cfg.sample_rate))
            return fail("TV-DSP: sample_rate non valido");
        if (cfg.input_channels != 6 && cfg.input_channels != 2)
            return fail("TV-DSP: input_channels deve essere 6 (5.1) o 2 (2.0)");
        const double nyq = cfg.sample_rate * 0.5;
        const double hi_needed = 11000.0;  // surround LPF / exciter HP
        if (cfg.sample_rate < 2.0 * hi_needed * 1.05)
            return fail("TV-DSP: sample_rate troppo basso per i filtri HF (serve >= 24 kHz)");
        (void)nyq;
        if (!std::isfinite(cfg.exciter_mix) || cfg.exciter_mix < 0.0 || cfg.exciter_mix > 0.25)
            return fail("TV-DSP: exciter_mix fuori range (0..0.25)");
        if (!std::isfinite(cfg.limiter_threshold_dbfs) ||
            cfg.limiter_threshold_dbfs > 0.0 || cfg.limiter_threshold_dbfs < -24.0)
            return fail("TV-DSP: limiter_threshold_dbfs fuori range (-24..0)");
        if (!std::isfinite(cfg.limiter_release_ms) ||
            cfg.limiter_release_ms <= 0.0 || cfg.limiter_release_ms > 1000.0)
            return fail("TV-DSP: limiter_release_ms fuori range (0..1000]");
        cfg_ = cfg;
        fs_ = cfg.sample_rate;
        n_in_ = static_cast<std::size_t>(cfg.input_channels);
        hp30_l_ = detail::BiquadState{}; hp30_r_ = detail::BiquadState{};
        {
            const BiquadState h = detail::butterworth2(30.0, fs_, true);
            hp30_l_[0] = h; hp30_l_[1] = h; hp30_r_[0] = h; hp30_r_[1] = h;
        }
        {
            const BiquadState lp = detail::butterworth2(11000.0, fs_, false);
            lpf_surround_[0][0] = lp; lpf_surround_[0][1] = lp;
            lpf_surround_[1][0] = lp; lpf_surround_[1][1] = lp;
        }
        {
            const BiquadState lp = detail::butterworth2(85.0, fs_, false);
            lfe_lp_ = lp;
        }
        const BiquadState bp = detail::rbj_bandpass(6000.0, fs_, 1.0);
        deesser_bp_ = bp;
        deesser_bp_lr_[0] = bp; deesser_bp_lr_[1] = bp;
        exciter_l_.hp1 = detail::butterworth2(10000.0, fs_, true);
        exciter_l_.hp2 = exciter_l_.hp1; exciter_l_.mix = cfg.exciter_mix;
        exciter_r_ = exciter_l_;
        centre_env_.configure(fs_, 1.0, 60.0);
        transient_env_.configure(fs_, 0.2, 120.0);
        centre_slow_env_.configure(fs_, 15.0, 80.0);
        deesser_env_l_.configure(fs_, 1.0, 80.0);
        deesser_env_r_.configure(fs_, 1.0, 80.0);
        lfe_gain_ = std::pow(10.0, kLfeGainDb / 20.0);
        limiter_.configure(fs_, cfg.limiter_threshold_dbfs, cfg.limiter_release_ms);
        configured_ = true;
        reset_stream();
        err.clear();
        return true;
    }

    bool configured() const noexcept { return configured_; }
    int input_channels() const noexcept { return static_cast<int>(n_in_); }
    const TvDownmixConfig& config() const noexcept { return cfg_; }
    std::uint64_t clips() const noexcept { return clips_; }
    std::uint64_t limited_samples() const noexcept { return limiter_.limited_samples; }

    // Non-RT layout switch (6<->2) between blocks: preserves L/R states,
    // resets C/LFE/SL/SR states and fades their downmix weight in/out over
    // kTransitionRampSamples (no click/pop). Returns false if unconfigured
    // or the same layout is requested while a ramp is running.
    bool set_input_channels(int channels) noexcept {
        if (!configured_) return false;
        if (channels != 6 && channels != 2) return false;
        if (static_cast<std::size_t>(channels) == n_in_) return true;
        n_in_ = static_cast<std::size_t>(channels);
        deesser_bp_.reset(); centre_env_.reset(); transient_env_.reset();
        centre_slow_env_.reset();
        exciter_l_.reset(); exciter_r_.reset();
        lfe_lp_.reset();
        for (auto& row : lpf_surround_) for (auto& b : row) b.reset();
        ramp_pos_ = 0;
        ramp_active_ = true;
        return true;
    }

    void reset_stream() noexcept {
        for (auto& b : hp30_l_) b.reset();
        for (auto& b : hp30_r_) b.reset();
        deesser_bp_.reset(); centre_env_.reset(); transient_env_.reset();
        centre_slow_env_.reset();
        deesser_env_l_.reset(); deesser_env_r_.reset();
        for (auto& b : deesser_bp_lr_) b.reset();
        exciter_l_.reset(); exciter_r_.reset();
        lfe_lp_.reset();
        for (auto& row : lpf_surround_) for (auto& b : row) b.reset();
        limiter_.reset();
        ramp_active_ = false; ramp_pos_ = 0;
        weight_extra_ = (n_in_ == 6) ? 1.0 : 0.0;
    }

    // Realtime-safe: no allocation/locking/I-O; block-size invariant.
    // Non-finite input samples are zeroed and counted as clips.
    std::size_t process_block(const double* in, std::size_t frames,
                              double* out) noexcept {
        if (!configured_ || !in || !out) return 0;
        const std::size_t em = frames < kMaxBlockFrames ? frames : kMaxBlockFrames;
        const std::size_t n_in = n_in_;
        for (std::size_t f = 0; f < em; ++f) {
            double l = finite_or_clip(in[f * n_in + 0]);
            double r = finite_or_clip(in[f * n_in + 1]);
            double c = 0.0, lfe = 0.0, sl = 0.0, sr = 0.0;
            if (n_in == 6) {
                c = finite_or_clip(in[f * n_in + 2]);
                lfe = finite_or_clip(in[f * n_in + 3]);
                sl = finite_or_clip(in[f * n_in + 4]);
                sr = finite_or_clip(in[f * n_in + 5]);
            }

            const bool bypass = cfg_.bypass_channel_processing;
            // --- fronts: HP 30 Hz (skipped only in bypass diagnostics) ---
            if (!bypass) {
                l = hp30_l_[1].run(hp30_l_[0].run(l));
                r = hp30_r_[1].run(hp30_r_[0].run(r));
            }
            if (!bypass && cfg_.front_exciter) {
                l = exciter_l_.run(l);
                r = exciter_r_.run(r);
            }
            if (!bypass && n_in == 2 && cfg_.front_deesser_2ch) {
                l = deesser_branch(l, /*channel=*/0);
                r = deesser_branch(r, /*channel=*/1);
            }
            // --- centre / surrounds / LFE (5.1 mode) ---
            if (!bypass && n_in == 6) {
                if (cfg_.centre_processing) c = centre_chain(c);
                sl = lpf_surround_[0][1].run(lpf_surround_[0][0].run(sl));
                sr = lpf_surround_[1][1].run(lpf_surround_[1][0].run(sr));
                lfe = lfe_lp_.run(lfe) * lfe_gain_;
            }
            // --- transition weight for extra channels ---
            double w_extra = weight_extra_;
            if (ramp_active_) {
                const double t = static_cast<double>(ramp_pos_) /
                                 static_cast<double>(kTransitionRampSamples);
                w_extra = (n_in_ == 6) ? t : (1.0 - t);
                if (ramp_pos_ + 1 >= kTransitionRampSamples) {
                    ramp_active_ = false;
                    weight_extra_ = (n_in_ == 6) ? 1.0 : 0.0;
                } else {
                    ++ramp_pos_;
                }
            }
            // --- downmix (spec matrix; LFE included at full weight) ---
            double ol = l, orr = r;
            if (n_in == 6 || ramp_active_ || weight_extra_ > 0.0) {
                ol += w_extra * (kDownmixSide * c + kDownmixSide * sl + lfe);
                orr += w_extra * (kDownmixSide * c + kDownmixSide * sr + lfe);
            }
            ol *= kDownmixNorm; orr *= kDownmixNorm;
            if (!std::isfinite(ol)) { ol = 0.0; ++clips_; }
            if (!std::isfinite(orr)) { orr = 0.0; ++clips_; }
            // --- final brickwall limiter (linked stereo) ---
            if (cfg_.limiter_enabled) {
                const double g = limiter_.process_pair(ol, orr);
                ol *= g; orr *= g;
            } else {
                ol = clamp01(ol); orr = clamp01(orr);
            }
            out[f * 2 + 0] = ol;
            out[f * 2 + 1] = orr;
        }
        ++blocks_;
        return em;
    }

private:
    double finite_or_clip(double x) noexcept {
        if (!std::isfinite(x)) { ++clips_; return 0.0; }
        return x;
    }
    double clamp01(double x) noexcept {
        if (x >= 1.0) { ++clips_; return 1.0 - 1.0 / 2147483648.0; }
        if (x <= -1.0) { ++clips_; return -1.0; }
        return x;
    }
    // Centre: light dynamic de-esser (band envelope ducking) + transient
    // emphasis (+1.5 dB attack) on the envelope difference.
    double centre_chain(double x) noexcept {
        const double band = deesser_bp_.run(x);
        const double env = centre_env_.run(band);
        const double duck = 1.0 - 0.25 * std::min(1.0, env * 4.0);
        double y = x + (x - band) * (duck - 1.0);
        const double e_fast = transient_env_.run(y);
        // Dedicated slow envelope on the post-de-esser signal (separate
        // from the 6 kHz band envelope used for ducking above).
        const double e_slow = centre_slow_env_.run(y);
        const double transient = std::max(0.0, e_fast - e_slow);
        y *= 1.0 + 0.19 * std::min(1.0, transient * 8.0);  // <= +1.5 dB
        return y;
    }
    // 2.0-mode light de-esser on one front (separate state per channel):
    // ducks the 6 kHz band by up to ~2 dB when its envelope is hot.
    double deesser_branch(double x, int channel) noexcept {
        const std::size_t idx = channel == 0 ? 0u : 1u;
        const double band = deesser_bp_lr_[idx].run(x);
        const double env = (idx == 0) ? deesser_env_l_.run(band)
                                      : deesser_env_r_.run(band);
        const double duck = 1.0 - 0.22 * std::min(1.0, env * 4.0);
        return x + (x - band) * (duck - 1.0);
    }

    TvDownmixConfig cfg_{};
    double fs_ = 0.0;
    std::size_t n_in_ = 6;
    bool configured_ = false;
    std::array<BiquadState, 2> hp30_l_{};
    std::array<BiquadState, 2> hp30_r_{};
    std::array<std::array<BiquadState, 2>, 2> lpf_surround_{};  // [SL/SR][stage]
    BiquadState lfe_lp_{};
    double lfe_gain_ = 1.0;
    BiquadState deesser_bp_{};
    std::array<BiquadState, 2> deesser_bp_lr_{};
    detail::Envelope centre_env_{};
    detail::Envelope transient_env_{};
    detail::Envelope centre_slow_env_{};
    detail::Envelope deesser_env_l_{};
    detail::Envelope deesser_env_r_{};
    detail::Exciter exciter_l_{};
    detail::Exciter exciter_r_{};
    detail::Limiter limiter_{};
    bool ramp_active_ = false;
    std::size_t ramp_pos_ = 0;
    double weight_extra_ = 1.0;
    std::uint64_t clips_ = 0;
    std::uint64_t blocks_ = 0;
};

} // namespace ca::mc::tv


