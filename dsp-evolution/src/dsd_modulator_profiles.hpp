#pragma once

#include "advanced_candidates_v1.hpp"
#include "adaptive_stereo_sse2.hpp"
#include "profile_ids.hpp"
#include "dsd_multistage32.hpp"
#include "dsd_modulators_stereo_sse2.hpp"

#include <algorithm>
#include <array>
#include <cctype>
#include <cmath>
#include <cstdint>
#include <string>

namespace ca {

// Stereo selector for the five ChronAura DSD256 candidates. One independent
// modulator state per channel. Adaptive profiles use a fixed 16,934-clock
// look-ahead; the delay is primed with zeros so each input clock still emits
// exactly one output bit after reset. No allocation occurs in process().
class DsdCandidateStereoModulator {
public:
    static constexpr std::size_t kLookahead = 16934;
    static constexpr double kFs = 11289600.0;

    explicit DsdCandidateStereoModulator(const std::string& requested)
        : name_(normalize(requested)),
          temporal_(chronaura::advanced::temporal_config(), kFs),
          dynamic_(chronaura::advanced::dynamic_config(), kFs) {
        valid_ = name_ == "ca.temporal.07" || name_ == "ca.dynamic.05" ||
                 name_ == "ca.multistage.32" || name_ == "ca.feedback.05";
        reset();
    }

    bool valid() const noexcept { return valid_; }
    const char* name() const noexcept { return valid_ ? name_.c_str() : "invalid"; }
    unsigned order() const noexcept {
        if (name_ == "ca.temporal.07") return 7U;
        if (name_ == "ca.multistage.32") return 3U;
        return 5U;
    }

    bool process(double left, double right, std::uint8_t& bit_l,
                 std::uint8_t& bit_r, std::string& err) noexcept {
        return process_block_sequential(&left, &right, 1U, &bit_l, &bit_r, err);
    }

    // Blocco stereo: dispatch una sola volta per blocco; le ricorrenze L/R
    // restano indipendenti, ma i due stati adattivi sono accoppiati in lane SSE2.
    bool process_block_sequential(const double* left, const double* right, std::size_t n,
                                  std::uint8_t* bit_l, std::uint8_t* bit_r,
                                  std::string& err) noexcept {
        if (!valid_ || faulted_ || (!left && n) || (!right && n) || (!bit_l && n) || (!bit_r && n)) {
            err = "argomenti non validi per blocco modulatore";
            faulted_ = true;
            return false;
        }

        if (name_ == "ca.temporal.07")
            return process_adaptive_block(temporal_, temporal_delay_l_, temporal_delay_r_,
                                          left, right, n, bit_l, bit_r, err);
        if (name_ == "ca.dynamic.05")
            return process_adaptive_block(dynamic_, dynamic_delay_l_, dynamic_delay_r_,
                                          left, right, n, bit_l, bit_r, err);

        if (name_ == "ca.multistage.32") {
            // DSP-05 (equivalence-preserving): Multistage32::process already
            // validates finiteness and |x|<=1.0 per lane; a second valid_pair()
            // scan here only duplicated that check per clock.
            for (std::size_t i = 0; i < n; ++i) {
                if (!multistage_.process(left[i], right[i], bit_l[i], bit_r[i])) {
                    if (err.empty()) err = "fault interno modulatore multistadio";
                    faulted_ = true;
                    return false;
                }
            }
            return true;
        }

        for (std::size_t i = 0; i < n; ++i) {
            if (!valid_pair(left[i], right[i], err) ||
                !feedback_.process(left[i], right[i], bit_l[i], bit_r[i])) {
                if (err.empty()) err = "fault interno modulatore feedback";
                faulted_ = true;
                return false;
            }
        }
        return true;
    }

