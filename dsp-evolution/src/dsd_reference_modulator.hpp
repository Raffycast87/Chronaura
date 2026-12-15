// ChronAura reference modulator: coefficient data adapted from an LGPL component.
//
// Derivative implementation and coefficient data adapted from:
//   Mans Rullgard, SoX src/sdm.c (2015), LGPL-2.1-or-later.
//   https://github.com/mansr/sox/blob/master/src/sdm.c
// The implementation below contains the causal (non-trellis) state update only.
// It is a research candidate, not yet a ChronAura production-certified encoder.
#pragma once

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <string>
#include <vector>
#include "profile_ids.hpp"

namespace ca {

struct DsdReferenceCoefficients {
    const char* name;
    unsigned order;
    std::array<double, 8> a;
    std::array<double, 8> g;
};

// DSD256 (11,289,600 bit/s) coefficient rows from SoX sdm.c.
// The retained order-5 row is the stable historical reference candidate.
inline const DsdReferenceCoefficients* reference_coefficients(const std::string& requested) {
    const std::string name = canonical_dsd_profile(requested);
    static const DsdReferenceCoefficients filters[] = {
        {"ca.ref.05", 5,
            {{1.10212073518628, 4.33447134954244e-01, 7.17865111532609e-02, 0.00448367825425951, 8.60861641068938e-05, 0, 0, 0}},
            {{0, 4.36651951230006e-05, 0, 1.23660417994961e-04, 0, 0, 0, 0}}},
    };
    for (const auto& f : filters) if (name == f.name) return &f;
    return nullptr;
}

class DsdReferenceModulator {
public:
    explicit DsdReferenceModulator(const std::string& filter = "ca.ref.05")
        : coeff_(reference_coefficients(filter)) {}

    bool valid() const noexcept { return coeff_ != nullptr; }
    unsigned order() const noexcept { return coeff_ ? coeff_->order : 0U; }
    const char* name() const noexcept { return coeff_ ? coeff_->name : "invalid"; }

    // Il modello SoX normalizza il PCM full-scale nell'intervallo +/-0.5.
    // Input deve quindi essere gia' attenuato/normalizzato in quel range.
    bool process_sample(double x, uint8_t& bit, std::string& err) noexcept {
        if (!coeff_) { err = "profilo di riferimento DSD256 non valido"; return false; }
        if (!std::isfinite(x) || std::fabs(x) > 0.500001) {
            err = "ingresso reference oltre +/-0.5 FS (headroom richiesto dal filtro)";
            return false;
        }
        const unsigned n = coeff_->order;
        double* next = state_next_.data();
        const double* cur = state_cur_.data();

        next[0] = cur[0] - coeff_->g[0] * cur[1] + x - prev_y_;
        double v = x + coeff_->a[0] * next[0];
        unsigned i = 1;
        for (; i < n - 1; ++i) {
            next[i] = cur[i] + cur[i - 1] - coeff_->g[i] * cur[i + 1];
            v += coeff_->a[i] * next[i];
        }
        next[i] = cur[i] + cur[i - 1];
        v += coeff_->a[i] * next[i];

        if (!std::isfinite(v) || std::fabs(v) > 1.0e4) {
            err = "stato interno reference non finito o oltre 1e4";
            return false;
        }
        const double y = std::signbit(v) ? -1.0 : 1.0;
        prev_y_ = y;
        state_cur_.swap(state_next_);
        bit = y > 0.0 ? 1U : 0U;
        max_abs_v_ = std::max(max_abs_v_, std::fabs(v));
        for (unsigned k = 0; k < n; ++k)
            max_abs_state_ = std::max(max_abs_state_, std::fabs(state_cur_[k]));
        return true;
    }

    bool process(const double* input, size_t count, std::vector<uint8_t>& bits,
                 std::string& err) {
        if (!input && count) { err = "input reference nullo"; return false; }
        bits.resize(count);
        for (size_t i = 0; i < count; ++i) {
            if (!process_sample(input[i], bits[i], err)) {
                bits.resize(i);
                return false;
            }
        }
        return true;
    }

    void reset() noexcept {
        state_cur_.fill(0.0);
        state_next_.fill(0.0);
        prev_y_ = 0.0;
        max_abs_v_ = max_abs_state_ = 0.0;
    }
    double max_abs_v() const noexcept { return max_abs_v_; }
    double max_abs_state() const noexcept { return max_abs_state_; }
    double previous_output() const noexcept { return prev_y_; }

private:
    const DsdReferenceCoefficients* coeff_ = nullptr;
    std::array<double, 8> state_cur_{};
    std::array<double, 8> state_next_{};
    double prev_y_ = 0.0;
    double max_abs_v_ = 0.0;
    double max_abs_state_ = 0.0;
};

} // namespace ca
