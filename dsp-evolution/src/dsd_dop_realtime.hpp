// ChronAura DoP256 realtime-safe packer and DspProcessFn adapter.
// Pure C++17, non-owning over WorkerContext, zero dynamic allocations,
// zero mutexes/locks, zero blocking I/O, zero OS or audio-driver headers.
#pragma once

#include "dsd_stream.hpp"
#include "engine_context.hpp"

#include <array>
#include <cstddef>
#include <cstdint>
#include <string>

namespace ca::engine {

// Non-owning DoP256 packer writing 24-bit DoP words into interleaved S32_LE
// stereo frames (2 * dop_frames std::int32_t elements).
// Alternates DoP markers 0x05 / 0xFA in bits [23:16] and resets phase
// deterministically on reset().
class DoP256PackerS32 {
public:
    static constexpr std::uint8_t kMarkerA = 0x05U;
    static constexpr std::uint8_t kMarkerB = 0xFAU;

    DoP256PackerS32() noexcept = default;

    void reset() noexcept {
        acc_l_ = 0U;
        acc_r_ = 0U;
        bits_ = 0U;
        marker_ = kMarkerA;
    }

    std::uint8_t current_marker() const noexcept { return marker_; }
    std::uint8_t pending_bits() const noexcept { return bits_; }

    // Push one stereo DSD bit pair (bit_l, bit_r in {0, 1}).
    // When 16 bits have been accumulated, writes one stereo DoP frame
    // into out_s32[frame_pos * 2 .. frame_pos * 2 + 1] and advances frame_pos.
    // Returns false (fail-closed) if out_s32 is null or capacity_frames is exceeded.
    bool push_bit_pair(std::uint8_t bit_l,
                       std::uint8_t bit_r,
                       std::int32_t* out_s32,
                       std::size_t capacity_frames,
                       std::size_t& frame_pos) noexcept {
        if (out_s32 == nullptr) {
            return false;
        }
        acc_l_ = static_cast<std::uint16_t>((acc_l_ << 1U) | (bit_l & 1U));
        acc_r_ = static_cast<std::uint16_t>((acc_r_ << 1U) | (bit_r & 1U));
        ++bits_;
        if (bits_ < 16U) {
            return true;
        }
        if (frame_pos >= capacity_frames) {
            return false;
        }
        const std::uint32_t marker_bits = static_cast<std::uint32_t>(marker_) << 16U;
        const std::uint32_t word_l = marker_bits | static_cast<std::uint32_t>(acc_l_);
        const std::uint32_t word_r = marker_bits | static_cast<std::uint32_t>(acc_r_);
        out_s32[frame_pos * 2U] = static_cast<std::int32_t>(word_l);
        out_s32[frame_pos * 2U + 1U] = static_cast<std::int32_t>(word_r);
        ++frame_pos;

        marker_ = (marker_ == kMarkerA) ? kMarkerB : kMarkerA;
        acc_l_ = 0U;
        acc_r_ = 0U;
        bits_ = 0U;
        return true;
    }

private:
    std::uint16_t acc_l_ = 0U;
    std::uint16_t acc_r_ = 0U;
    std::uint8_t bits_ = 0U;
    std::uint8_t marker_ = kMarkerA;
};

// Realtime-safe DSD/DoP256 processing state connecting HalfbandCascadeStereoStream,
// DsdReferenceStereoModulator, and DoP256PackerS32 to EngineRuntime::DspProcessFn.
class DsdDopRealtimeAdapter {
public:
    explicit DsdDopRealtimeAdapter(std::uint64_t input_rate = 352800ULL,
                                   const char* filter = "ca.ref.05")
        : input_rate_(input_rate),
          stages_(input_rate == 352800ULL ? 5U : (input_rate == 705600ULL ? 4U : 0U)),
          upsampler_(stages_),
          modulator_(filter != nullptr ? filter : "ca.ref.05") {
        valid_ = (input_rate_ == 352800ULL || input_rate_ == 705600ULL) &&
                 modulator_.valid();
        err_scratch_.reserve(128U);
    }

