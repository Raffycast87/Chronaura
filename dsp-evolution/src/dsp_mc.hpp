// ChronAura multichannel DSP core (MC-DSP-01). SEPARATE from the qualified
// stereo core in dsp.hpp: this header never replaces or alters Dsp,
// DirectPcmPath, Asrc or the DSD path. It is consumed only by the separate
// chronaura_mc_engine binary (MC-ENG-01).
//
// Chain (fixed-size, allocation-free after configure()):
//   per input channel: gain -> integer-sample delay -> LR4 crossover split
//   routing matrices: high-band + low-band matrices (out x in); downmix is
//   just a matrix, bass management is routing low bands to the LFE output.
//   peak guard: per-output finite/clamp guard with clip counter.
//
// Realtime rules (same as the stereo core): process() performs no dynamic
// allocation, no locking, no I/O. All storage is fixed-size arrays.
// Configuration is validated in configure() (non-realtime), fail-closed.
#pragma once

#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <string>

namespace ca::mc {

inline constexpr std::size_t MC_MAX_IN_CHANNELS = 8;
inline constexpr std::size_t MC_MAX_OUT_CHANNELS = 8;
inline constexpr std::size_t MC_MAX_DELAY_SAMPLES = 8192;
inline constexpr double MC_MAX_GAIN_DB = 12.0;
inline constexpr double MC_MIN_GAIN_DB = -60.0;
inline constexpr double kPi = 3.14159265358979323846;

namespace detail {
// Scalar transposed-direct-form-II biquad, independent state per channel
// (deliberately NOT ca::Biquad, whose state is a 2-lane SSE2 stereo pair).
struct BiquadState {
    double b0 = 1.0, b1 = 0.0, b2 = 0.0, a1 = 0.0, a2 = 0.0;
    double z1 = 0.0, z2 = 0.0;
    void reset() noexcept { z1 = 0.0; z2 = 0.0; }
    double run(double x) noexcept {
        const double y = b0 * x + z1;
        z1 = b1 * x - a1 * y + z2;
        z2 = b2 * x - a2 * y;
        // Anti-denormal flush: states decaying below 1e-18 are snapped to
        // exact zero (affects no audible sample; avoids denormal stalls
        // if this core is ever compiled for a float/32-bit target).
        if (std::fabs(z1) < 1e-18) z1 = 0.0;
        if (std::fabs(z2) < 1e-18) z2 = 0.0;
        return y;
    }
    double magnitude_at(double w) const noexcept {
        const double nr = b0 + b1 * std::cos(w) + b2 * std::cos(2.0 * w);
        const double ni = -(b1 * std::sin(w) + b2 * std::sin(2.0 * w));
        const double dr = 1.0 + a1 * std::cos(w) + a2 * std::cos(2.0 * w);
        const double di = -(a1 * std::sin(w) + a2 * std::sin(2.0 * w));
        return std::sqrt((nr * nr + ni * ni) / (dr * dr + di * di));
    }
};

// Linkwitz-Riley 4th order: two cascaded Butterworth 2nd-order sections
// (Q = 1/sqrt(2)). Standard bilinear coefficients, double precision.
inline BiquadState butterworth2(double freq_hz, double sample_rate, bool highpass) noexcept {
    BiquadState b;
    const double w = 2.0 * kPi * freq_hz / sample_rate;
    const double al = std::sin(w) / (2.0 * 0.70710678118654752440);
    const double c = std::cos(w);
    const double a0 = 1.0 + al;
    if (highpass) {
        b.b0 = ((1.0 + c) * 0.5) / a0; b.b1 = -(1.0 + c) / a0; b.b2 = ((1.0 + c) * 0.5) / a0;
    } else {
        b.b0 = ((1.0 - c) * 0.5) / a0; b.b1 = (1.0 - c) / a0; b.b2 = ((1.0 - c) * 0.5) / a0;
    }
    b.a1 = (-2.0 * c) / a0;
    b.a2 = (1.0 - al) / a0;
    return b;
}
} // namespace detail

struct McConfig {
    std::size_t input_channels = 0;   // 1..MC_MAX_IN_CHANNELS
    std::size_t output_channels = 0;  // 1..MC_MAX_OUT_CHANNELS
    // output = matrix_high * high_band + matrix_low * low_band.
    // Full-band mode (crossover disabled) uses matrix_high only.
    std::array<std::array<double, MC_MAX_IN_CHANNELS>, MC_MAX_OUT_CHANNELS> matrix_high{};
    std::array<std::array<double, MC_MAX_IN_CHANNELS>, MC_MAX_OUT_CHANNELS> matrix_low{};
    bool crossover_enabled = false;
    double crossover_hz = 80.0;
    std::array<double, MC_MAX_IN_CHANNELS> gain_db{};
    std::array<std::size_t, MC_MAX_IN_CHANNELS> delay_samples{};
    int lfe_output = -1;
};


// Standard 5.1 bass-managed factory: input order FL FR C LFE SL SR. Mains
// carry the high band above crossover_hz; low bands of FL/FR/C/SL/SR are
// summed into the LFE output together with the discrete LFE input. This is
// PCM bass management only, not a compressed-stream decoder.
inline McConfig config_5_1_bass_managed(double crossover_hz = 80.0) noexcept {
    McConfig c;
    c.input_channels = 6;
    c.output_channels = 6;
    c.crossover_enabled = true;
    c.crossover_hz = crossover_hz;
    c.lfe_output = 3;
    for (std::size_t ch = 0; ch < 6; ++ch) {
        c.gain_db[ch] = 0.0;
        c.delay_samples[ch] = 0;
        c.matrix_high[ch][ch] = 1.0;
    }
    c.matrix_high[3][3] = 1.0;
    for (std::size_t in = 0; in < 6; ++in)
        if (in != 3) c.matrix_low[3][in] = 1.0;
    return c;
}

// Standard 5.1 -> stereo downmix (Lo/Ro): L = FL + 0.7071*C + 0.7071*SL,
// R symmetric, LFE excluded.
inline McConfig config_5_1_to_stereo_downmix() noexcept {
    McConfig c;
    c.input_channels = 6;
    c.output_channels = 2;
    c.crossover_enabled = false;
    constexpr double kSide = 0.70710678118654752440;
    c.matrix_high[0][0] = 1.0; c.matrix_high[0][2] = kSide; c.matrix_high[0][4] = kSide;
    c.matrix_high[1][1] = 1.0; c.matrix_high[1][2] = kSide; c.matrix_high[1][5] = kSide;
    for (std::size_t ch = 0; ch < 6; ++ch) c.gain_db[ch] = 0.0;
    return c;
}

class McDsp {
public:
    static constexpr std::size_t kMaxBlockFrames = 8192;

