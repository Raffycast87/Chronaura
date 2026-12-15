#pragma once

// Two-channel SSE2 adaptive 1-bit modulator.
// L/R occupy independent SIMD lanes; each lane preserves its own recursive state.
// This file deliberately keeps the scalar reference implementation available
// in advanced_candidates_v1.hpp for bit-exact regression tests.

#include "advanced_candidates_v1.hpp"

#include <emmintrin.h>
#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>

namespace chronaura::advanced {

template <std::size_t N>
class IirErrorFeedbackStereoSse2 {
public:
    using Coeff = std::array<double, N + 1>;

    IirErrorFeedbackStereoSse2(const Coeff& b, const Coeff& a) noexcept {
        for (std::size_t i = 0; i <= N; ++i) p_[i] = _mm_set1_pd(b[i] - a[i]);
        for (std::size_t i = 0; i <= N; ++i) a_[i] = _mm_set1_pd(a[i]);
        reset();
    }

    __m128d output() const noexcept { return z_[0]; }

    // DSP-05 (bit-identical): the per-clock callers previously ran this
    // recurrence and then rescanned every state with finite_lanes() (N+1
    // masked compares + movemasks + branches per branch). update() now
    // folds the validation into the same loop:
    //   - each newly computed lane value is accumulated into one vector
    //     running maximum (max is exact/associative on finite values);
    //   - inactive lanes are masked to 0 exactly as before, and z_[N]=0,
    //     so only enabled lanes contribute to the trip decision;
    //   - a NaN lane propagates through _mm_max_pd and is caught by the
    //     single cmpneq self-check below (same trip condition as the old
    //     cmpord+cmple scan).
    // Returns true when the post-update state is finite and in range on
    // every lane selected by active_mask. State values are identical to
    // the previous implementation for every input.
    bool update(__m128d e, __m128d w, __m128d active_mask) noexcept {
        const __m128d bound = _mm_set1_pd(1.0e3);
        __m128d agg = _mm_setzero_pd();
        // NaN mask accumulator: _mm_max_pd drops a NaN passed as its first
        // operand, so NaN-ness is tracked by OR-ing _mm_cmpneq_pd(m,m)
        // masks (all-ones per NaN lane) -- one compare+or per stage, no
        // per-stage movemask/branch as in the former finite_lanes() scan.
        __m128d nan_mask = _mm_setzero_pd();
        for (std::size_t i = 0; i < N; ++i) {
            const __m128d next = _mm_sub_pd(
                _mm_add_pd(z_[i + 1], _mm_mul_pd(p_[i + 1], e)),
                _mm_mul_pd(a_[i + 1], w));
            const __m128d masked = _mm_and_pd(next, active_mask);
            z_[i] = masked;
            const __m128d m = abs_pd(masked);
            agg = _mm_max_pd(agg, m);
            nan_mask = _mm_or_pd(nan_mask, _mm_cmpneq_pd(m, m));
        }
        z_[N] = _mm_setzero_pd();
        return _mm_movemask_pd(_mm_cmpgt_pd(agg, bound)) == 0 &&
               _mm_movemask_pd(nan_mask) == 0;
    }

    void reset() noexcept { for (auto& v : z_) v = _mm_setzero_pd(); }

    void reset_lanes(__m128d reset_mask) noexcept {
        const __m128d keep = _mm_andnot_pd(reset_mask, _mm_castsi128_pd(_mm_set1_epi32(-1)));
        for (auto& v : z_) v = _mm_and_pd(v, keep);
    }

    // Retained for non-hot-path callers (diagnostics/offline checks).
    bool finite_lanes(__m128d lanes, double limit = 1.0e3) const noexcept {
        const __m128d bound = _mm_set1_pd(limit);
        const __m128d disabled = _mm_andnot_pd(lanes, _mm_castsi128_pd(_mm_set1_epi32(-1)));
        for (const auto& state : z_) {
            const __m128d finite = _mm_cmpord_pd(state, state);
            const __m128d in_range = _mm_cmple_pd(abs_pd(state), bound);
            const __m128d valid = _mm_or_pd(disabled, _mm_and_pd(finite, in_range));
            if (_mm_movemask_pd(valid) != 3) return false;
        }
        return true;
    }

    static __m128d abs_pd(__m128d v) noexcept {
        return _mm_and_pd(v, _mm_castsi128_pd(_mm_set_epi32(0x7fffffff, -1, 0x7fffffff, -1)));
    }

