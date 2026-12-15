#pragma once

#include "adaptive_stereo_sse2.hpp"
#include "dsd_multistage32.hpp"
#include <emmintrin.h>
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>

namespace ca::stereo_sse2 {

// Two-channel SSE2 realization of the simple order-5 error-feedback candidate.
// Arithmetic order mirrors ErrorFeedback1Bit/IirErrorFeedback exactly.
class ErrorFeedback1Bit {
public:
    ErrorFeedback1Bit() noexcept
        : core_(make_b(), make_a()) {}

    bool process(double left, double right, std::uint8_t& bit_l, std::uint8_t& bit_r) noexcept {
        if (stats_[0].fault || stats_[1].fault || !std::isfinite(left) || !std::isfinite(right) ||
            std::abs(left) > 0.98 || std::abs(right) > 0.98) return trip();
        const __m128d x = _mm_set_pd(right, left);
        const __m128d w = core_.output();
        const __m128d v = _mm_add_pd(x, w);
        const __m128d abs_mask = _mm_castsi128_pd(_mm_set_epi32(0x7fffffff, -1, 0x7fffffff, -1));
        if (_mm_movemask_pd(_mm_cmple_pd(_mm_and_pd(v, abs_mask), _mm_set1_pd(1.0e3))) != 3) return trip();
        const __m128d pos = _mm_cmpge_pd(v, _mm_setzero_pd());
        const __m128d q = _mm_or_pd(_mm_and_pd(pos, _mm_set1_pd(1.0)),
                                    _mm_andnot_pd(pos, _mm_set1_pd(-1.0)));
        const __m128d e = _mm_sub_pd(q, v);
        // DSP-05: update() validates its own post-update state (same trip
        // condition as the former separate finite_lanes() scan).
        if (!core_.update(e, w, _mm_castsi128_pd(_mm_set1_epi32(-1)))) return trip();
        const int negative = _mm_movemask_pd(_mm_cmplt_pd(v, _mm_setzero_pd()));
        bit_l = (negative & 1) ? 0U : 1U;
        bit_r = (negative & 2) ? 0U : 1U;
        alignas(16) double vv[2]; _mm_store_pd(vv, _mm_and_pd(v, abs_mask));
        for (unsigned ch=0; ch<2; ++ch) {
            ++stats_[ch].samples;
            stats_[ch].max_abs_v = std::max(stats_[ch].max_abs_v, vv[ch]);
        }
        return true;
    }

    void reset() noexcept { core_.reset(); stats_ = {{chronaura::advanced::Stats{}, chronaura::advanced::Stats{}}}; }
    double max_abs_v() const noexcept { return std::max(stats_[0].max_abs_v, stats_[1].max_abs_v); }
    double max_abs_state() const noexcept { return core_.max_abs(); }
    const chronaura::advanced::Stats& stats(unsigned channel) const noexcept { return stats_[channel & 1U]; }

private:
    using Core = chronaura::advanced::IirErrorFeedbackStereoSse2<5>;
    static Core::Coeff make_b() noexcept { return {{1.0,-4.9998597465683652,9.9995792435617084,-9.9995792435617084,4.9998597465683652,-1.0}}; }
    static Core::Coeff make_a() noexcept { return {{1.0,-4.7395446185462111,8.9738015082481013,-8.4828078447222151,4.0024169285998035,-0.75386468061206235}}; }
    bool trip() noexcept { stats_[0].fault = stats_[1].fault = true; ++stats_[0].faults; ++stats_[1].faults; return false; }
    Core core_;
    std::array<chronaura::advanced::Stats,2> stats_{};
};

// Stereo SSE2 version of the MASH 3+2 cascade plus the reconstruction and
// sixth-order one-bit error-feedback stage. Each SIMD lane is an independent
// mono reference instance; all recurrent time dependencies stay within lanes.
class Multistage32 {
public:
    struct Diagnostics {
        double max_abs_final_v = 0.0;
        double max_abs_final_h = 0.0;
        double max_abs_final_error = 0.0;
        std::uint64_t samples = 0;
        std::uint64_t faults = 0;
    };

    Multistage32() noexcept { reset(); }

