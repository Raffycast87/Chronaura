#pragma once

#include <array>
#include <cmath>
#include <cstdint>

// ChronAura MASH 3+2 laboratory core, double-precision reference implementation.
// Output is a cancellation result (multi-level), NOT a one-bit DSD stream.
class Mash32CoreReference {
public:
    struct Diagnostics {
        std::uint64_t samples = 0;
        std::uint64_t faults = 0;
        double max_abs_vA = 0.0;
        double max_abs_vB = 0.0;
        double max_abs_eA = 0.0;
        double max_abs_eB = 0.0;
        double max_abs_hA = 0.0;
        double max_abs_hB = 0.0;
        double max_abs_cancel = 0.0;
        double max_abs_output = 0.0;
    };

    void reset() noexcept {
        eA_.fill(0.0);
        hA_.fill(0.0);
        eB_.fill(0.0);
        hB_.fill(0.0);
        qB_hist_.fill(0.0);
        z_hist_.fill(0.0);
        diag_ = Diagnostics{};
    }

    // Returns false and clears the state if the input or an internal value is non-finite.
    // The caller should treat false as a stream discontinuity/fault, not as valid audio.
    bool process(double x, double& output, double* error_b_output = nullptr) noexcept {
        if (!std::isfinite(x)) {
            ++diag_.faults;
            reset_state_only();
            output = 0.0;
            return false;
        }

        // Stage A: NTF_A(z) = (1-z^-1)^3 / D_A(z)
        // Feedback H_A(z) = 1 - NTF_A(z) = (D_A - N_A) / D_A.
        const double hA =
            BA_[1] * eA_[0] + BA_[2] * eA_[1] + BA_[3] * eA_[2]
          - DA_[1] * hA_[0] - DA_[2] * hA_[1] - DA_[3] * hA_[2];
        const double vA = x - hA;
        const double qA = (vA >= 0.0) ? 1.0 : -1.0;
        const double errA = qA - vA;

        // Stage B: NTF_B(z) = (1-z^-1)^2 / D_B(z), driven by Stage-A error.
        const double hB =
            BB_[1] * eB_[0] + BB_[2] * eB_[1]
          - DB_[1] * hB_[0] - DB_[2] * hB_[1];
        const double vB = errA - hB;
        const double qB = (vB >= 0.0) ? 1.0 : -1.0;
        const double errB = qB - vB;

        // Digital cancellation: z = NTF_A(z) * qB.
        const double cancel =
            NA_[0] * qB + NA_[1] * qB_hist_[0]
          + NA_[2] * qB_hist_[1] + NA_[3] * qB_hist_[2]
          - DA_[1] * z_hist_[0] - DA_[2] * z_hist_[1]
          - DA_[3] * z_hist_[2];
        const double y = qA - cancel;

        const bool finite_sample =
            std::isfinite(hA) && std::isfinite(vA) && std::isfinite(errA) &&
            std::isfinite(hB) && std::isfinite(vB) && std::isfinite(errB) &&
            std::isfinite(cancel) && std::isfinite(y);
        const bool state_trip =
            std::abs(hA) > kStateTripLimit || std::abs(vA) > kStateTripLimit ||
            std::abs(errA) > kStateTripLimit || std::abs(hB) > kStateTripLimit ||
            std::abs(vB) > kStateTripLimit || std::abs(errB) > kStateTripLimit ||
            std::abs(cancel) > kStateTripLimit || std::abs(y) > kStateTripLimit;
        if (!finite_sample || state_trip) {
            ++diag_.faults;
            reset_state_only();
            output = 0.0;
            if (error_b_output != nullptr) *error_b_output = 0.0;
            return false;
        }

        // Commit states only after this sample has passed all finite checks.
        shift3(eA_, errA);
        shift3(hA_, hA);
        shift2(eB_, errB);
        shift2(hB_, hB);
        shift3(qB_hist_, qB);
        shift3(z_hist_, cancel);

        output = y;
        if (error_b_output != nullptr) *error_b_output = errB;
#if defined(CHRONAURA_MASH32_ENABLE_DIAGNOSTICS)
        ++diag_.samples;
        update_max(diag_.max_abs_vA, vA);
        update_max(diag_.max_abs_vB, vB);
        update_max(diag_.max_abs_eA, errA);
        update_max(diag_.max_abs_eB, errB);
        update_max(diag_.max_abs_hA, hA);
        update_max(diag_.max_abs_hB, hB);
        update_max(diag_.max_abs_cancel, cancel);
        update_max(diag_.max_abs_output, y);
#endif
        return true;
    }

    const Diagnostics& diagnostics() const noexcept { return diag_; }

    // Public coefficient accessors are for audit/reporting and independent checks.
    static constexpr std::array<double, 4> ntfA_num() noexcept { return NA_; }
    static constexpr std::array<double, 4> ntfA_den() noexcept { return DA_; }
    static constexpr std::array<double, 4> feedbackA_num() noexcept { return BA_; }
    static constexpr std::array<double, 3> ntfB_num() noexcept { return NB_; }
    static constexpr std::array<double, 3> ntfB_den() noexcept { return DB_; }
    static constexpr std::array<double, 3> feedbackB_num() noexcept { return BB_; }

private:
    // Coefficients for roots A={0.90, 0.92, 0.96}; B={0.60, 0.60}.
    // Hexadecimal literals preserve the exact IEEE-754 coefficients used by
    // the reference simulation; tiny decimal-rounding changes can flip a 1-bit decision.
    static constexpr std::array<double, 4> NA_{{1.0, -3.0, 3.0, -1.0}};
    static constexpr std::array<double, 4> DA_{{1.0, -0x1.63d70a3d70a3ep+1, 0x1.49a027525460bp+1, -0x1.96fa82e87d2c8p-1}};
    static constexpr std::array<double, 4> BA_{{0.0, 0x1.c28f5c28f5c20p-3, -0x1.b2fec56d5cfa8p-2, 0x1.a415f45e0b4e0p-3}};
    static constexpr std::array<double, 3> NB_{{1.0, -2.0, 1.0}};
    static constexpr std::array<double, 3> DB_{{1.0, -1.2, 0.36}};
    static constexpr std::array<double, 3> BB_{{0.0, 0.8, -0.64}};
    // Protective fault trip, not a limiter: valid tested states stay below 3.11.
    static constexpr double kStateTripLimit = 8.0;

    std::array<double, 3> eA_{};
    std::array<double, 3> hA_{};
    std::array<double, 2> eB_{};
    std::array<double, 2> hB_{};
    std::array<double, 3> qB_hist_{};
    std::array<double, 3> z_hist_{};
    Diagnostics diag_{};

    static void shift3(std::array<double, 3>& a, double v) noexcept {
        a[2] = a[1]; a[1] = a[0]; a[0] = v;
    }
    static void shift2(std::array<double, 2>& a, double v) noexcept {
        a[1] = a[0]; a[0] = v;
    }
    static void update_max(double& dst, double v) noexcept {
        const double a = std::abs(v);
        if (a > dst) dst = a;
    }
    void reset_state_only() noexcept {
        eA_.fill(0.0); hA_.fill(0.0);
        eB_.fill(0.0); hB_.fill(0.0);
        qB_hist_.fill(0.0); z_hist_.fill(0.0);
    }
};
