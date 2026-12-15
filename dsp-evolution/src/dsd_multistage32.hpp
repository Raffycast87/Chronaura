#pragma once

#include "mash32_core_reference.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>

// ChronAura MASH 3+2, integrated one-bit DSD256 laboratory candidate (R2).
// Input contract: one normalized PCM sample per 11.2896 MHz modulator clock.
// The upstream PCM interpolator must therefore already provide this rate.
// Output contract: one DSD bit per call; bit 1 represents +1, bit 0 represents -1.
// One instance is required per audio channel. Not yet production-certified.
class ChronAuraMASH32DSD256R2 {
public:
    static constexpr std::uint64_t kSampleRate = 11289600ULL;
    static constexpr double kInputGain = 0x1.a02b52483b30bp-1; // -1.8 dB
    static constexpr int kFinalQuantizerOrder = 6;

    struct Trace {
        double scaled_input = 0.0;
        double mash_multilevel = 0.0;
        double reconstructed = 0.0;
        double mash_error_b = 0.0;
        double final_error = 0.0;
        double final_quantizer_input = 0.0;
    };

    struct Diagnostics {
        std::uint64_t samples = 0;
        std::uint64_t faults = 0;
        double max_abs_scaled_input = 0.0;
        double max_abs_mash = 0.0;
        double max_abs_reconstructed = 0.0;
        double max_abs_final_v = 0.0;
        double max_abs_final_h = 0.0;
        double max_abs_final_error = 0.0;
    };

    void reset() noexcept {
        mash_.reset();
        for (auto& section : reconstruction_) section.reset();
        final_x_.fill(0.0);
        final_y_.fill(0.0);
        diag_ = Diagnostics{};
    }

    // Returns false on invalid input or any internal fault. No clipping or
    // sample limiting is performed. The caller must stop/recover the stream.
    bool process(double pcm_at_modulator_rate,
                 std::uint8_t& dsd_bit,
                 Trace* trace = nullptr) noexcept {
        if (!std::isfinite(pcm_at_modulator_rate) || std::abs(pcm_at_modulator_rate) > 1.0) return fault(dsd_bit, trace);

        const double x = pcm_at_modulator_rate * kInputGain;
        double mash_out = 0.0;
        double error_b = 0.0;
        if (!mash_.process(x, mash_out, &error_b)) return fault(dsd_bit, trace);

        double reconstructed = mash_out;
        for (auto& section : reconstruction_) reconstructed = section.process(reconstructed);

        // Final one-bit error-feedback quantizer.  The sixth-order NTF
        // (1-z^-1)^6/(1-0.92 z^-1)^6 is realized as six causal first-order
        // sections.  Their strictly-causal memories are computed once and
        // reused for both the feedback sum and the section state updates.
        // This is algebraically identical to the polynomial TDF-II form,
        // while avoiding repeated coefficient-history multiplications.
        const double m0 = -final_x_[0] + kFinalPole * final_y_[0];
        const double m1 = -final_x_[1] + kFinalPole * final_y_[1];
        const double m2 = -final_x_[2] + kFinalPole * final_y_[2];
        const double m3 = -final_x_[3] + kFinalPole * final_y_[3];
        const double m4 = -final_x_[4] + kFinalPole * final_y_[4];
        const double m5 = -final_x_[5] + kFinalPole * final_y_[5];
        const double feedback_ntf_minus_one = (((m0 + m1) + m2) + m3) + m4 + m5;
        const double h = -feedback_ntf_minus_one; // (1 - NTF_C) e
        const double v = reconstructed + feedback_ntf_minus_one;
        const double q = (v >= 0.0) ? 1.0 : -1.0;
        const double error = q - v;

        // Commit the six first-order sections in a manually unrolled form.
        // On any fault, fault() clears all stages before returning to caller.
        double stage = error;
        double out = stage + m0; final_x_[0] = stage; final_y_[0] = out; stage = out;
        out = stage + m1; final_x_[1] = stage; final_y_[1] = out; stage = out;
        out = stage + m2; final_x_[2] = stage; final_y_[2] = out; stage = out;
        out = stage + m3; final_x_[3] = stage; final_y_[3] = out; stage = out;
        out = stage + m4; final_x_[4] = stage; final_y_[4] = out; stage = out;
        out = stage + m5; final_x_[5] = stage; final_y_[5] = out;

        const bool finite = std::isfinite(reconstructed) && std::isfinite(h) &&
                            std::isfinite(v) && std::isfinite(error) &&
                            std::isfinite(final_y_[0]) && std::isfinite(final_y_[1]) &&
                            std::isfinite(final_y_[2]) && std::isfinite(final_y_[3]) &&
                            std::isfinite(final_y_[4]) && std::isfinite(final_y_[5]);
        const bool out_of_range = std::abs(x) > kStateTripLimit ||
                                  std::abs(reconstructed) > kStateTripLimit ||
                                  std::abs(h) > kStateTripLimit ||
                                  std::abs(v) > kStateTripLimit ||
                                  std::abs(error) > kStateTripLimit ||
                                  std::abs(final_x_[0]) > kStateTripLimit || std::abs(final_y_[0]) > kStateTripLimit ||
                                  std::abs(final_x_[1]) > kStateTripLimit || std::abs(final_y_[1]) > kStateTripLimit ||
                                  std::abs(final_x_[2]) > kStateTripLimit || std::abs(final_y_[2]) > kStateTripLimit ||
                                  std::abs(final_x_[3]) > kStateTripLimit || std::abs(final_y_[3]) > kStateTripLimit ||
                                  std::abs(final_x_[4]) > kStateTripLimit || std::abs(final_y_[4]) > kStateTripLimit ||
                                  std::abs(final_x_[5]) > kStateTripLimit || std::abs(final_y_[5]) > kStateTripLimit;
        if (!finite || out_of_range) return fault(dsd_bit, trace);

        dsd_bit = (q > 0.0) ? 1U : 0U;
        if (trace != nullptr) {
            trace->scaled_input = x;
            trace->mash_multilevel = mash_out;
            trace->reconstructed = reconstructed;
            trace->mash_error_b = error_b;
            trace->final_error = error;
            trace->final_quantizer_input = v;
        }

#if defined(CHRONAURA_MASH32_ENABLE_DIAGNOSTICS)
        ++diag_.samples;
        update_max(diag_.max_abs_scaled_input, x);
        update_max(diag_.max_abs_mash, mash_out);
        update_max(diag_.max_abs_reconstructed, reconstructed);
        update_max(diag_.max_abs_final_v, v);
        update_max(diag_.max_abs_final_h, h);
        update_max(diag_.max_abs_final_error, error);
#endif
        return true;
    }