    bool process(double left, double right, std::uint8_t& bit_l, std::uint8_t& bit_r) noexcept {
        if (faulted_ || !std::isfinite(left) || !std::isfinite(right) || std::abs(left)>1.0 || std::abs(right)>1.0)
            return fault(bit_l, bit_r);
        const __m128d input = _mm_set_pd(right, left);
        const __m128d x = _mm_mul_pd(input, _mm_set1_pd(kInputGain));

        // MASH stage A, explicit left-to-right operation order.
        __m128d hA = _mm_mul_pd(_mm_set1_pd(BA[1]), eA_[0]);
        hA = _mm_add_pd(hA, _mm_mul_pd(_mm_set1_pd(BA[2]), eA_[1]));
        hA = _mm_add_pd(hA, _mm_mul_pd(_mm_set1_pd(BA[3]), eA_[2]));
        hA = _mm_sub_pd(hA, _mm_mul_pd(_mm_set1_pd(DA[1]), hA_[0]));
        hA = _mm_sub_pd(hA, _mm_mul_pd(_mm_set1_pd(DA[2]), hA_[1]));
        hA = _mm_sub_pd(hA, _mm_mul_pd(_mm_set1_pd(DA[3]), hA_[2]));
        const __m128d vA = _mm_sub_pd(x, hA);
        const __m128d qA = quantizer(vA);
        const __m128d errA = _mm_sub_pd(qA, vA);

        // MASH stage B.
        __m128d hB = _mm_mul_pd(_mm_set1_pd(BB[1]), eB_[0]);
        hB = _mm_add_pd(hB, _mm_mul_pd(_mm_set1_pd(BB[2]), eB_[1]));
        hB = _mm_sub_pd(hB, _mm_mul_pd(_mm_set1_pd(DB[1]), hB_[0]));
        hB = _mm_sub_pd(hB, _mm_mul_pd(_mm_set1_pd(DB[2]), hB_[1]));
        const __m128d vB = _mm_sub_pd(errA, hB);
        const __m128d qB = quantizer(vB);
        const __m128d errB = _mm_sub_pd(qB, vB);

        // Digital cancellation z = NTF_A * qB.
        __m128d cancel = qB;
        cancel = _mm_add_pd(cancel, _mm_mul_pd(_mm_set1_pd(NA[1]), qB_hist_[0]));
        cancel = _mm_add_pd(cancel, _mm_mul_pd(_mm_set1_pd(NA[2]), qB_hist_[1]));
        cancel = _mm_add_pd(cancel, _mm_mul_pd(_mm_set1_pd(NA[3]), qB_hist_[2]));
        cancel = _mm_sub_pd(cancel, _mm_mul_pd(_mm_set1_pd(DA[1]), z_hist_[0]));
        cancel = _mm_sub_pd(cancel, _mm_mul_pd(_mm_set1_pd(DA[2]), z_hist_[1]));
        cancel = _mm_sub_pd(cancel, _mm_mul_pd(_mm_set1_pd(DA[3]), z_hist_[2]));
        const __m128d mash_out = _mm_sub_pd(qA, cancel);

        // Three-section sixth-order reconstruction filter.
        __m128d reconstructed = mash_out;
        for (unsigned i=0; i<3; ++i) {
            const __m128d y = _mm_add_pd(_mm_mul_pd(_mm_set1_pd(BQ[i].b0), reconstructed), bq_z1_[i]);
            const __m128d z1 = _mm_add_pd(
                _mm_sub_pd(_mm_mul_pd(_mm_set1_pd(BQ[i].b1), reconstructed), _mm_mul_pd(_mm_set1_pd(BQ[i].a1), y)), bq_z2_[i]);
            const __m128d z2 = _mm_sub_pd(_mm_mul_pd(_mm_set1_pd(BQ[i].b2), reconstructed), _mm_mul_pd(_mm_set1_pd(BQ[i].a2), y));
            bq_z1_[i] = z1; bq_z2_[i] = z2; reconstructed = y;
        }

        // Final six-section one-bit error-feedback quantizer.
        __m128d m[6];
        for (unsigned i=0; i<6; ++i)
            m[i] = _mm_add_pd(_mm_sub_pd(_mm_setzero_pd(), final_x_[i]), _mm_mul_pd(_mm_set1_pd(kFinalPole), final_y_[i]));
        __m128d feedback = _mm_add_pd(m[0], m[1]);
        feedback = _mm_add_pd(feedback, m[2]);
        feedback = _mm_add_pd(feedback, m[3]);
        feedback = _mm_add_pd(feedback, m[4]);
        feedback = _mm_add_pd(feedback, m[5]);
        const __m128d h = _mm_sub_pd(_mm_setzero_pd(), feedback);
        const __m128d v = _mm_add_pd(reconstructed, feedback);
        const __m128d q = quantizer(v);
        const __m128d error = _mm_sub_pd(q, v);

        __m128d stage = error;
        for (unsigned i=0; i<6; ++i) {
            const __m128d out = _mm_add_pd(stage, m[i]);
            final_x_[i] = stage; final_y_[i] = out; stage = out;
        }

        // DSP-05 (equivalence-preserving): one vector reduction over every
        // intermediate and state replaces 25 separate bounded() checks (each a
        // mask-AND + compare + movemask + branch). Fault condition is unchanged:
        // any NaN lane or |value| > kStateTripLimit trips; _mm_max_pd propagates
        // the NaN lane into the aggregate, so a single compare covers both.
        {
            // Tree reduction (max is exact and associative on finite values;
            // NaN is unreachable here: inputs are finite-checked above and the
            // state was trip-checked last clock, and the cmpneq guard below
            // still catches a propagated NaN). Depth 5 instead of a 25-long
            // dependent chain keeps the same aggregate value bit-identically.
            const __m128d t0 = _mm_max_pd(abs_pd(x), abs_pd(hA));
            const __m128d t1 = _mm_max_pd(abs_pd(vA), abs_pd(errA));
            const __m128d t2 = _mm_max_pd(abs_pd(hB), abs_pd(vB));
            const __m128d t3 = _mm_max_pd(abs_pd(errB), abs_pd(cancel));
            const __m128d t4 = _mm_max_pd(abs_pd(mash_out), abs_pd(reconstructed));
            const __m128d t5 = _mm_max_pd(abs_pd(h), abs_pd(v));
            const __m128d t6 = _mm_max_pd(abs_pd(error), abs_pd(final_x_[0]));
            const __m128d t7 = _mm_max_pd(abs_pd(final_y_[0]), abs_pd(final_x_[1]));
            const __m128d t8 = _mm_max_pd(abs_pd(final_y_[1]), abs_pd(final_x_[2]));
            const __m128d t9 = _mm_max_pd(abs_pd(final_y_[2]), abs_pd(final_x_[3]));
            const __m128d t10 = _mm_max_pd(abs_pd(final_y_[3]), abs_pd(final_x_[4]));
            const __m128d t11 = _mm_max_pd(abs_pd(final_y_[4]), abs_pd(final_x_[5]));
            const __m128d t12 = _mm_max_pd(abs_pd(final_y_[5]), abs_pd(final_x_[0]));
            const __m128d u0 = _mm_max_pd(t0, t1);
            const __m128d u1 = _mm_max_pd(t2, t3);
            const __m128d u2 = _mm_max_pd(t4, t5);
            const __m128d u3 = _mm_max_pd(t6, t7);
            const __m128d u4 = _mm_max_pd(t8, t9);
            const __m128d u5 = _mm_max_pd(t10, t11);
            const __m128d agg = _mm_max_pd(_mm_max_pd(_mm_max_pd(u0, u1), _mm_max_pd(u2, u3)),
                                           _mm_max_pd(_mm_max_pd(u4, u5), t12));
            if (_mm_movemask_pd(_mm_cmpgt_pd(agg, _mm_set1_pd(kStateTripLimit))) != 0
                || _mm_movemask_pd(_mm_cmpneq_pd(agg, agg)) != 0) return fault(bit_l,bit_r);
            diag_v_ = _mm_max_pd(diag_v_, abs_pd(v));
        }

        const int signs = _mm_movemask_pd(v);
        bit_l = (signs & 1) ? 0U : 1U; bit_r = (signs & 2) ? 0U : 1U;
        // Commit MASH histories only after every sample has passed checks.
        shift3(eA_,errA); shift3(hA_,hA); shift2(eB_,errB); shift2(hB_,hB); shift3(qB_hist_,qB); shift3(z_hist_,cancel);
        // The public safety metric is always maintained as the SSE2 running
        // maximum updated above; the scalar field is written only on read
        // (max_abs_v()/diagnostics()), keeping the hot path store-free.
#if defined(CHRONAURA_MASH32_ENABLE_DIAGNOSTICS)
        ++diag_.samples;
        diag_.max_abs_final_h = std::max(diag_.max_abs_final_h, max_abs(h));
        diag_.max_abs_final_error = std::max(diag_.max_abs_final_error, max_abs(error));
#endif
        return true;
    }