    void reset() noexcept {
        temporal_.reset(); dynamic_.reset();
        feedback_.reset();
        multistage_.reset();
        temporal_delay_l_.reset(); temporal_delay_r_.reset();
        dynamic_delay_l_.reset(); dynamic_delay_r_.reset();
        faulted_ = !valid_;
        if (!valid_) return;
        if (name_ == "ca.temporal.07") prime(temporal_delay_l_, temporal_delay_r_);
        else if (name_ == "ca.dynamic.05") prime(dynamic_delay_l_, dynamic_delay_r_);
    }

    double max_abs_state() const noexcept {
        if (name_ == "ca.temporal.07") return temporal_.max_abs_state();
        if (name_ == "ca.dynamic.05") return dynamic_.max_abs_state();
        if (name_ == "ca.feedback.05") return feedback_.max_abs_state();
        if (name_ == "ca.multistage.32") return multistage_.max_abs_state();
        return 0.0;
    }

    double max_abs_v() const noexcept {
        if (name_ == "ca.temporal.07") return temporal_.max_abs_v();
        if (name_ == "ca.dynamic.05") return dynamic_.max_abs_v();
        if (name_ == "ca.feedback.05") return feedback_.max_abs_v();
        if (name_ == "ca.multistage.32") return multistage_.max_abs_v();
        return 0.0;
    }

private:
    template <std::size_t N>
    bool process_adaptive_block(chronaura::advanced::AdaptiveBlend1BitStereoSse2<N>& mod,
                                chronaura::advanced::LookaheadPeakDelay<kLookahead>& dl,
                                chronaura::advanced::LookaheadPeakDelay<kLookahead>& dr,
                                const double* left, const double* right, std::size_t n,
                                std::uint8_t* bit_l, std::uint8_t* bit_r,
                                std::string& err) noexcept {
        for (std::size_t i = 0; i < n; ++i) {
            if (!valid_pair(left[i], right[i], err)) { faulted_ = true; return false; }
            double delayed_l = 0.0, peak_l = 0.0, delayed_r = 0.0, peak_r = 0.0;
            bool produced_l = false, produced_r = false;
            if (!dl.push_prevalidated(left[i], delayed_l, peak_l, produced_l) ||
                !dr.push_prevalidated(right[i], delayed_r, peak_r, produced_r) || produced_l != produced_r ||
                !produced_l || !mod.process(delayed_l, delayed_r, peak_l, peak_r, bit_l[i], bit_r[i])) {
                err = "errore nel percorso adattivo stereo";
                faulted_ = true;
                return false;
            }
        }
        return true;
    }

    static bool valid_pair(double left, double right, std::string& err) noexcept {
        if (!std::isfinite(left) || !std::isfinite(right) ||
            std::abs(left) > 1.000001 || std::abs(right) > 1.000001) {
            err = "ingresso non finito o oltre il limite candidato";
            return false;
        }
        return true;
    }

    static std::string normalize(std::string s) { return canonical_dsd_profile(std::move(s)); }

    static void prime(chronaura::advanced::LookaheadPeakDelay<kLookahead>& dl,
                      chronaura::advanced::LookaheadPeakDelay<kLookahead>& dr) noexcept {
        bool produced = false; double x = 0.0, p = 0.0;
        for (std::size_t i = 0; i < kLookahead; ++i) {
            (void)dl.push(0.0, x, p, produced);
            (void)dr.push(0.0, x, p, produced);
        }
    }

    std::string name_;
    bool valid_ = false, faulted_ = false;
    chronaura::advanced::AdaptiveBlend1BitStereoSse2<7> temporal_;
    chronaura::advanced::AdaptiveBlend1BitStereoSse2<5> dynamic_;
    ca::stereo_sse2::ErrorFeedback1Bit feedback_;
    ca::stereo_sse2::Multistage32 multistage_;
    chronaura::advanced::LookaheadPeakDelay<kLookahead> temporal_delay_l_, temporal_delay_r_;
    chronaura::advanced::LookaheadPeakDelay<kLookahead> dynamic_delay_l_, dynamic_delay_r_;
};

} // namespace ca