    bool valid() const noexcept { return valid_; }
    std::uint64_t input_rate() const noexcept { return input_rate_; }
    unsigned stages() const noexcept { return stages_; }
    std::size_t oversample_ratio() const noexcept { return std::size_t(1U) << stages_; }

    void reset() noexcept {
        upsampler_.reset();
        modulator_.reset();
        packer_.reset();
    }

    bool process(WorkerContext& ctx) noexcept {
        if (!valid_ || !ctx.is_valid() || ctx.channels != 2U) {
            return false;
        }
        if (ctx.playback_frames_s32 == nullptr || ctx.sample_rate != input_rate_) {
            return false;
        }
        if (ctx.capture_frames_s16 == nullptr &&
            ctx.capture_frames_f64 == nullptr &&
            ctx.capture_frames_f32 == nullptr &&
            ctx.capture_frames_s32 == nullptr) {
            return false;
        }

        if (ctx.has_discontinuity()) {
            reset();
        }

        const std::size_t nbits = oversample_ratio();
        const std::size_t out_capacity_frames = (ctx.frame_count * nbits) / 16U;
        std::size_t out_frame_pos = 0U;
        std::array<ca::StereoSample, 64> hi{};

        for (std::size_t i = 0; i < ctx.frame_count; ++i) {
            double l = 0.0;
            double r = 0.0;
            read_stereo_sample(ctx, i, l, r);

            upsampler_.process({0.5 * l, 0.5 * r}, hi);
            for (std::size_t j = 0; j < nbits; ++j) {
                std::uint8_t bit_l = 0U;
                std::uint8_t bit_r = 0U;
                if (!modulator_.process(hi[j].l, hi[j].r, bit_l, bit_r, err_scratch_)) {
                    return false;
                }
                if (!packer_.push_bit_pair(bit_l,
                                           bit_r,
                                           ctx.playback_frames_s32,
                                           out_capacity_frames,
                                           out_frame_pos)) {
                    return false;
                }
            }
        }
        return true;
    }

private:
    static void read_stereo_sample(const WorkerContext& ctx,
                                   std::size_t frame_idx,
                                   double& l,
                                   double& r) noexcept {
        const std::size_t idx = frame_idx * 2U;
        if (ctx.capture_frames_f64 != nullptr) {
            l = ctx.capture_frames_f64[idx];
            r = ctx.capture_frames_f64[idx + 1U];
        } else if (ctx.capture_frames_f32 != nullptr) {
            l = static_cast<double>(ctx.capture_frames_f32[idx]);
            r = static_cast<double>(ctx.capture_frames_f32[idx + 1U]);
        } else if (ctx.capture_frames_s32 != nullptr) {
            constexpr double kInvS32 = 1.0 / 2147483648.0;
            l = static_cast<double>(ctx.capture_frames_s32[idx]) * kInvS32;
            r = static_cast<double>(ctx.capture_frames_s32[idx + 1U]) * kInvS32;
        } else {
            constexpr double kInvS16 = 1.0 / 32768.0;
            l = static_cast<double>(ctx.capture_frames_s16[idx]) * kInvS16;
            r = static_cast<double>(ctx.capture_frames_s16[idx + 1U]) * kInvS16;
        }
    }

    std::uint64_t input_rate_ = 352800ULL;
    unsigned stages_ = 5U;
    bool valid_ = false;
    ca::HalfbandCascadeStereoStream upsampler_;
    ca::DsdReferenceStereoModulator modulator_;
    DoP256PackerS32 packer_{};
    std::string err_scratch_{};
};

// DspProcessFn-compatible realtime callback adapter.
inline bool dsd_dop_process_fn(WorkerContext& ctx, void* user_data) noexcept {
    if (user_data == nullptr) {
        return false;
    }
    auto* adapter = static_cast<DsdDopRealtimeAdapter*>(user_data);
    return adapter->process(ctx);
}

} // namespace ca::engine