    // Non-realtime validation + coefficient build. Fail-closed: any invalid
    // field returns false with a readable reason; previous config untouched.
    bool configure(const McConfig& cfg_in, double sample_rate, std::string& err) {
        const McConfig& cfg = cfg_in;
        const auto fail = [&err](const char* msg) { err = msg; return false; };
        if (cfg.input_channels == 0 || cfg.input_channels > MC_MAX_IN_CHANNELS)
            return fail("MC: input_channels fuori range (1..8)");
        if (cfg.output_channels == 0 || cfg.output_channels > MC_MAX_OUT_CHANNELS)
            return fail("MC: output_channels fuori range (1..8)");
        if (!(sample_rate > 0.0) || !std::isfinite(sample_rate))
            return fail("MC: sample_rate non valido");
        if (cfg.lfe_output < -1 ||
            cfg.lfe_output >= static_cast<int>(cfg.output_channels))
            return fail("MC: lfe_output fuori range");
        if (cfg.crossover_enabled) {
            const double nyquist = sample_rate * 0.5;
            if (!std::isfinite(cfg.crossover_hz) || cfg.crossover_hz < 10.0 ||
                cfg.crossover_hz >= nyquist * 0.9)
                return fail("MC: crossover_hz fuori range valido per il sample rate");
        }
        for (std::size_t o = 0; o < cfg.output_channels; ++o)
            for (std::size_t i = 0; i < cfg.input_channels; ++i) {
                if (!std::isfinite(cfg.matrix_high[o][i]) ||
                    !std::isfinite(cfg.matrix_low[o][i]))
                    return fail("MC: coefficiente di matrice non finito");
            }
        for (std::size_t i = 0; i < cfg.input_channels; ++i) {
            if (!std::isfinite(cfg.gain_db[i]) || cfg.gain_db[i] < MC_MIN_GAIN_DB ||
                cfg.gain_db[i] > MC_MAX_GAIN_DB)
                return fail("MC: gain_db per canale fuori range (-60..+12)");
            if (cfg.delay_samples[i] >= MC_MAX_DELAY_SAMPLES)
                return fail("MC: delay_samples per canale oltre il massimo (8191)");
        }
        config_ = cfg;
        sample_rate_ = sample_rate;
        for (std::size_t i = 0; i < MC_MAX_IN_CHANNELS; ++i) {
            gain_lin_[i] = std::pow(10.0, cfg.gain_db[i] / 20.0);
            if (i < cfg.input_channels && cfg.crossover_enabled) {
                hp_[i][0] = detail::butterworth2(cfg.crossover_hz, sample_rate, true);
                hp_[i][1] = hp_[i][0];
                lp_[i][0] = detail::butterworth2(cfg.crossover_hz, sample_rate, false);
                lp_[i][1] = lp_[i][0];
            }
        }
        configured_ = true;
        reset_stream();
        err.clear();
        return true;
    }

