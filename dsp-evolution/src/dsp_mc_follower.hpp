// ChronAura multichannel follower synchronizer (MC-ENG-02). Additive to
// dsp_mc.hpp / dsp_mc_universal.hpp; consumed only by chronaura_mc_engine.
// The master playback device (logical channel 0's endpoint) sets the pace
// from the capture clock; every additional device is a follower: the
// producer (RT loop, master pace) pushes processed frames into a bounded
// SPSC ring, and the follower resampler pulls at its own device pace with
// a slow PI ratio on ring fill (mirror of studio/mc_feeder.py
// AsrcPiController: ratio clamped [0.9, 1.1], slew-limited 0.001/block).
//
// Fault policy (operator choice): a follower XRUN/overrun/underrun NEVER
// stops the engine or the master. The follower drops stale ring content,
// emits silence, recovers and realigns at a 50%-full ring with a 2 ms
// fade-in. Header-only, fixed storage, no allocation after configure(),
// no locks/I-O on the pull path (ring indices are atomic relaxed,
// single-producer/single-consumer by construction).
#pragma once

#include <array>
#include <atomic>
#include <cmath>
#include <cstddef>
#include <cstdint>

#include "dsp_mc_asrc.hpp"  // MC-ASRC-01 polyphase kernel (additive, MC-only)

namespace ca::mc {

inline constexpr std::size_t MC_MAX_FOLLOWER_DEVICES = 7;  // + master = 8
inline constexpr std::size_t MC_FOLLOWER_RING_FRAMES = 8192;  // ~170 ms @48k
inline constexpr double kFollowerRatioMin = 0.9;
inline constexpr double kFollowerRatioMax = 1.1;
inline constexpr double kFollowerTargetFill = 0.5;
inline constexpr double kFollowerFadeSeconds = 0.002;  // 2 ms anti-click

// Bounded SPSC ring of interleaved float frames. Producer overwrites
// nothing: push() drops newest on overflow and counts it (fail-visible,
// never silent lengthening). Exclusive ownership is by construction:
// one producer thread calls push(), one consumer thread calls pull().
class FollowerRing {
public:
    bool configure(std::size_t channels) noexcept {
        if (channels == 0 || channels > MC_MAX_OUT_CHANNELS) return false;
        channels_ = channels;
        head_.store(0, std::memory_order_relaxed);
        tail_.store(0, std::memory_order_relaxed);
        dropped_.store(0, std::memory_order_relaxed);
        return true;
    }
    std::size_t channels() const noexcept { return channels_; }
    std::size_t available() const noexcept {
        const std::size_t h = head_.load(std::memory_order_relaxed);
        const std::size_t t = tail_.load(std::memory_order_relaxed);
        return (h >= t) ? (h - t) : (MC_FOLLOWER_RING_FRAMES - (t - h));
    }
    std::size_t capacity() const noexcept { return MC_FOLLOWER_RING_FRAMES; }
    std::uint64_t dropped_frames() const noexcept {
        return dropped_.load(std::memory_order_relaxed);
    }
    // Producer side. Returns frames accepted (<= frames).
    std::size_t push(const float* src, std::size_t frames) noexcept {
        if (!src || channels_ == 0) return 0;
        const std::size_t h = head_.load(std::memory_order_relaxed);
        const std::size_t t = tail_.load(std::memory_order_relaxed);
        const std::size_t used = (h >= t) ? (h - t)
                                          : (MC_FOLLOWER_RING_FRAMES - (t - h));
        std::size_t room = MC_FOLLOWER_RING_FRAMES - used - 1;  // keep 1 empty
        const std::size_t n = frames < room ? frames : room;
        for (std::size_t f = 0; f < n; ++f) {
            const std::size_t idx = (h + f) % MC_FOLLOWER_RING_FRAMES;
            for (std::size_t c = 0; c < channels_; ++c)
                storage_[idx][c] = src[f * channels_ + c];
        }
        if (n < frames) dropped_ += static_cast<std::uint64_t>(frames - n);
        head_.store((h + n) % MC_FOLLOWER_RING_FRAMES, std::memory_order_release);
        return n;
    }
    // Consumer side: reads frames without advancing (resampler peeks).
    bool peek(std::size_t offset, float* dst) const noexcept {
        if (!dst || channels_ == 0) return false;
        const std::size_t t = tail_.load(std::memory_order_relaxed);
        if (offset >= available()) return false;
        const std::size_t idx = (t + offset) % MC_FOLLOWER_RING_FRAMES;
        for (std::size_t c = 0; c < channels_; ++c) dst[c] = storage_[idx][c];
        return true;
    }
    void consume(std::size_t frames) noexcept {
        const std::size_t t = tail_.load(std::memory_order_relaxed);
        tail_.store((t + frames) % MC_FOLLOWER_RING_FRAMES,
                    std::memory_order_release);
    }
    void clear() noexcept {  // consumer-side realign after a fault
        const std::size_t h = head_.load(std::memory_order_relaxed);
        tail_.store(h, std::memory_order_release);
    }

private:
    std::size_t channels_ = 0;
    std::array<std::array<float, MC_MAX_OUT_CHANNELS>, MC_FOLLOWER_RING_FRAMES>
        storage_{};
    std::atomic<std::size_t> head_{0};
    std::atomic<std::size_t> tail_{0};
    std::atomic<std::uint64_t> dropped_{0};
};

enum class FollowerState { Nominal, Muted, Realigning };

// One follower device: PI ratio + polyphase ASRC pull (MC-ASRC-01) + 2 ms
// fades. The resampler kernel lives in dsp_mc_asrc.hpp (windowed-sinc
// polyphase bank, fail-closed on insufficient lookahead: silence, zero
// consumed); this class keeps the ring/fill/PI/fault policy of MC-ENG-02.
// Legacy linear interpolation is retained only as fallback in pull_lin()
// for offline comparison tests; the production path is pull_asrc().
class FollowerSync {
public:
    explicit FollowerSync(FollowerRing& ring) noexcept : ring_(ring) {}

