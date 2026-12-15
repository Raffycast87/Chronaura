#include "engine_runtime.hpp"

#include <cerrno>

namespace ca::engine {

namespace {

constexpr bool is_xrun_error(int err) noexcept {
    return err == -EPIPE || err == -ESTRPIPE;
}

} // namespace

EngineRuntime::EngineRuntime(ca::audio::PcmStream* capture_stream,
                             ca::audio::PcmStream* playback_stream,
                             std::int16_t* capture_buf,
                             std::int16_t* playback_buf,
                             std::size_t buf_frames,
                             const EngineRuntimeConfig& config,
                             DspProcessFn process_fn,
                             void* user_data) noexcept
    : capture_stream_(capture_stream),
      playback_stream_(playback_stream),
      capture_buf_(capture_buf),
      playback_buf_(playback_buf),
      buf_frames_(buf_frames),
      config_(config),
      process_fn_(process_fn),
      user_data_(user_data) {}

EngineRuntime::EngineRuntime(ca::audio::PcmStream* capture_stream,
                             ca::audio::PcmStream* playback_stream,
                             std::int16_t* capture_buf,
                             std::int32_t* playback_buf_s32,
                             std::size_t buf_frames,
                             const EngineRuntimeConfig& config,
                             DspProcessFn process_fn,
                             void* user_data) noexcept
    : capture_stream_(capture_stream),
      playback_stream_(playback_stream),
      capture_buf_(capture_buf),
      playback_buf_s32_(playback_buf_s32),
      buf_frames_(buf_frames),
      config_(config),
      process_fn_(process_fn),
      user_data_(user_data) {}

bool EngineRuntime::prepare_and_start() noexcept {
    if (!capture_stream_ || !playback_stream_ || !capture_buf_ || !process_fn_) {
        fatal_ = true;
        stats_.last_error = -EINVAL;
        return false;
    }
    if (config_.period_frames == 0 || config_.channels == 0 || config_.sample_rate == 0 ||
        buf_frames_ < config_.period_frames) {
        fatal_ = true;
        stats_.last_error = -EINVAL;
        return false;
    }
    if (config_.output_mode == OutputMode::DoP256) {
        if (!is_valid_dop256_geometry(config_) || !playback_buf_s32_) {
            fatal_ = true;
            stats_.last_error = -EINVAL;
            return false;
        }
    } else if (!playback_buf_) {
        fatal_ = true;
        stats_.last_error = -EINVAL;
        return false;
    }

    int rc = capture_stream_->prepare();
    if (rc < 0) {
        fatal_ = true;
        stats_.last_error = rc;
        return false;
    }
    rc = capture_stream_->start();
    if (rc < 0) {
        fatal_ = true;
        stats_.last_error = rc;
        return false;
    }

    rc = playback_stream_->prepare();
    if (rc < 0) {
        fatal_ = true;
        stats_.last_error = rc;
        return false;
    }
    rc = playback_stream_->start();
    if (rc < 0) {
        fatal_ = true;
        stats_.last_error = rc;
        return false;
    }

    return true;
}

StepResult EngineRuntime::step() noexcept {
    if (fatal_) {
        return StepResult::FatalError;
    }

    const int w = capture_stream_->wait(config_.wait_timeout_ms);
    if (w == 0) {
        ++stats_.capture_timeouts;
        return StepResult::Timeout;
    }
    if (w < 0) {
        if (w == -EINTR) {
            return StepResult::Retry;
        }
        if (is_xrun_error(w)) {
            ++stats_.capture_xruns;
            stats_.last_error = w;
            if (capture_stream_->recover(w, 1) < 0 || capture_stream_->start() < 0) {
                fatal_ = true;
                return StepResult::FatalError;
            }
            pending_discontinuity_ = true;
            return StepResult::XrunRecovered;
        }
        fatal_ = true;
        stats_.last_error = w;
        return StepResult::FatalError;
    }

    const long n = capture_stream_->read_s16(capture_buf_, config_.period_frames);
    if (n < 0) {
        const int err = static_cast<int>(n);
        if (err == -EAGAIN || err == -EINTR) {
            return StepResult::Retry;
        }
        if (is_xrun_error(err)) {
            ++stats_.capture_xruns;
            stats_.last_error = err;
            if (capture_stream_->recover(err, 1) < 0 || capture_stream_->start() < 0) {
                fatal_ = true;
                return StepResult::FatalError;
            }
            pending_discontinuity_ = true;
            return StepResult::XrunRecovered;
        }
        fatal_ = true;
        stats_.last_error = err;
        return StepResult::FatalError;
    }

    if (n == 0) {
        return StepResult::Retry;
    }

    const std::size_t frames = static_cast<std::size_t>(n);
    if (frames > buf_frames_) {
        fatal_ = true;
        stats_.last_error = -EOVERFLOW;
        return StepResult::FatalError;
    }
    stats_.capture_frames += static_cast<std::uint64_t>(frames);

    WorkerContext ctx{};
    ctx.capture_frames_s16 = capture_buf_;
    if (config_.output_mode == OutputMode::DoP256) {
        ctx.playback_frames_s32 = playback_buf_s32_;
    } else {
        ctx.playback_frames_s16 = playback_buf_;
    }
    ctx.frame_count = frames;
    ctx.channels = config_.channels;
    ctx.sample_rate = config_.sample_rate;
    ctx.state = pending_discontinuity_ ? BlockState::Discontinuity : BlockState::Ok;
    ctx.backend_errno = 0;
    pending_discontinuity_ = false;

    if (!process_fn_(ctx, user_data_)) {
        fatal_ = true;
        stats_.last_error = (ctx.backend_errno != 0) ? ctx.backend_errno : -EIO;
        return StepResult::FatalError;
    }

    bool xrun_recovered = false;
    const bool write_ok = (config_.output_mode == OutputMode::DoP256)
                              ? write_all_s32(playback_buf_s32_, frames, xrun_recovered)
                              : write_all_s16(playback_buf_, frames, xrun_recovered);
    if (!write_ok) {
        return xrun_recovered ? StepResult::XrunRecovered : StepResult::FatalError;
    }

    ++stats_.blocks_processed;
    return StepResult::Ok;
}

bool EngineRuntime::write_all_s16(const std::int16_t* src,
                                  std::size_t frames,
                                  bool& xrun_recovered) noexcept {
    xrun_recovered = false;
    unsigned no_progress = 0U;
    const std::int16_t* p = src;
    std::size_t remaining = frames;

    while (remaining > 0U && !fatal_) {
        const long r = playback_stream_->write_frames(p, static_cast<std::uint64_t>(remaining));
        if (r > 0) {
            const std::size_t written = static_cast<std::size_t>(r);
            p += written * config_.channels;
            remaining -= written;
            stats_.playback_frames += static_cast<std::uint64_t>(written);
            no_progress = 0U;
            continue;
        }
        if (r == 0 || r == -EAGAIN) {
            const int ready = playback_stream_->wait(50);
            if (ready < 0 && ready != -EINTR) {
                fatal_ = true;
                stats_.last_error = ready;
                return false;
            }
            if (++no_progress >= config_.max_no_progress_waits) {
                fatal_ = true;
                stats_.last_error = -ETIMEDOUT;
                return false;
            }
            continue;
        }
        const int err = static_cast<int>(r);
        if (err == -EINTR) {
            continue;
        }
        if (is_xrun_error(err)) {
            ++stats_.playback_xruns;
            stats_.last_error = err;
            if (playback_stream_->recover(err, 1) < 0) {
                fatal_ = true;
                return false;
            }
            pending_discontinuity_ = true;
            xrun_recovered = true;
            return false;
        }
        fatal_ = true;
        stats_.last_error = err;
        return false;
    }

    return !fatal_;
}

bool EngineRuntime::write_all_s32(const std::int32_t* src,
                                  std::size_t frames,
                                  bool& xrun_recovered) noexcept {
    xrun_recovered = false;
    unsigned no_progress = 0U;
    const std::int32_t* p = src;
    std::size_t remaining = frames;

    while (remaining > 0U && !fatal_) {
        const long r = playback_stream_->write_frames(p, static_cast<std::uint64_t>(remaining));
        if (r > 0) {
            const std::size_t written = static_cast<std::size_t>(r);
            p += written * config_.channels;
            remaining -= written;
            stats_.playback_frames += static_cast<std::uint64_t>(written);
            no_progress = 0U;
            continue;
        }
        if (r == 0 || r == -EAGAIN) {
            const int ready = playback_stream_->wait(50);
            if (ready < 0 && ready != -EINTR) {
                fatal_ = true;
                stats_.last_error = ready;
                return false;
            }
            if (++no_progress >= config_.max_no_progress_waits) {
                fatal_ = true;
                stats_.last_error = -ETIMEDOUT;
                return false;
            }
            continue;
        }
        const int err = static_cast<int>(r);
        if (err == -EINTR) {
            continue;
        }
        if (is_xrun_error(err)) {
            ++stats_.playback_xruns;
            stats_.last_error = err;
            if (playback_stream_->recover(err, 1) < 0) {
                fatal_ = true;
                return false;
            }
            // In DoP256 mode, XRUN invalidates DAC marker phase: discard block and signal discontinuity.
            pending_discontinuity_ = true;
            xrun_recovered = true;
            return false;
        }
        fatal_ = true;
        stats_.last_error = err;
        return false;
    }

    return !fatal_;
}

bool EngineRuntime::run(const std::atomic<bool>& stop_flag) noexcept {
    if (!prepare_and_start()) {
        return false;
    }
    while (!stop_flag.load(std::memory_order_acquire) && !fatal_) {
        const StepResult res = step();
        if (res == StepResult::FatalError) {
            return false;
        }
    }
    return !fatal_;
}

} // namespace ca::engine