    double max_abs() const noexcept {
        alignas(16) double v[2];
        double m = 0.0;
        for (const auto& state : z_) {
            _mm_store_pd(v, state);
            m = std::max(m, std::max(std::abs(v[0]), std::abs(v[1])));
        }
        return m;
    }

private:
    static bool lane_enabled(__m128d mask, unsigned lane) noexcept {
        alignas(16) std::uint64_t m[2];
        _mm_store_si128(reinterpret_cast<__m128i*>(m), _mm_castpd_si128(mask));
        return m[lane] != 0U;
    }

    __m128d p_[N + 1]{};
    __m128d a_[N + 1]{};
    __m128d z_[N + 1]{};
};

template <std::size_t N>
class AdaptiveBlend1BitStereoSse2 {
public:
    AdaptiveBlend1BitStereoSse2(const BlendConfig& c, double fs) noexcept
        : cfg_(c),
          fast_(make_fast_b<N>(c), make_fast_a<N>(c)),
          safe_(make_safe_b<N>(c), make_safe_a<N>(c)),
          alpha_(one_minus_exp_neg_small(1.0 / (c.envelope_tau_s * fs))),
          peak_alpha_(one_minus_exp_neg_small(1.0 / (c.peak_tau_s * fs))),
          // DSP-05: the two threshold ranges are evaluated once here (the
          // scalar path recomputed high-low on every clock). The per-clock
          // normalization below still uses _mm_div_pd on these identical
          // denominators -- NOT a reciprocal multiply, which could differ
          // by 1 ulp and break the exact lambda_sum regression equality.
          env_range_(c.threshold_high - c.threshold_low),
          peak_range_(c.peak_threshold_high - c.peak_threshold_low) {
        if (!(fs > 0.0) || !(c.threshold_high > c.threshold_low) ||
            !std::isfinite(alpha_) || !std::isfinite(peak_alpha_) ||
            !std::isfinite(env_range_)) {
            stats_[0].fault = stats_[1].fault = true;
        }
    }

    bool process(double left, double right, double peak_left, double peak_right,
                 std::uint8_t& bit_left, std::uint8_t& bit_right) noexcept {
        if (stats_[0].fault || stats_[1].fault ||
            !valid_input(left, peak_left) || !valid_input(right, peak_right)) {
            return trip_both();
        }

        const __m128d x = _mm_set_pd(right, left);
        const bool safe_left = cfg_.use_lookahead_peak && peak_left >= cfg_.peak_threshold_high;
        const bool safe_right = cfg_.use_lookahead_peak && peak_right >= cfg_.peak_threshold_high;
        const __m128d active = _mm_set_pd(safe_right ? 0.0 : lambda_[1],
                                         safe_left ? 0.0 : lambda_[0]);
        const __m128d active_mask = _mm_cmpgt_pd(active, _mm_set1_pd(1.0e-6));

        const __m128d wf = fast_.output();
        const __m128d ws = safe_.output();
        const __m128d one_minus_active = _mm_sub_pd(_mm_set1_pd(1.0), active);
        const __m128d v = _mm_add_pd(
            _mm_add_pd(x, _mm_mul_pd(active, wf)),
            _mm_mul_pd(one_minus_active, ws));
        // DSP-05: vector form of the former scalar isfinite/|v|<=1e3 check
        // (identical trip condition; NaN caught by the cmpneq guard).
        const __m128d v_abs = abs_pd(v);
        if (_mm_movemask_pd(_mm_cmpgt_pd(v_abs, _mm_set1_pd(1.0e3))) != 0 ||
            _mm_movemask_pd(_mm_cmpneq_pd(v_abs, v_abs)) != 0) return trip_both();

        const __m128d pos = _mm_cmpge_pd(v, _mm_setzero_pd());
        const __m128d q = _mm_or_pd(_mm_and_pd(pos, _mm_set1_pd(1.0)),
                                    _mm_andnot_pd(pos, _mm_set1_pd(-1.0)));
        const __m128d e = _mm_sub_pd(q, v);
        // The scalar reference resets the fast branch when lambda is inactive.
        // When BOTH lanes are inactive, a state reset is exactly equivalent
        // and avoids N multiply/add stages on every DSD clock. Otherwise
        // update() validates its own post-update state (see class above).
        const int active_lanes = _mm_movemask_pd(active_mask);
        if (active_lanes == 0) {
            fast_.reset();
        } else if (!fast_.update(e, wf, active_mask)) {
            return trip_both();
        }
        if (!safe_.update(e, ws, _mm_castsi128_pd(_mm_set1_epi32(-1))))
            return trip_both();

        const int signs = _mm_movemask_pd(_mm_cmplt_pd(v, _mm_setzero_pd()));
        bit_left = (signs & 1) ? 0U : 1U;
        bit_right = (signs & 2) ? 0U : 1U;
        update_both_lanes(x, _mm_set_pd(peak_right, peak_left), v_abs, safe_left, safe_right);
        return true;
    }