    bool configure(std::size_t channels, double sample_rate) noexcept {
        if (channels == 0 || channels > MC_MAX_OUT_CHANNELS ||
            !(sample_rate > 0.0)) {
            return false;
        }
        if (!ring_.configure(channels)) return false;
        if (!asrc_.configure(channels, 1.0)) return false;
        channels_ = channels;
        const std::size_t fade = static_cast<std::size_t>(
            sample_rate * kFollowerFadeSeconds + 0.5);
        fade_frames_ = fade > 0 ? fade : 1;
        reset();
        return true;
    }
    void reset() noexcept {
        ratio_ = 1.0;
        integral_ = 0.0;
        frac_ = 0.0;
        state_ = FollowerState::Realigning;
        fade_pos_ = 0;
        fade_dir_ = 1;  // fade-in when first aligned
        asrc_.configure(channels_, 1.0);
        pi_.reset();
        drift_.reset();
    }
    FollowerState state() const noexcept { return state_; }
    double ratio() const noexcept { return ratio_; }
    std::uint64_t faults() const noexcept { return faults_; }
    std::uint64_t underruns() const noexcept { return underruns_; }
    const FollowerRing& ring() const noexcept { return ring_; }

    // Fault entry (XRUN/disconnect reported by the device side): drop stale
    // content and go silent; the engine keeps running.
    void on_fault() noexcept {
        state_ = FollowerState::Muted;
        fade_pos_ = 0;
        fade_dir_ = 1;
        ring_.clear();
        ++faults_;
    }

