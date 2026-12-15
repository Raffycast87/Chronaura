// ChronAura multichannel ASRC (MC-ASRC-01). Additive header-only core for
// the MC engine/feeder only; does NOT touch frozen stereo Asrc (dsp.hpp)
// nor dsp_mc_follower.hpp semantics (MC-ENG-02).
// Kernel: windowed-sinc polyphase bank, Kaiser beta=8.6, 256 phases,
// 64 taps/output frame (128-tap windowed sinc), cutoff guard 0.92.
// Phase: continuous float64 phase position; ratio advances it, never resets it.
// configure()/set_target_ratio() are non-RT; pull() is allocation-free.
#pragma once
#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
namespace ca::mc::asrc {
inline constexpr std::size_t kPhases = 256;
inline constexpr std::size_t kTaps = 64;
inline constexpr double kKaiserBeta = 8.6;
inline constexpr double kCutoffGuard = 0.92;
inline constexpr double kRatioMin = 0.9, kRatioMax = 1.1;
inline constexpr double kSlewPerFrame = 1.0e-6;
inline double i0_series(double x) noexcept {
    double s = 1.0, term = 1.0; const double y = (x * 0.5) * (x * 0.5);
    for (int k = 1; k < 32; ++k) { term *= y / (double(k) * k); s += term; }
    return s;
}
inline bool build_polyphase(double ratio, double beta,
    std::array<std::array<double,kTaps>,kPhases>& t) noexcept {
    if (!std::isfinite(ratio) || ratio <= 0.0 || !std::isfinite(beta)) return false;
    const double cut = kCutoffGuard * std::min(1.0, ratio) * 0.5;
    const double den = i0_series(beta), pi = 3.14159265358979323846;
    for (std::size_t p = 0; p < kPhases; ++p) {
        const double frac = double(p) / double(kPhases); double sum = 0.0;
        for (std::size_t j = 0; j < kTaps; ++j) {
            const double n = double(j) - double(kTaps)*0.5 + frac;
            const double u = n / (double(kTaps)*0.5);
            double w = 0.0;
            if (u > -1.0 && u < 1.0) w = i0_series(beta*std::sqrt(1.0-u*u))/den;
            double h = std::fabs(n) < 1e-12 ? 2.0*cut : std::sin(2.0*pi*cut*n)/(pi*n);
            t[p][j] = h*w; sum += t[p][j];
        }
        if (sum == 0.0 || !std::isfinite(sum)) return false;
        for (std::size_t j = 0; j < kTaps; ++j) t[p][j] /= sum; // DC unity/phase
    }
    return true;
}

// Streaming resampler. Caller contract (fail-closed):
//  - `src` is the ring peek window; the first frame is the oldest frame.
//  - phase position pos starts at kTaps/2 (window centred); pull() checks
//    avail >= end_of_last_window + 1, else emits silence and returns 0.
//  - state persists across calls: phase_pos (double, exact span) and the
//    input frames consumed; caller advances ring tail by the return value.
//  - ratio target is slew-limited inside pull (<=1 ppm/output frame).
class PolyphaseAsrc {
public:
    bool configure(std::size_t channels, double ratio) noexcept {
        if (channels == 0 || channels > 16) return false;
        if (!build_polyphase(ratio, kKaiserBeta, table_)) return false;
        channels_ = channels; ratio_ = ratio; target_ = ratio;
        pos_ = double(kTaps)*0.5; configured_ = true; return true;
    }
    std::size_t channels() const noexcept { return channels_; }
    double ratio() const noexcept { return ratio_; }
    void set_target_ratio(double r) noexcept {
        if (std::isfinite(r)) target_ = std::min(kRatioMax, std::max(kRatioMin, r));
    }
    // group delay in input frames (128-tap window -> 64 input frames)
    double group_delay_frames() const noexcept { return double(kTaps); }
    std::size_t pull_in(const float* src, std::size_t avail, float* dst,
                        std::size_t frames) noexcept {
        if (!configured_ || !src || !dst || channels_ == 0) return 0;
        // Simulate ends first (fail-closed: never emit partial audio then fail).
        double p = pos_, r = ratio_;
        for (std::size_t f = 0; f < frames; ++f) {
            double d = target_ - r;
            d = d > kSlewPerFrame ? kSlewPerFrame : (d < -kSlewPerFrame ? -kSlewPerFrame : d);
            r += d; p += r;
            const double end = p + double(kTaps)*0.5;
            if (end > double(avail)) {
                for (std::size_t i = 0; i < frames*channels_; ++i) dst[i] = 0.0f;
                return 0;
            }
        }
        for (std::size_t f = 0; f < frames; ++f) {
            double d = target_ - ratio_;
            d = d > kSlewPerFrame ? kSlewPerFrame : (d < -kSlewPerFrame ? -kSlewPerFrame : d);
            ratio_ += d; pos_ += ratio_;
            const double fl = std::floor(pos_);
            const std::size_t ph = std::size_t((pos_ - fl) * double(kPhases)) < kPhases
                ? std::size_t((pos_ - fl) * double(kPhases)) : kPhases - 1;
            const auto& taps = table_[ph];
            const long start = long(fl) - long(kTaps/2);
            for (std::size_t c = 0; c < channels_; ++c) {
                double acc = 0.0;
                for (std::size_t t = 0; t < kTaps; ++t) {
                    const long idx = start + long(t);
                    const float x = idx < 0 ? 0.0f : src[std::size_t(idx)*channels_ + c];
                    acc += taps[t] * double(x);
                }
                dst[f*channels_ + c] = float(std::isfinite(acc) ? acc : 0.0);
            }
        }
        // Safe discard: keep the look-behind half-window for the next pull.
        // After rebase pos_ lies in [kTaps/2-1, kTaps/2): the next window
        // still starts at src index >= 0. Caller drops exactly this count.
        const long discard_l = long(std::floor(pos_)) - long(kTaps/2) + 1;
        const std::size_t discard = discard_l > 0 ? std::size_t(discard_l) : 0;
        pos_ -= double(discard);
        return discard;
    }
private:
    std::array<std::array<double,kTaps>,kPhases> table_{};
    std::size_t channels_ = 0; bool configured_ = false;
    double ratio_ = 1.0, target_ = 1.0, pos_ = 0.0;
};

// Least-squares clock-drift estimator over (t_mono, cumulative frames).
// valid only with >=2 s span, residual_rms < 5 ms and |ppm| < 5000;
// otherwise the caller must keep ratio = 1.0 (fail-closed).
struct DriftEstimate { bool valid=false; double ppm=0.0, residual_rms_s=0.0, span_s=0.0; std::size_t samples=0; };
class DriftEstimator {
public:
    bool add(double t, double frames, double nominal) noexcept {
        if (n_ >= kMax || !std::isfinite(t) || !std::isfinite(frames) || !(nominal>0)) return false;
        if (n_ && (t <= ts_[n_-1] || frames <= fr_[n_-1])) return false;
        ts_[n_]=t; fr_[n_]=frames; nom_=nominal; ++n_; return true;
    }
    void reset() noexcept { n_=0; }
    DriftEstimate estimate() const noexcept {
        DriftEstimate e; e.samples=n_; if (n_<2) return e;
        e.span_s = ts_[n_-1]-ts_[0]; if (e.span_s < 2.0) return e;
        double mt=0,mf=0; for (std::size_t i=0;i<n_;++i){mt+=ts_[i];mf+=fr_[i];}
        mt/=double(n_); mf/=double(n_); double stt=0,stf=0;
        for (std::size_t i=0;i<n_;++i){stt+=(ts_[i]-mt)*(ts_[i]-mt); stf+=(ts_[i]-mt)*(fr_[i]-mf);}
        if (stt<=0) return e; const double slope=stf/stt; double rss=0;
        for (std::size_t i=0;i<n_;++i){const double r=fr_[i]-(mf+slope*(ts_[i]-mt)); rss+=r*r;}
        e.residual_rms_s = std::sqrt(rss/double(n_))/nom_;
        e.ppm = (slope-nom_)/nom_*1e6;
        e.valid = e.residual_rms_s<0.005 && std::isfinite(e.ppm) && std::fabs(e.ppm)<5000.0;
        return e;
    }
private:
    static constexpr std::size_t kMax = 4096;
    std::array<double,kMax> ts_{}, fr_{}; std::size_t n_=0; double nom_=48000.0;
};
// PI on ring fill with conditional-integration anti-windup (mirror of
// studio/mc_feeder.AsrcPiController gains). Control rate only.
class AsrcPi {
public:
    double update(double fill) noexcept {
        const double f = std::min(1.0, std::max(0.0, fill));
        const double err = f - kTarget;
        double des = 1.0 + kKp*err + integ_;
        const bool push_hi = des > kRatioMax && err > 0.0;
        const bool push_lo = des < kRatioMin && err < 0.0;
        if (!push_hi && !push_lo) integ_ += kKi*err;
        des = std::min(kRatioMax, std::max(kRatioMin, 1.0 + kKp*err + integ_));
        double step = des - ratio_;
        step = step > kSlew ? kSlew : (step < -kSlew ? -kSlew : step);
        ratio_ += step; return ratio_;
    }
    void reset() noexcept { integ_=0.0; ratio_=1.0; }
    double ratio() const noexcept { return ratio_; }
private:
    static constexpr double kKp=0.02, kKi=0.0005, kTarget=0.5, kSlew=0.001;
    double integ_=0.0, ratio_=1.0;
};
} // namespace ca::mc::asrc