    bool configured() const noexcept { return configured_; }
    const McConfig& config() const noexcept { return config_; }
    double sample_rate() const noexcept { return sample_rate_; }
    std::uint64_t clips() const noexcept { return clips_; }
    std::uint64_t blocks() const noexcept { return blocks_; }

    // Full state reset (stream start / discontinuity): biquad states and
    // delay lines zeroed; configuration preserved.
    void reset_stream() noexcept {
        for (auto& per_ch : hp_) for (auto& b : per_ch) b.reset();
        for (auto& per_ch : lp_) for (auto& b : per_ch) b.reset();
        for (auto& line : delay_) line.fill(0.0);
        delay_pos_.fill(0);
        scratch_high_.fill(0.0);
        scratch_low_.fill(0.0);
    }

    // Realtime-safe: no allocation, no locking, no I/O. Non-finite input is
    // treated as 0.0 and counted as a clip; output is clamped to full scale
    // with clip counting. in/out are interleaved double buffers holding at
    // least frames*channels samples. Returns frames actually processed.
    std::size_t process(const double* in, std::size_t frames, double* out) noexcept {
        if (!configured_ || !in || !out) return 0;
        const std::size_t em = frames < kMaxBlockFrames ? frames : kMaxBlockFrames;
        const std::size_t n_in = config_.input_channels;
        const std::size_t n_out = config_.output_channels;
        for (std::size_t f = 0; f < em; ++f) {
            for (std::size_t i = 0; i < n_in; ++i) {
                double x = in[f * n_in + i];
                if (!std::isfinite(x)) { x = 0.0; ++clips_; }
                x *= gain_lin_[i];
                double delayed = x;
                const std::size_t d = config_.delay_samples[i];
                if (d > 0) {
                    auto& line = delay_[i];
                    const std::size_t pos = delay_pos_[i];
                    line[pos] = x;
                    const std::size_t src =
                        (pos + MC_MAX_DELAY_SAMPLES - (d % MC_MAX_DELAY_SAMPLES)) %
                        MC_MAX_DELAY_SAMPLES;
                    delayed = line[src];
                    delay_pos_[i] = (pos + 1) % MC_MAX_DELAY_SAMPLES;
                }
                if (config_.crossover_enabled) {
                    scratch_high_[i] = hp_[i][1].run(hp_[i][0].run(delayed));
                    scratch_low_[i] = lp_[i][1].run(lp_[i][0].run(delayed));
                } else {
                    scratch_high_[i] = delayed;
                    scratch_low_[i] = 0.0;
                }
            }
            for (std::size_t o = 0; o < n_out; ++o) {
                double y = 0.0;
                for (std::size_t i = 0; i < n_in; ++i) {
                    y += config_.matrix_high[o][i] * scratch_high_[i];
                    if (config_.crossover_enabled)
                        y += config_.matrix_low[o][i] * scratch_low_[i];
                }
                if (!std::isfinite(y)) { y = 0.0; ++clips_; }
                else if (y >= 1.0) { y = 1.0 - 1.0 / 2147483648.0; ++clips_; }
                else if (y <= -1.0) { y = -1.0; ++clips_; }
                out[f * n_out + o] = y;
            }
        }
        ++blocks_;
        return em;
    }

private:
    McConfig config_{};
    double sample_rate_ = 0.0;
    bool configured_ = false;
    std::array<double, MC_MAX_IN_CHANNELS> gain_lin_{};
    std::array<std::array<detail::BiquadState, 2>, MC_MAX_IN_CHANNELS> hp_{};
    std::array<std::array<detail::BiquadState, 2>, MC_MAX_IN_CHANNELS> lp_{};
    std::array<std::array<double, MC_MAX_DELAY_SAMPLES>, MC_MAX_IN_CHANNELS> delay_{};
    std::array<std::size_t, MC_MAX_IN_CHANNELS> delay_pos_{};
    std::array<double, MC_MAX_IN_CHANNELS> scratch_high_{};
    std::array<double, MC_MAX_IN_CHANNELS> scratch_low_{};
    std::uint64_t clips_ = 0;
    std::uint64_t blocks_ = 0;
};

// Sample-format helpers. Input is interleaved S16 (the EngineRuntime capture
// contract); output is left-aligned S32, ready for the existing
// pack_s32_samples_le() container packing in audio_backend.hpp. The
// identity/full-band path is sample-exact in the top 16 bits.
// MC-ENG-02: float variant for follower ring output (same clamping).
inline void s16_interleaved_to_double(const std::int16_t* in, std::size_t frames,
                                      std::size_t channels, double* out) noexcept {
    const std::size_t n = frames * channels;
    for (std::size_t i = 0; i < n; ++i)
        out[i] = static_cast<double>(in[i]) * (1.0 / 32768.0);
}

inline void double_to_s32_left_aligned(const double* in, std::size_t frames,
                                       std::size_t channels,
                                       std::int32_t* out) noexcept {
    const std::size_t n = frames * channels;
    for (std::size_t i = 0; i < n; ++i) {
        double x = in[i];
        if (!std::isfinite(x)) x = 0.0;
        if (x >= 1.0) x = 1.0 - 1.0 / 2147483648.0;
        else if (x <= -1.0) x = -1.0;
        out[i] = static_cast<std::int32_t>(std::lrint(x * 2147483648.0));
    }
}

inline void double_to_s32_left_aligned_f32(const float* in, std::size_t frames,
                                           std::size_t channels,
                                           std::int32_t* out) noexcept {
    const std::size_t n = frames * channels;
    for (std::size_t i = 0; i < n; ++i) {
        double x = static_cast<double>(in[i]);
        if (!std::isfinite(x)) x = 0.0;
        if (x >= 1.0) x = 1.0 - 1.0 / 2147483648.0;
        else if (x <= -1.0) x = -1.0;
        out[i] = static_cast<std::int32_t>(std::lrint(x * 2147483648.0));
    }
}

} // namespace ca::mc
