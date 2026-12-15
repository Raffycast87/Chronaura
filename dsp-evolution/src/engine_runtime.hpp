// ChronAura EngineRuntime: deterministic, realtime-safe Capture -> DSP -> Playback
// orchestration over PcmStream and non-owning WorkerContext.
// Zero dynamic allocations, zero mutexes, zero blocking I/O on the audio path.
#pragma once

#include "audio_backend.hpp"
#include "engine_context.hpp"

#include <atomic>
#include <cstddef>
#include <cstdint>

namespace ca::engine {

enum class OutputMode : std::uint8_t {
    Pcm = 0,
    DoP256 = 1
};

struct EngineRuntimeConfig {
    std::uint64_t period_frames = 256;
    std::size_t channels = 2;
    std::uint64_t sample_rate = 48000;
    std::uint64_t fir_output_rate = 0;
    OutputMode output_mode = OutputMode::Pcm;
    int wait_timeout_ms = 200;
    unsigned max_no_progress_waits = 100U;
};

constexpr bool is_valid_dop256_geometry(const EngineRuntimeConfig& cfg) noexcept {
    return cfg.output_mode == OutputMode::DoP256 &&
           cfg.channels == 2U &&
           cfg.sample_rate == 352800ULL &&
           (cfg.fir_output_rate == 352800ULL || cfg.fir_output_rate == 705600ULL);
}

struct EngineRuntimeStats {
    std::uint64_t capture_frames = 0;
    std::uint64_t playback_frames = 0;
    std::uint64_t capture_xruns = 0;
    std::uint64_t playback_xruns = 0;
    std::uint64_t capture_timeouts = 0;
    std::uint64_t blocks_processed = 0;
    int last_error = 0;
};

enum class StepResult : std::uint8_t {
    Ok = 0,
    Timeout = 1,
    Retry = 2,
    XrunRecovered = 3,
    FatalError = 4
};

using DspProcessFn = bool (*)(WorkerContext& ctx, void* user_data) noexcept;

class EngineRuntime {
public:
    EngineRuntime(ca::audio::PcmStream* capture_stream,
                  ca::audio::PcmStream* playback_stream,
                  std::int16_t* capture_buf,
                  std::int16_t* playback_buf,
                  std::size_t buf_frames,
                  const EngineRuntimeConfig& config,
                  DspProcessFn process_fn,
                  void* user_data) noexcept;

    EngineRuntime(ca::audio::PcmStream* capture_stream,
                  ca::audio::PcmStream* playback_stream,
                  std::int16_t* capture_buf,
                  std::int32_t* playback_buf_s32,
                  std::size_t buf_frames,
                  const EngineRuntimeConfig& config,
                  DspProcessFn process_fn,
                  void* user_data) noexcept;

    bool prepare_and_start() noexcept;
    StepResult step() noexcept;
    bool run(const std::atomic<bool>& stop_flag) noexcept;

    bool is_fatal() const noexcept { return fatal_; }
    const EngineRuntimeStats& stats() const noexcept { return stats_; }

private:
    bool write_all_s16(const std::int16_t* src, std::size_t frames, bool& xrun_recovered) noexcept;
    bool write_all_s32(const std::int32_t* src, std::size_t frames, bool& xrun_recovered) noexcept;

    ca::audio::PcmStream* capture_stream_ = nullptr;
    ca::audio::PcmStream* playback_stream_ = nullptr;
    std::int16_t* capture_buf_ = nullptr;
    std::int16_t* playback_buf_ = nullptr;
    std::int32_t* playback_buf_s32_ = nullptr;
    std::size_t buf_frames_ = 0;
    EngineRuntimeConfig config_{};
    DspProcessFn process_fn_ = nullptr;
    void* user_data_ = nullptr;

    EngineRuntimeStats stats_{};
    bool fatal_ = false;
    bool pending_discontinuity_ = false;
};

} // namespace ca::engine