    void reset() noexcept {
        diag_v_=_mm_setzero_pd();
        for (auto& v:eA_) v=_mm_setzero_pd();
        for (auto& v:hA_) v=_mm_setzero_pd();
        for (auto& v:eB_) v=_mm_setzero_pd();
        for (auto& v:hB_) v=_mm_setzero_pd();
        for (auto& v:qB_hist_) v=_mm_setzero_pd();
        for (auto& v:z_hist_) v=_mm_setzero_pd();
        for (auto& v:bq_z1_) v=_mm_setzero_pd();
        for (auto& v:bq_z2_) v=_mm_setzero_pd();
        for (auto& v:final_x_) v=_mm_setzero_pd();
        for (auto& v:final_y_) v=_mm_setzero_pd();
        diag_={}; faulted_=false;
    }
    double max_abs_v() const noexcept { return max_abs(diag_v_); }
    double max_abs_state() const noexcept {
        double m = 0.0;
        for (const auto& v : eA_) m = std::max(m, max_abs(v));
        for (const auto& v : hA_) m = std::max(m, max_abs(v));
        for (const auto& v : eB_) m = std::max(m, max_abs(v));
        for (const auto& v : hB_) m = std::max(m, max_abs(v));
        for (const auto& v : qB_hist_) m = std::max(m, max_abs(v));
        for (const auto& v : z_hist_) m = std::max(m, max_abs(v));
        for (const auto& v : bq_z1_) m = std::max(m, max_abs(v));
        for (const auto& v : bq_z2_) m = std::max(m, max_abs(v));
        for (const auto& v : final_x_) m = std::max(m, max_abs(v));
        for (const auto& v : final_y_) m = std::max(m, max_abs(v));
        return m;
    }
    const Diagnostics& diagnostics() const noexcept { diag_.max_abs_final_v = max_abs(diag_v_); return diag_; }

private:
    static constexpr double kInputGain = 0x1.a02b52483b30bp-1;
    static constexpr double kFinalPole = 0.92;
    static constexpr double kStateTripLimit = 8.0;
    static constexpr double NA[4]={1.0,-3.0,3.0,-1.0};
    static constexpr double DA[4]={1.0,-0x1.63d70a3d70a3ep+1,0x1.49a027525460bp+1,-0x1.96fa82e87d2c8p-1};
    static constexpr double BA[4]={0.0,0x1.c28f5c28f5c20p-3,-0x1.b2fec56d5cfa8p-2,0x1.a415f45e0b4e0p-3};
    static constexpr double DB[3]={1.0,-1.2,0.36};
    static constexpr double BB[3]={0.0,0.8,-0.64};
    struct Biquad { double b0,b1,b2,a1,a2; };
    static constexpr Biquad BQ[3]={
        {0x1.cb326b3a0fa78p-32,0x1.cb326b3a0fa78p-31,0x1.cb326b3a0fa78p-32,-0x1.e523f2d035171p+0,0x1.cbc91555be70ap-1},
        {1.0,2.0,1.0,-0x1.ebdc559249590p+0,0x1.d93f30c8a7cf9p-1},
        {1.0,2.0,1.0,-0x1.f7f3ac0989780p+0,0x1.f17777512b068p-1}
    };
    static __m128d quantizer(__m128d v) noexcept {
        const __m128d pos=_mm_cmpge_pd(v,_mm_setzero_pd());
        return _mm_or_pd(_mm_and_pd(pos,_mm_set1_pd(1.0)),_mm_andnot_pd(pos,_mm_set1_pd(-1.0)));
    }
    static __m128d abs_pd(__m128d v) noexcept {
        return _mm_and_pd(v, _mm_castsi128_pd(_mm_set_epi32(0x7fffffff, -1, 0x7fffffff, -1)));
    }
    static double max_abs(__m128d v) noexcept { alignas(16) double x[2];_mm_store_pd(x,_mm_and_pd(v,_mm_castsi128_pd(_mm_set_epi32(0x7fffffff,-1,0x7fffffff,-1))));return std::max(x[0],x[1]); }
    static void shift3(__m128d (&a)[3],__m128d v) noexcept {a[2]=a[1];a[1]=a[0];a[0]=v;}
    static void shift2(__m128d (&a)[2],__m128d v) noexcept {a[1]=a[0];a[0]=v;}
    bool fault(std::uint8_t& l,std::uint8_t& r) noexcept {++diag_.faults;reset_state_only();faulted_=true;l=0;r=0;return false;}
    void reset_state_only() noexcept {
        for(auto& v:eA_)v=_mm_setzero_pd();
        for(auto& v:hA_)v=_mm_setzero_pd();
        for(auto& v:eB_)v=_mm_setzero_pd();
        for(auto& v:hB_)v=_mm_setzero_pd();
        for(auto& v:qB_hist_)v=_mm_setzero_pd();
        for(auto& v:z_hist_)v=_mm_setzero_pd();
        for(auto& v:bq_z1_)v=_mm_setzero_pd();
        for(auto& v:bq_z2_)v=_mm_setzero_pd();
        for(auto& v:final_x_)v=_mm_setzero_pd();
        for(auto& v:final_y_)v=_mm_setzero_pd();
    }
    __m128d eA_[3]{},hA_[3]{};
    __m128d eB_[2]{},hB_[2]{};
    __m128d qB_hist_[3]{},z_hist_[3]{};
    __m128d bq_z1_[3]{},bq_z2_[3]{};
    __m128d final_x_[6]{},final_y_[6]{};
    mutable Diagnostics diag_{}; bool faulted_=false;
    mutable __m128d diag_v_ = _mm_setzero_pd();
};

} // namespace ca::stereo_sse2
