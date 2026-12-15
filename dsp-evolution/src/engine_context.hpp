// ChronAura Engine WorkerContext contract. Non-owning zero-allocation audio block descriptor
// for realtime DSP processing pipelines. Pure C++17, zero OS or audio-driver headers.
#pragma once

#include <cstddef>
#include <cstdint>

namespace ca::engine {

enum class BlockState : std::uint8_t {
    Ok = 0,
    XrunDetected = 1,
    Discontinuity = 2,
    Error = 3
};

struct WorkerContext {
    // Non-owning pointers to interleaved PCM sample buffers.
    const double* capture_frames_f64 = nullptr;
    double* playback_frames_f64 = nullptr;

    const float* capture_frames_f32 = nullptr;
    float* playback_frames_f32 = nullptr;

    const std::int32_t* capture_frames_s32 = nullptr;
    std::int32_t* playback_frames_s32 = nullptr;

    const std::int16_t* capture_frames_s16 = nullptr;
    std::int16_t* playback_frames_s16 = nullptr;

    std::size_t frame_count = 0;
    std::size_t channels = 2;
    std::uint64_t sample_rate = 0;
    std::uint64_t monotonic_timestamp_ns = 0;

    BlockState state = BlockState::Ok;
    int backend_errno = 0;

    constexpr bool has_capture_buffer() const noexcept {
        return capture_frames_f64 != nullptr || capture_frames_f32 != nullptr ||
               capture_frames_s32 != nullptr || capture_frames_s16 != nullptr;
    }

    constexpr bool has_playback_buffer() const noexcept {
        return playback_frames_f64 != nullptr || playback_frames_f32 != nullptr ||
               playback_frames_s32 != nullptr || playback_frames_s16 != nullptr;
    }

    constexpr bool has_discontinuity() const noexcept {
        return state == BlockState::XrunDetected || state == BlockState::Discontinuity;
    }

    constexpr bool is_ok() const noexcept {
        return state == BlockState::Ok && backend_errno == 0;
    }

    constexpr bool is_valid() const noexcept {
        return frame_count > 0 && channels > 0 && sample_rate > 0 &&
               has_capture_buffer() && has_playback_buffer();
    }
};

} // namespace ca::engine
