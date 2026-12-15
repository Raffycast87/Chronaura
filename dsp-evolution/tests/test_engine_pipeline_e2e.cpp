// End-to-end C++17 test for ca::engine::EngineRuntime using an in-memory
// FakePcmStream (no real hardware or OS audio drivers required).
#include "audio_backend.hpp"
#include "engine_context.hpp"
#include "engine_runtime.hpp"

#include <atomic>
#include <cerrno>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <vector>

namespace {

#define CHECK(cond)                                                                                \
    do {                                                                                           \
        if (!(cond)) {                                                                             \
            std::fprintf(stderr, "CHECK failed at %s:%d: %s\n", __FILE__, __LINE__, #cond);       \
            return false;                                                                          \
        }                                                                                          \
    } while (false)

class FakePcmStream final : public ca::audio::PcmStream {
public:
    explicit FakePcmStream(ca::audio::Direction dir, std::size_t channels)
        : dir_(dir), channels_(channels) {}

    int prepare() noexcept override {
        ++prepare_calls;
        return prepare_return_value;
    }

    int start() noexcept override {
        ++start_calls;
        return start_return_value;
    }

    int wait(int /*timeout_ms*/) noexcept override {
        ++wait_calls;
        return 1; // Ready
    }

    long read_s16(std::int16_t* dst, std::uint64_t frames) noexcept override {
        ++read_calls;
        if (next_read_error != 0) {
            const int err = next_read_error;
            next_read_error = 0;
            return static_cast<long>(err);
        }
        if (dir_ != ca::audio::Direction::Capture || dst == nullptr) {
            return -EINVAL;
        }
        const std::size_t total_samples = static_cast<std::size_t>(frames) * channels_;
        for (std::size_t i = 0; i < total_samples; ++i) {
            dst[i] = static_cast<std::int16_t>((sample_cursor_ + i) % 1000U + 10U);
        }
        sample_cursor_ += total_samples;
        return static_cast<long>(frames);
    }

    long write_frames(const void* src, std::uint64_t frames) noexcept override {
        ++write_calls;
        if (next_write_error != 0) {
            const int err = next_write_error;
            next_write_error = 0;
            return static_cast<long>(err);
        }
        if (dir_ != ca::audio::Direction::Playback || src == nullptr) {
            return -EINVAL;
        }
        const auto* samples = static_cast<const std::int16_t*>(src);
        const std::size_t total_samples = static_cast<std::size_t>(frames) * channels_;
        recorded_samples.insert(recorded_samples.end(), samples, samples + total_samples);
        return static_cast<long>(frames);
    }

    int recover(int error, int silent) noexcept override {
        ++recover_calls;
        last_recover_error = error;
        last_recover_silent = silent;
        return recover_return_value;
    }

    int state() const noexcept override { return 3; }
    const char* state_name(int /*state*/) const noexcept override { return "RUNNING"; }
    int delay(long& frames) noexcept override {
        frames = 0;
        return 0;
    }

    int drain() noexcept override {
        ++drain_calls;
        return 0;
    }

    int prepare_calls = 0;
    int start_calls = 0;
    int wait_calls = 0;
    int read_calls = 0;
    int write_calls = 0;
    int recover_calls = 0;
    int drain_calls = 0;

    int prepare_return_value = 0;
    int start_return_value = 0;
    int next_read_error = 0;
    int next_write_error = 0;
    int recover_return_value = 0;
    int last_recover_error = 0;
    int last_recover_silent = 0;

    std::vector<std::int16_t> recorded_samples;

private:
    ca::audio::Direction dir_;
    std::size_t channels_;
    std::size_t sample_cursor_ = 0;
};

struct DspTestState {
    std::uint64_t calls = 0;
    std::uint64_t discontinuity_count = 0;
    std::atomic<bool>* stop_flag = nullptr;
    std::uint64_t stop_after_calls = 0;
};

bool test_dsp_process(ca::engine::WorkerContext& ctx, void* user_data) noexcept {
    auto* state = static_cast<DspTestState*>(user_data);
    if (state == nullptr || ctx.input_s16 == nullptr || ctx.output_s16 == nullptr) {
        return false;
    }
    ++state->calls;
    if (ctx.state == ca::engine::BlockState::Discontinuity) {
        ++state->discontinuity_count;
    }
    const std::size_t total_samples = ctx.frame_count * ctx.channels;
    for (std::size_t i = 0; i < total_samples; ++i) {
        ctx.output_s16[i] = static_cast<std::int16_t>(ctx.input_s16[i] * 2);
    }
    if (state->stop_flag != nullptr && state->stop_after_calls > 0 &&
        state->calls >= state->stop_after_calls) {
        state->stop_flag->store(true);
    }
    return true;
}

bool test_normal_capture_dsp_playback() {
    constexpr std::size_t kFrames = 64;
    constexpr std::size_t kChannels = 2;
    FakePcmStream capture(ca::audio::Direction::Capture, kChannels);
    FakePcmStream playback(ca::audio::Direction::Playback, kChannels);
    std::vector<std::int16_t> cap_buf(kFrames * kChannels, 0);
    std::vector<std::int16_t> pb_buf(kFrames * kChannels, 0);

    ca::engine::EngineRuntimeConfig cfg{};
    cfg.period_frames = kFrames;
    cfg.channels = kChannels;
    cfg.sample_rate = 48000;

    DspTestState dsp_state{};
    ca::engine::EngineRuntime runtime(&capture, &playback, cap_buf.data(), pb_buf.data(),
                                      kFrames, cfg, &test_dsp_process, &dsp_state);

    CHECK(runtime.prepare_and_start());
    CHECK(capture.prepare_calls == 1);
    CHECK(capture.start_calls == 1);
    CHECK(playback.prepare_calls == 1);
    CHECK(playback.start_calls == 1);

    for (int i = 0; i < 4; ++i) {
        CHECK(runtime.step() == ca::engine::StepResult::Ok);
    }

    const auto& stats = runtime.stats();
    CHECK(stats.blocks_processed == 4);
    CHECK(stats.capture_frames == 4U * kFrames);
    CHECK(stats.playback_frames == 4U * kFrames);
    CHECK(dsp_state.calls == 4);
    CHECK(dsp_state.discontinuity_count == 0);
    CHECK(playback.recorded_samples.size() == 4U * kFrames * kChannels);

    for (std::size_t i = 0; i < playback.recorded_samples.size(); ++i) {
        const auto expected = static_cast<std::int16_t>(((i % 1000U) + 10U) * 2U);
        CHECK(playback.recorded_samples[i] == expected);
    }

    CHECK(playback.drain() == 0);
    CHECK(playback.drain_calls == 1);
    return true;
}

bool test_capture_xrun_recovery_and_discontinuity() {
    constexpr std::size_t kFrames = 64;
    constexpr std::size_t kChannels = 2;
    FakePcmStream capture(ca::audio::Direction::Capture, kChannels);
    FakePcmStream playback(ca::audio::Direction::Playback, kChannels);
    std::vector<std::int16_t> cap_buf(kFrames * kChannels, 0);
    std::vector<std::int16_t> pb_buf(kFrames * kChannels, 0);

    ca::engine::EngineRuntimeConfig cfg{};
    cfg.period_frames = kFrames;
    cfg.channels = kChannels;
    cfg.sample_rate = 48000;

    DspTestState dsp_state{};
    ca::engine::EngineRuntime runtime(&capture, &playback, cap_buf.data(), pb_buf.data(),
                                      kFrames, cfg, &test_dsp_process, &dsp_state);
    CHECK(runtime.prepare_and_start());

    capture.next_read_error = -EPIPE;
    CHECK(runtime.step() == ca::engine::StepResult::XrunRecovered);
    CHECK(capture.recover_calls == 1);
    CHECK(capture.last_recover_error == -EPIPE);
    CHECK(runtime.stats().capture_xruns == 1);

    CHECK(runtime.step() == ca::engine::StepResult::Ok);
    CHECK(dsp_state.discontinuity_count == 1);
    return true;
}

bool test_playback_xrun_recovery_and_discontinuity() {
    constexpr std::size_t kFrames = 64;
    constexpr std::size_t kChannels = 2;
    FakePcmStream capture(ca::audio::Direction::Capture, kChannels);
    FakePcmStream playback(ca::audio::Direction::Playback, kChannels);
    std::vector<std::int16_t> cap_buf(kFrames * kChannels, 0);
    std::vector<std::int16_t> pb_buf(kFrames * kChannels, 0);

    ca::engine::EngineRuntimeConfig cfg{};
    cfg.period_frames = kFrames;
    cfg.channels = kChannels;
    cfg.sample_rate = 48000;

    DspTestState dsp_state{};
    ca::engine::EngineRuntime runtime(&capture, &playback, cap_buf.data(), pb_buf.data(),
                                      kFrames, cfg, &test_dsp_process, &dsp_state);
    CHECK(runtime.prepare_and_start());

    playback.next_write_error = -EPIPE;
    CHECK(runtime.step() == ca::engine::StepResult::XrunRecovered);
    CHECK(playback.recover_calls == 1);
    CHECK(playback.last_recover_error == -EPIPE);
    CHECK(runtime.stats().playback_xruns == 1);

    CHECK(runtime.step() == ca::engine::StepResult::Ok);
    CHECK(dsp_state.discontinuity_count == 1);
    return true;
}

bool test_fail_closed_on_recover_failure() {
    constexpr std::size_t kFrames = 64;
    constexpr std::size_t kChannels = 2;
    FakePcmStream capture(ca::audio::Direction::Capture, kChannels);
    FakePcmStream playback(ca::audio::Direction::Playback, kChannels);
    std::vector<std::int16_t> cap_buf(kFrames * kChannels, 0);
    std::vector<std::int16_t> pb_buf(kFrames * kChannels, 0);

    ca::engine::EngineRuntimeConfig cfg{};
    cfg.period_frames = kFrames;
    cfg.channels = kChannels;
    cfg.sample_rate = 48000;

    DspTestState dsp_state{};
    ca::engine::EngineRuntime runtime(&capture, &playback, cap_buf.data(), pb_buf.data(),
                                      kFrames, cfg, &test_dsp_process, &dsp_state);
    CHECK(runtime.prepare_and_start());

    capture.next_read_error = -EPIPE;
    capture.recover_return_value = -EIO;
    CHECK(runtime.step() == ca::engine::StepResult::FatalError);
    CHECK(runtime.is_fatal());
    CHECK(capture.recover_calls == 1);
    return true;
}

bool test_clean_run_and_stop() {
    constexpr std::size_t kFrames = 64;
    constexpr std::size_t kChannels = 2;
    FakePcmStream capture(ca::audio::Direction::Capture, kChannels);
    FakePcmStream playback(ca::audio::Direction::Playback, kChannels);
    std::vector<std::int16_t> cap_buf(kFrames * kChannels, 0);
    std::vector<std::int16_t> pb_buf(kFrames * kChannels, 0);

    ca::engine::EngineRuntimeConfig cfg{};
    cfg.period_frames = kFrames;
    cfg.channels = kChannels;
    cfg.sample_rate = 48000;

    std::atomic<bool> stop_flag{false};
    DspTestState dsp_state{};
    dsp_state.stop_flag = &stop_flag;
    dsp_state.stop_after_calls = 3;

    ca::engine::EngineRuntime runtime(&capture, &playback, cap_buf.data(), pb_buf.data(),
                                      kFrames, cfg, &test_dsp_process, &dsp_state);
    CHECK(runtime.prepare_and_start());
    CHECK(runtime.run(stop_flag));
    CHECK(!runtime.is_fatal());
    CHECK(runtime.stats().blocks_processed == 3);
    CHECK(playback.drain() == 0);
    return true;
}

} // namespace

int main() {
    if (!test_normal_capture_dsp_playback()) return 1;
    if (!test_capture_xrun_recovery_and_discontinuity()) return 1;
    if (!test_playback_xrun_recovery_and_discontinuity()) return 1;
    if (!test_fail_closed_on_recover_failure()) return 1;
    if (!test_clean_run_and_stop()) return 1;
    std::printf("test_engine_pipeline_e2e: ALL PASS\n");
    return 0;
}