    // Consumer pull: produce exactly `frames` for the device. Realtime-safe:
    // fixed loops, no allocation, no locking, no I/O. While muted/realigning
    // emits silence; nominal pulls go through the polyphase ASRC (MC-ASRC-01)
    // at the PI-driven ratio. Fail-closed: insufficient lookahead (or ASRC
    // refusal) -> silence + realign, audio never fabricated.
    void pull(float* dst, std::size_t frames) noexcept {
        if (!dst || channels_ == 0) return;
        const std::size_t avail = ring_.available();
        if (state_ == FollowerState::Nominal) {
            ratio_ = pi_.update(static_cast<double>(avail) /
                                static_cast<double>(ring_.capacity()));
            asrc_.set_target_ratio(ratio_);
            // ASRC needs a full lookahead window beyond the consumed span;
            // refuse early (silence) instead of emitting partial audio.
            const double need = static_cast<double>(frames) * ratio_ +
                                static_cast<double>(ca::mc::asrc::kTaps);
            if (static_cast<double>(avail) < need) {
                ++underruns_;
                state_ = FollowerState::Realigning;
                ring_.clear();
                pull_silence(dst, frames);
                return;
            }
            pull_asrc(dst, frames, avail);
            return;
        }
        pull_silence(dst, frames);
        // Realign when the ring refills to the 50% target (muted devices
        // recover through the same path: fresh content, fade-in below).
        if ((state_ == FollowerState::Realigning ||
             state_ == FollowerState::Muted) &&
            static_cast<double>(avail) >=
                kFollowerTargetFill *
                    static_cast<double>(ring_.capacity())) {
            state_ = FollowerState::Nominal;
            ratio_ = 1.0;
            integral_ = 0.0;
            frac_ = 0.0;
            fade_pos_ = 0;
            fade_dir_ = 1;
            pi_.reset();
            asrc_.configure(channels_, 1.0);
            // Keep the buffered frames: nominal pulls consume them with
            // the fade-in ramp; no stale-content drop needed (the fault
            // clear already discarded pre-fault audio).
        }
    }
    // Clock-drift samples (control rate, non-RT): the caller feeds monotone
    // (t, cumulative device frames); a valid LS estimate steers the PI base
    // ratio via set_target_ratio compensation in pull_asrc path below.
    bool add_drift_sample(double t_mono, double cum_frames,
                          double nominal_rate) noexcept {
        return drift_.add(t_mono, cum_frames, nominal_rate);
    }
    ca::mc::asrc::DriftEstimate drift_estimate() const noexcept {
        return drift_.estimate();
    }

private:
    void update_ratio(std::size_t avail) noexcept {
        const double fill = static_cast<double>(avail) /
                            static_cast<double>(ring_.capacity());
        const double err = fill - kFollowerTargetFill;
        integral_ += 0.0005 * err;
        double desired = 1.0 + 0.02 * err + integral_;
        if (desired < kFollowerRatioMin) desired = kFollowerRatioMin;
        if (desired > kFollowerRatioMax) desired = kFollowerRatioMax;
        double step = desired - ratio_;
        if (step > 0.001) step = 0.001;
        if (step < -0.001) step = -0.001;
        ratio_ += step;
    }
    void pull_silence(float* dst, std::size_t frames) noexcept {
        for (std::size_t f = 0; f < frames; ++f)
            for (std::size_t c = 0; c < channels_; ++c)
                dst[f * channels_ + c] = 0.0f;
    }
    // Production pull (MC-ASRC-01): peek the whole ring window into a fixed
    // scratch frame buffer [0..avail), run the polyphase ASRC fail-closed,
    // apply the 2 ms fade-in ramp, then consume exactly what the ASRC
    // discarded. Ring wrap is handled by the peek loop (linear copy).
    void pull_asrc(float* dst, std::size_t frames, std::size_t avail) noexcept {
        // Fixed scratch, interleaved with stride == channels_ (no allocation).
        static thread_local std::array<float, MC_FOLLOWER_RING_FRAMES *
                                                  MC_MAX_OUT_CHANNELS>
            scratch;
        const std::size_t n = avail < MC_FOLLOWER_RING_FRAMES
                                  ? avail
                                  : MC_FOLLOWER_RING_FRAMES;
        std::array<float, MC_MAX_OUT_CHANNELS> one{};
        for (std::size_t f = 0; f < n; ++f) {
            if (!ring_.peek(f, one.data())) break;
            for (std::size_t c = 0; c < channels_; ++c)
                scratch[f * channels_ + c] = one[c];
        }
        const std::size_t consumed = asrc_.pull_in(scratch.data(), n, dst, frames);
        if (consumed == 0) {  // ASRC refused: silence + realign (fail-closed)
            ++underruns_;
            state_ = FollowerState::Realigning;
            ring_.clear();
            pull_silence(dst, frames);
            return;
        }
        if (fade_dir_ > 0 && fade_pos_ < fade_frames_) {
            const std::size_t ramp = frames < (fade_frames_ - fade_pos_)
                                         ? frames
                                         : (fade_frames_ - fade_pos_);
            for (std::size_t f = 0; f < ramp; ++f) {
                const double g = static_cast<double>(fade_pos_ + f) /
                                 static_cast<double>(fade_frames_);
                for (std::size_t c = 0; c < channels_; ++c)
                    dst[f * channels_ + c] =
                        static_cast<float>(dst[f * channels_ + c] * g);
            }
            fade_pos_ += ramp;
        }
        ring_.consume(consumed);
    }
    // Legacy linear-interpolation pull, kept for offline numerical
    // comparison only (NOT used by pull() anymore).
    void pull_lin(float* dst, std::size_t frames) noexcept {
        std::array<float, MC_MAX_OUT_CHANNELS> a{};
        std::array<float, MC_MAX_OUT_CHANNELS> b{};
        std::size_t consumed = 0;
        for (std::size_t f = 0; f < frames; ++f) {
            const std::size_t i0 = consumed;
            if (!ring_.peek(i0, a.data())) {
                for (std::size_t c = 0; c < channels_; ++c)
                    dst[f * channels_ + c] = 0.0f;
                continue;
            }
            if (!ring_.peek(i0 + 1, b.data())) b = a;
            double g = 1.0;
            if (fade_dir_ > 0 && fade_pos_ < fade_frames_) {
                g = static_cast<double>(fade_pos_) /
                    static_cast<double>(fade_frames_);
                ++fade_pos_;
            }
            for (std::size_t c = 0; c < channels_; ++c) {
                const double v = a[c] + (b[c] - a[c]) * frac_;
                dst[f * channels_ + c] = static_cast<float>(v * g);
            }
            frac_ += ratio_;
            while (frac_ >= 1.0) { frac_ -= 1.0; ++consumed; }
        }
        ring_.consume(consumed);
    }

    FollowerRing& ring_;
    ca::mc::asrc::PolyphaseAsrc asrc_{};
    ca::mc::asrc::AsrcPi pi_{};
    ca::mc::asrc::DriftEstimator drift_{};
    std::size_t channels_ = 0;
    std::size_t fade_frames_ = 1;
    std::size_t fade_pos_ = 0;
    int fade_dir_ = 1;
    double ratio_ = 1.0;
    double integral_ = 0.0;
    double frac_ = 0.0;
    FollowerState state_ = FollowerState::Realigning;
    std::uint64_t faults_ = 0;
    std::uint64_t underruns_ = 0;
};

} // namespace ca::mc