    const Diagnostics& diagnostics() const noexcept { return diag_; }
    const Mash32CoreReference::Diagnostics& mash_diagnostics() const noexcept { return mash_.diagnostics(); }
    static constexpr std::array<double, 7> final_ntf_num() noexcept {
        return {{1.0, -6.0, 15.0, -20.0, 15.0, -6.0, 1.0}};
    }
    static constexpr std::array<double, 7> final_ntf_den() noexcept { return kFinalDenominator; }

private:
    struct Biquad {
        double b0, b1, b2, a1, a2;
        double z1 = 0.0, z2 = 0.0;

        void reset() noexcept { z1 = 0.0; z2 = 0.0; }
        double process(double x) noexcept {
            const double y = b0 * x + z1;
            z1 = b1 * x - a1 * y + z2;
            z2 = b2 * x - a2 * y;
            return y;
        }
    };

    // Sixth-order Butterworth reconstruction low-pass, fc=100 kHz,
    // Fs=11.2896 MHz. Flat through 20 kHz; attenuates MASH out-of-band noise
    // before the final one-bit quantizer. SOS form avoids high-order polynomial
    // coefficient sensitivity.
    std::array<Biquad, 3> reconstruction_{{
        {0x1.cb326b3a0fa78p-32, 0x1.cb326b3a0fa78p-31, 0x1.cb326b3a0fa78p-32,
         -0x1.e523f2d035171p+0, 0x1.cbc91555be70ap-1},
        {1.0, 2.0, 1.0, -0x1.ebdc559249590p+0, 0x1.d93f30c8a7cf9p-1},
        {1.0, 2.0, 1.0, -0x1.f7f3ac0989780p+0, 0x1.f17777512b068p-1}
    }};

    // D_C(z) = (1 - 0.92 z^-1)^6.
    // N_C(z) = (1 - z^-1)^6.
    // B_C(z) = D_C(z) - N_C(z).
    static constexpr std::array<double, 7> kFinalDenominator{{
        1.0,
        -0x1.6147ae147ae15p+2,
         0x1.9645a1cac0832p+3,
        -0x1.f25c3dee78185p+3,
         0x1.57de5deec8a02p+3,
        -0x1.fa2cb33aa0273p+1,
         0x1.367429a913b87p-1
    }};

    static constexpr double kStateTripLimit = 8.0;
    Mash32CoreReference mash_{};
    static constexpr double kFinalPole = 0.92;
    std::array<double, kFinalQuantizerOrder> final_x_{};
    std::array<double, kFinalQuantizerOrder> final_y_{};
    Diagnostics diag_{};

    static void update_max(double& target, double value) noexcept {
        target = std::max(target, std::abs(value));
    }

    bool fault(std::uint8_t& bit, Trace* trace) noexcept {
        ++diag_.faults;
        mash_.reset();
        for (auto& section : reconstruction_) section.reset();
        final_x_.fill(0.0);
        final_y_.fill(0.0);
        bit = 0U;
        if (trace != nullptr) *trace = Trace{};
        return false;
    }
};

// ChronAura naming alias: the R2 cascade consists of a conventional MASH 3+2
// cancellation core, reconstruction low-pass and final sixth-order 1-bit SDM.
namespace chronaura::modulators { using Multistage32Modulator = ::ChronAuraMASH32DSD256R2; }
