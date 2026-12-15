#pragma once
#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>

namespace chronaura::advanced {

struct Stats {
    std::uint64_t samples = 0;
    std::uint64_t faults = 0;
    std::uint64_t safe_fallback_samples = 0;
    double max_abs_v = 0.0;
    double lambda_sum = 0.0;
    bool fault = false;
};

// Transposed direct-form-II realization matching the audited sdm_sim recurrence.
template <std::size_t N>
class IirErrorFeedback {
public:
    using Coeff = std::array<double, N + 1>;
    IirErrorFeedback(const Coeff& b, const Coeff& a) noexcept : a_(a) {
        for (std::size_t i = 0; i <= N; ++i) p_[i] = b[i] - a[i];
    }
    double output() const noexcept { return z_[0]; }
    const double& state_at(std::size_t i) const noexcept { return z_[i]; }
    void update(double e, double w) noexcept {
        // Safe forward in-place update: destination z_[i] only overwrites
        // an element after its old value has already served as z_[i+1]
        // in the preceding iteration. Arithmetic expression/order is kept
        // identical to the reference recurrence; no temporary array/copy.
        for (std::size_t i = 0; i < N; ++i)
            z_[i] = z_[i + 1] + p_[i + 1] * e - a_[i + 1] * w;
        z_[N] = 0.0;
    }
    void reset() noexcept { z_.fill(0.0); }
    bool finite(double limit = 1.0e3) const noexcept {
        for (double v : z_) if (!std::isfinite(v) || std::abs(v) > limit) return false;
        return true;
    }
private:
    Coeff p_{};
    Coeff a_{};
    std::array<double, N + 1> z_{};
};

// Deterministic 1-exp(-x) for the small arguments used here (x = 1/(tau*fs),
// ~1.8e-4 .. 3.0e-4 for the shipping configs): Taylor series in plain double
// arithmetic only (+,-,*,/), so the result is bit-identical on every IEEE-754
// platform. std::exp is deliberately NOT used: 1-exp(-x) suffers catastrophic
// cancellation and libm exp() differs by ~1e3 ulp across platforms (measured
// Zig/Windows vs true value), which made the adaptive profiles' bitstreams
// platform-dependent. For |x| >= 0.5 (never in production configs) falls back
// to std::exp; the series needs <= 5 terms to converge to float64 fixed point.
inline double one_minus_exp_neg_small(double x) noexcept {
    if (!(x >= 0.0) || x >= 0.5) return 1.0 - std::exp(-x);
    double s = 0.0, term = x;
    for (unsigned n = 0; n < 64; ++n) {
        const double prev = s;
        s += (n % 2U == 0U) ? term : -term;
        if (s == prev) break;
        term *= x / static_cast<double>(n + 1U);
    }
    return s;
}

struct BlendConfig {
    // Aggressive and conservative feedback filters, coefficients from versioned lab files.
    std::array<double,8> b_fast{}, a_fast{}, b_safe{}, a_safe{};
    double threshold_low = 1.0e-6;
    double threshold_high = 1.0e-4;
    double envelope_tau_s = 0.0005;
    bool use_lookahead_peak = false;
    double peak_threshold_low = 0.22;
    double peak_threshold_high = 0.30;
    double reset_threshold = 3.0;
    std::uint32_t hold_samples = 11289;
    double peak_tau_s = 0.0003;
    double max_abs_input = 0.500001;
};

inline BlendConfig dynamic_config() noexcept {
    BlendConfig c;
    c.b_fast = {{1.0,-4.99985693346704,9.9995708044108351,-9.9995708044108351,4.99985693346704,-1.0}};
    c.a_fast = {{1.0,-3.8580767492018326,5.973345706534575,-4.6946828562321334,1.9072633307855562,-0.32778950091113751}};
    c.b_safe = {{1.0,-4.9999999999999973,10.000167325613114,-10.000501976839343,5.0005019822390029,-1.0001673310127737}};
    c.a_safe = {{1.0,-3.8978792648137239,6.0251315198222555,-4.6161480464034215,1.7529558765027684,-0.26396511584272625}};
    c.use_lookahead_peak = true; c.peak_threshold_low = 0.22; c.peak_threshold_high = 0.30;
    return c;
}
inline BlendConfig temporal_config() noexcept {
    BlendConfig c;
    c.b_fast = {{1.0,-6.9996297443894528,20.998148767572857,-34.996297580769429,34.996297580769436,-20.998148767572854,6.9996297443894528,-0.99999999999999989}};
    c.a_fast = {{1.0,-5.8265523700572039,14.593096682494281,-20.387421065433966,17.181269152844891,-8.7482919863503632,2.4965523589216616,-0.30863643639375604}};
    c.b_safe = {{1.0,-4.9999999999999973,10.000167325613114,-10.000501976839343,5.0005019822390029,-1.0001673310127737,0.0,0.0}};
    c.a_safe = {{1.0,-3.8978792648137239,6.0251315198222555,-4.6161480464034215,1.7529558765027684,-0.26396511584272625,0.0,0.0}};
    c.threshold_low = 1.0e-6; c.threshold_high = 1.0e-4; c.envelope_tau_s = 0.0005;
    c.use_lookahead_peak = true; c.peak_threshold_low = 0.22; c.peak_threshold_high = 0.30;
    c.reset_threshold = 3.0; c.hold_samples = 11289; c.peak_tau_s = 0.0003;
    return c;
}

template <std::size_t N>
class AdaptiveBlend1Bit {
public:
    AdaptiveBlend1Bit(const BlendConfig& c, double fs) noexcept
        : cfg_(c), fast_(make_fast_b<N>(c), make_fast_a<N>(c)), safe_(make_safe_b<N>(c), make_safe_a<N>(c)),
          alpha_(one_minus_exp_neg_small(1.0 / (c.envelope_tau_s * fs))),
          peak_alpha_(one_minus_exp_neg_small(1.0 / (c.peak_tau_s * fs))) {
        if (!(fs > 0.0) || !(c.threshold_high > c.threshold_low) || !std::isfinite(alpha_)) stats_.fault = true;
    }
    bool process(double x, double future_peak, std::uint8_t& bit) noexcept {
        if (stats_.fault || !std::isfinite(x) || std::abs(x) > cfg_.max_abs_input ||
            !std::isfinite(future_peak) || future_peak < 0.0) return trip();
        const bool safe_fallback = cfg_.use_lookahead_peak && future_peak >= cfg_.peak_threshold_high;
        if (safe_fallback) ++stats_.safe_fallback_samples;
        const double active_lambda = safe_fallback ? 0.0 : lambda_;
        const double wf = fast_.output(), ws = safe_.output();
        const double v = x + active_lambda * wf + (1.0 - active_lambda) * ws;
        if (!std::isfinite(v) || std::abs(v) > 1.0e3) return trip();
        const double q = v >= 0.0 ? 1.0 : -1.0;
        const double e = q - v;
        if (active_lambda > 1.0e-6) fast_.update(e, wf);
        else fast_.reset();
        safe_.update(e, ws);
        if ((active_lambda > 1.0e-6 && !fast_.finite()) || !safe_.finite()) return trip();
        if (std::abs(v) > cfg_.reset_threshold && lambda_ > 0.0 && hold_ == 0) {
            fast_.reset(); safe_.reset(); hold_ = cfg_.hold_samples; ++resets_;
        }
        envelope_[0] += alpha_ * (std::abs(x) - envelope_[0]);
        for (std::size_t i = 1; i < envelope_.size(); ++i)
            envelope_[i] += alpha_ * (envelope_[i - 1] - envelope_[i]);
        peak_[0] += peak_alpha_ * (future_peak - peak_[0]);
        for (std::size_t i = 1; i < peak_.size(); ++i)
            peak_[i] += peak_alpha_ * (peak_[i - 1] - peak_[i]);
        double t = clamp01((envelope_[3] - cfg_.threshold_low) / (cfg_.threshold_high - cfg_.threshold_low));
        lambda_ = t * t * (3.0 - 2.0 * t);
        if (cfg_.use_lookahead_peak) {
            // The future-peak window is available before this sample is emitted.
            // Apply an immediate safety gate as well as the slower smoothed gate:
            // without it the aggressive NTF can diverge during its attack transient.
            double p = clamp01((peak_[3] - cfg_.peak_threshold_low) / (cfg_.peak_threshold_high - cfg_.peak_threshold_low));
            lambda_ *= 1.0 - p * p * (3.0 - 2.0 * p);
            double hard = clamp01((future_peak - cfg_.peak_threshold_low) / (cfg_.peak_threshold_high - cfg_.peak_threshold_low));
            lambda_ *= 1.0 - hard * hard * (3.0 - 2.0 * hard);
        }
        if (hold_ > 0) { lambda_ = 0.0; --hold_; }
        bit = q > 0.0 ? 1U : 0U;
        ++stats_.samples; stats_.max_abs_v = std::max(stats_.max_abs_v, std::abs(v)); stats_.lambda_sum += lambda_;
        return true;
    }
    void reset() noexcept { fast_.reset(); safe_.reset(); envelope_.fill(0.0); peak_.fill(0.0); lambda_=0.0; hold_=0; resets_=0; stats_={}; }
    const Stats& stats() const noexcept { return stats_; }
    std::uint64_t reset_events() const noexcept { return resets_; }
private:
    template<std::size_t M> static typename IirErrorFeedback<M>::Coeff make_fast_b(const BlendConfig& c) noexcept { typename IirErrorFeedback<M>::Coeff r{}; for(std::size_t i=0;i<=M;++i) r[i]=c.b_fast[i]; return r; }
    template<std::size_t M> static typename IirErrorFeedback<M>::Coeff make_fast_a(const BlendConfig& c) noexcept { typename IirErrorFeedback<M>::Coeff r{}; for(std::size_t i=0;i<=M;++i) r[i]=c.a_fast[i]; return r; }
    template<std::size_t M> static typename IirErrorFeedback<M>::Coeff make_safe_b(const BlendConfig& c) noexcept { typename IirErrorFeedback<M>::Coeff r{}; for(std::size_t i=0;i<=M;++i) r[i]=c.b_safe[i]; return r; }
    template<std::size_t M> static typename IirErrorFeedback<M>::Coeff make_safe_a(const BlendConfig& c) noexcept { typename IirErrorFeedback<M>::Coeff r{}; for(std::size_t i=0;i<=M;++i) r[i]=c.a_safe[i]; return r; }
    static double clamp01(double v) noexcept { return std::max(0.0, std::min(1.0, v)); }
    bool trip() noexcept { stats_.fault = true; ++stats_.faults; return false; }
    BlendConfig cfg_; IirErrorFeedback<N> fast_, safe_; double alpha_=0, peak_alpha_=0;
    std::array<double,4> envelope_{}, peak_{}; double lambda_=0; std::uint32_t hold_=0, resets_=0; Stats stats_{};
};

// Fixed-memory streaming look-ahead. Emits x[n-W] once x[n] arrives, with
// max(|x[n-W..n]|) as its peak estimate. No allocation occurs in push().
template <std::size_t W>
class LookaheadPeakDelay {
public:
    static constexpr std::size_t kLookahead = W;
    static constexpr double latency_seconds(double fs) noexcept { return static_cast<double>(W) / fs; }
    static_assert(W < 32768U, "compact lookahead index requires W < 2^15");
    void reset() noexcept {
        samples_.fill(0.0); indices_.fill(0); values_.fill(0.0);
        head_=tail_=count_=0; sample_pos_=head_pos_=tail_pos_=0;
    }
    bool push(double x, double& delayed_x, double& peak, bool& produced) noexcept {
        produced=false;
        if(!std::isfinite(x)) return false;
        return push_prevalidated(x, delayed_x, peak, produced);
    }
    // Fast internal entry point for callers that have already rejected NaN/Inf.
    // The 16-bit sample index wraps naturally; because W < 2^15, an unsigned
    // modular difference cleanly distinguishes expired entries across wrap.
    bool push_prevalidated(double x, double& delayed_x, double& peak, bool& produced) noexcept {
        produced=false;
        const std::uint64_t now=count_;
        samples_[sample_pos_]=x;
        sample_pos_=increment(sample_pos_);
        const double ax=std::abs(x);
        while(tail_>head_ && values_[decrement(tail_pos_)] <= ax) {
            --tail_;
            tail_pos_=decrement(tail_pos_);
        }
        indices_[tail_pos_]=static_cast<std::uint16_t>(now);
        values_[tail_pos_]=ax;
        ++tail_;
        tail_pos_=increment(tail_pos_);
        const std::uint16_t first=(now>=W)?static_cast<std::uint16_t>(now-W):0U;
        while(tail_>head_ && static_cast<std::uint16_t>(indices_[head_pos_] - first) >= 0x8000U) {
            ++head_;
            head_pos_=increment(head_pos_);
        }
        ++count_;
        if(now>=W){delayed_x=samples_[sample_pos_];peak=values_[head_pos_];produced=true;}
        return true;
    }
    std::uint64_t input_count() const noexcept { return count_; }
private:
    static constexpr std::size_t kRingSize=W+1;
    static std::size_t increment(std::size_t p) noexcept { return (++p==kRingSize)?0U:p; }
    static std::size_t decrement(std::size_t p) noexcept { return p==0U?kRingSize-1U:p-1U; }
    std::array<double,W+1> samples_{};
    std::array<std::uint16_t,W+1> indices_{};
    std::array<double,W+1> values_{};
    std::uint64_t head_=0,tail_=0,count_=0;
    std::size_t sample_pos_=0,head_pos_=0,tail_pos_=0;
};

template <class Modulator, std::size_t W=16934>
class StreamingLookaheadAdapter {
public:
    explicit StreamingLookaheadAdapter(Modulator& mod) noexcept : mod_(mod) {}
    bool push(double x,std::uint8_t& bit,bool& produced) noexcept {
        double delayed=0.0,peak=0.0;
        if(!delay_.push(x,delayed,peak,produced)) return false;
        if(!produced) return true;
        return mod_.process(delayed,peak,bit);
    }
    // Call W times after input EOS; emits the delayed tail using zero padding.
    bool drain_one(std::uint8_t& bit,bool& produced) noexcept { return push(0.0,bit,produced); }
    void reset() noexcept { delay_.reset(); mod_.reset(); }
    static constexpr double latency_ms(double fs=11289600.0) noexcept { return 1000.0*LookaheadPeakDelay<W>::latency_seconds(fs); }
private:
    Modulator& mod_;
    LookaheadPeakDelay<W> delay_{};
};

// Dedicated conservative error-feedback candidate; not the multistage reconstruction architecture.
class ErrorFeedback1Bit {
public:
    explicit ErrorFeedback1Bit(double fs = 11289600.0) noexcept : core_(b(), a()) { (void)fs; }
    bool process(double x, std::uint8_t& bit) noexcept {
        if (stats_.fault || !std::isfinite(x) || std::abs(x)>0.98) return trip();
        const double w=core_.output(), v=x+w;
        if (!std::isfinite(v) || std::abs(v)>1.0e3) return trip();
        const double q=v>=0.0?1.0:-1.0; core_.update(q-v,w);
        if (!core_.finite()) return trip();
        bit=q>0.0?1U:0U; ++stats_.samples; stats_.max_abs_v=std::max(stats_.max_abs_v,std::abs(v)); return true;
    }
    void reset() noexcept { core_.reset(); stats_={}; }
    const Stats& stats() const noexcept { return stats_; }
private:
    static IirErrorFeedback<5>::Coeff b() noexcept { return {{1.0,-4.9998597465683652,9.9995792435617084,-9.9995792435617084,4.9998597465683652,-1.0}}; }
    static IirErrorFeedback<5>::Coeff a() noexcept { return {{1.0,-4.7395446185462111,8.9738015082481013,-8.4828078447222151,4.0024169285998035,-0.75386468061206235}}; }
    bool trip() noexcept { stats_.fault=true; ++stats_.faults; return false; }
    IirErrorFeedback<5> core_; Stats stats_{};
};

} // namespace chronaura::advanced