    void reset() noexcept {
        fast_.reset(); safe_.reset();
        for (auto& v : env_) v = _mm_setzero_pd();
        for (auto& v : peak_) v = _mm_setzero_pd();
        lambda_ = {{0.0, 0.0}}; hold_ = {{0U, 0U}}; resets_ = {{0U, 0U}}; stats_ = {{Stats{}, Stats{}}};
    }

    const Stats& stats(unsigned channel) const noexcept { return stats_[channel & 1U]; }
    double max_abs_v() const noexcept { return std::max(stats_[0].max_abs_v, stats_[1].max_abs_v); }
    double max_abs_state() const noexcept {
        double m = std::max(fast_.max_abs(), safe_.max_abs());
        for (const auto& v : env_) m = std::max(m, max_abs_pd(v));
        for (const auto& v : peak_) m = std::max(m, max_abs_pd(v));
        m = std::max(m, std::abs(lambda_[0]));
        m = std::max(m, std::abs(lambda_[1]));
        return m;
    }
    std::uint64_t reset_events(unsigned channel) const noexcept { return resets_[channel & 1U]; }

private:
    static bool valid_input(double x, double peak) noexcept {
        return std::isfinite(x) && std::abs(x) <= 0.500001 &&
               std::isfinite(peak) && peak >= 0.0;
    }
    static __m128d abs_pd(__m128d v) noexcept {
        return _mm_and_pd(v, _mm_castsi128_pd(_mm_set_epi32(0x7fffffff, -1, 0x7fffffff, -1)));
    }
    static double max_abs_pd(__m128d v) noexcept {
        alignas(16) double t[2];
        _mm_store_pd(t, abs_pd(v));
        return std::max(t[0], t[1]);
    }
    // One envelope/peak cascade step, identical expression tree to the scalar
    // reference: s[0] += a*(in-s[0]); s[i] += a*(s[i-1]-s[i]) using the NEW
    // predecessor value (forward in-place order preserved exactly).
    static void smooth_pd(__m128d (&s)[4], __m128d in, __m128d a) noexcept {
        for (std::size_t i = 0; i < 4; ++i) {
            const __m128d pred = (i == 0) ? in : s[i - 1];
            s[i] = _mm_add_pd(s[i], _mm_mul_pd(a, _mm_sub_pd(pred, s[i])));
        }
    }
    static __m128d clamp01_pd(__m128d v) noexcept {
        return _mm_min_pd(_mm_set1_pd(1.0), _mm_max_pd(_mm_setzero_pd(), v));
    }
    static __m128d smoothstep_pd(__m128d t) noexcept {
        // t*t*(3-2t), same operation order as the scalar expression.
        return _mm_mul_pd(_mm_mul_pd(t, t), _mm_sub_pd(_mm_set1_pd(3.0), _mm_mul_pd(_mm_set1_pd(2.0), t)));
    }

    void update_lane_stats(unsigned ch, double v_abs, bool safe_fallback) noexcept {
        Stats& st = stats_[ch];
        if (safe_fallback) ++st.safe_fallback_samples;
        ++st.samples;
        st.max_abs_v = std::max(st.max_abs_v, v_abs);
        st.lambda_sum += lambda_[ch];
    }

    // DSP-05 (bit-identical): former per-channel scalar update_lane() executed
    // twice per clock. Envelope/peak cascades, threshold normalization (still
    // true division, now 3 vector divisions for both lanes), smoothstep gates
    // and lambda are computed in lane pairs with the same expression trees;
    // only the genuinely lane-local side effects (reset-lane masks, hold
    // counters, per-channel statistics) stay scalar and in the same order.
    void update_both_lanes(__m128d x, __m128d future_peak, __m128d v_abs,
                           bool safe_left, bool safe_right) noexcept {
        if (safe_left) ++stats_[0].safe_fallback_samples;
        if (safe_right) ++stats_[1].safe_fallback_samples;

        const __m128d alpha = _mm_set1_pd(alpha_);
        const __m128d peak_alpha = _mm_set1_pd(peak_alpha_);
        smooth_pd(env_, abs_pd(x), alpha);
        smooth_pd(peak_, future_peak, peak_alpha);

        const __m128d t = clamp01_pd(_mm_div_pd(
            _mm_sub_pd(env_[3], _mm_set1_pd(cfg_.threshold_low)), _mm_set1_pd(env_range_)));
        __m128d lam = smoothstep_pd(t);
        if (cfg_.use_lookahead_peak) {
            const __m128d p = clamp01_pd(_mm_div_pd(
                _mm_sub_pd(peak_[3], _mm_set1_pd(cfg_.peak_threshold_low)), _mm_set1_pd(peak_range_)));
            lam = _mm_mul_pd(lam, _mm_sub_pd(_mm_set1_pd(1.0), smoothstep_pd(p)));
            const __m128d hard = clamp01_pd(_mm_div_pd(
                _mm_sub_pd(future_peak, _mm_set1_pd(cfg_.peak_threshold_low)), _mm_set1_pd(peak_range_)));
            lam = _mm_mul_pd(lam, _mm_sub_pd(_mm_set1_pd(1.0), smoothstep_pd(hard)));
        }
        alignas(16) double lam_s[2];
        _mm_store_pd(lam_s, lam);
        lambda_[0] = lam_s[0];
        lambda_[1] = lam_s[1];

        alignas(16) double vabs_s[2];
        _mm_store_pd(vabs_s, v_abs);
        for (unsigned ch = 0; ch < 2; ++ch) {
            if (vabs_s[ch] > cfg_.reset_threshold && lambda_[ch] > 0.0 && hold_[ch] == 0U) {
                const __m128d mask = ch == 0U
                    ? _mm_castsi128_pd(_mm_set_epi32(0, 0, -1, -1))
                    : _mm_castsi128_pd(_mm_set_epi32(-1, -1, 0, 0));
                fast_.reset_lanes(mask); safe_.reset_lanes(mask);
                hold_[ch] = cfg_.hold_samples; ++resets_[ch];
            }
            if (hold_[ch] > 0U) { lambda_[ch] = 0.0; --hold_[ch]; }
        }

        update_lane_stats(0, vabs_s[0], false);
        update_lane_stats(1, vabs_s[1], false);
    }

    template<std::size_t M> static typename IirErrorFeedbackStereoSse2<M>::Coeff make_fast_b(const BlendConfig& c) noexcept {
        typename IirErrorFeedbackStereoSse2<M>::Coeff r{};
        for (std::size_t i=0;i<=M;++i) r[i]=c.b_fast[i];
        return r;
    }
    template<std::size_t M> static typename IirErrorFeedbackStereoSse2<M>::Coeff make_fast_a(const BlendConfig& c) noexcept {
        typename IirErrorFeedbackStereoSse2<M>::Coeff r{};
        for (std::size_t i=0;i<=M;++i) r[i]=c.a_fast[i];
        return r;
    }
    template<std::size_t M> static typename IirErrorFeedbackStereoSse2<M>::Coeff make_safe_b(const BlendConfig& c) noexcept {
        typename IirErrorFeedbackStereoSse2<M>::Coeff r{};
        for (std::size_t i=0;i<=M;++i) r[i]=c.b_safe[i];
        return r;
    }
    template<std::size_t M> static typename IirErrorFeedbackStereoSse2<M>::Coeff make_safe_a(const BlendConfig& c) noexcept {
        typename IirErrorFeedbackStereoSse2<M>::Coeff r{};
        for (std::size_t i=0;i<=M;++i) r[i]=c.a_safe[i];
        return r;
    }
    bool trip_both() noexcept {
        stats_[0].fault = stats_[1].fault = true;
        ++stats_[0].faults; ++stats_[1].faults;
        return false;
    }

    BlendConfig cfg_;
    IirErrorFeedbackStereoSse2<N> fast_, safe_;
    double alpha_ = 0.0, peak_alpha_ = 0.0;
    double env_range_ = 0.0, peak_range_ = 0.0;
    // Lane-pair state: lane 0 = left, lane 1 = right (matches _mm_set_pd(r,l)).
    alignas(16) __m128d env_[4]{};
    alignas(16) __m128d peak_[4]{};
    std::array<double, 2> lambda_{};
    std::array<std::uint32_t, 2> hold_{};
    std::array<std::uint64_t, 2> resets_{};
    std::array<Stats, 2> stats_{};
};

} // namespace chronaura::advanced
