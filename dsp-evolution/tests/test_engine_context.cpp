#include "../src/engine_context.hpp"

#include <array>
#include <cstdint>
#include <cstdio>
#include <type_traits>

namespace {

using ca::engine::BlockState;
using ca::engine::WorkerContext;

static_assert(std::is_trivially_copyable_v<WorkerContext>,
              "WorkerContext must remain trivially copyable for RT handoff");
static_assert(std::is_standard_layout_v<WorkerContext>,
              "WorkerContext must keep standard layout");
static_assert(std::is_nothrow_default_constructible_v<WorkerContext>,
              "WorkerContext default construction must be noexcept");
static_assert(noexcept(WorkerContext{}.is_valid()),
              "WorkerContext::is_valid must be noexcept");
static_assert(noexcept(WorkerContext{}.is_ok()),
              "WorkerContext::is_ok must be noexcept");
static_assert(noexcept(WorkerContext{}.has_discontinuity()),
              "WorkerContext::has_discontinuity must be noexcept");

bool check(bool condition, const char* message) {
    if (!condition) std::fprintf(stderr, "FAIL %s\n", message);
    return condition;
}

bool test_default_state_is_invalid_and_clean() {
    WorkerContext ctx{};
    return check(!ctx.is_valid(), "default WorkerContext must be invalid") &&
           check(!ctx.has_capture_buffer(), "default has no capture buffer") &&
           check(!ctx.has_playback_buffer(), "default has no playback buffer") &&
           check(ctx.is_ok(), "default state is Ok and errno 0") &&
           check(!ctx.has_discontinuity(), "default has no discontinuity") &&
           check(ctx.frame_count == 0, "default frame_count is 0") &&
           check(ctx.channels == 2, "default channels is 2") &&
           check(ctx.sample_rate == 0, "default sample_rate is 0");
}

bool test_non_owning_f64_buffer_contract() {
    std::array<double, 512> capture{};
    std::array<double, 512> playback{};
    capture[0] = 0.25;
    capture[1] = -0.25;

    WorkerContext ctx{};
    ctx.capture_frames_f64 = capture.data();
    ctx.playback_frames_f64 = playback.data();
    ctx.frame_count = 256;
    ctx.channels = 2;
    ctx.sample_rate = 44100;
    ctx.monotonic_timestamp_ns = 123456789ULL;

    if (!check(ctx.is_valid(), "f64 WorkerContext is valid") ||
        !check(ctx.is_ok(), "f64 WorkerContext is ok")) {
        return false;
    }

    // Verify non-owning pointer view mutates caller-owned storage directly.
    ctx.playback_frames_f64[0] = ctx.capture_frames_f64[0] * 0.5;
    ctx.playback_frames_f64[1] = ctx.capture_frames_f64[1] * 0.5;

    return check(playback[0] == 0.125 && playback[1] == -0.125,
                 "non-owning f64 view writes directly to caller buffer");
}

bool test_mixed_s16_to_s32_and_f32_contracts() {
    std::array<std::int16_t, 64> cap_s16{};
    std::array<std::int32_t, 64> play_s32{};
    std::array<float, 64> cap_f32{};
    std::array<float, 64> play_f32{};

    WorkerContext s16_to_s32{};
    s16_to_s32.capture_frames_s16 = cap_s16.data();
    s16_to_s32.playback_frames_s32 = play_s32.data();
    s16_to_s32.frame_count = 32;
    s16_to_s32.channels = 2;
    s16_to_s32.sample_rate = 96000;

    WorkerContext f32_ctx{};
    f32_ctx.capture_frames_f32 = cap_f32.data();
    f32_ctx.playback_frames_f32 = play_f32.data();
    f32_ctx.frame_count = 32;
    f32_ctx.channels = 2;
    f32_ctx.sample_rate = 48000;

    return check(s16_to_s32.is_valid(), "mixed s16->s32 WorkerContext is valid") &&
           check(f32_ctx.is_valid(), "f32 WorkerContext is valid");
}

bool test_invalid_dimensions_and_missing_buffers() {
    std::array<double, 16> buf{};

    WorkerContext missing_play{};
    missing_play.capture_frames_f64 = buf.data();
    missing_play.frame_count = 8;
    missing_play.sample_rate = 44100;

    WorkerContext zero_frames{};
    zero_frames.capture_frames_f64 = buf.data();
    zero_frames.playback_frames_f64 = buf.data();
    zero_frames.frame_count = 0;
    zero_frames.sample_rate = 44100;

    WorkerContext zero_channels = zero_frames;
    zero_channels.frame_count = 8;
    zero_channels.channels = 0;

    WorkerContext zero_rate = zero_frames;
    zero_rate.frame_count = 8;
    zero_rate.sample_rate = 0;

    return check(!missing_play.is_valid(), "missing playback buffer rejected") &&
           check(!zero_frames.is_valid(), "zero frame_count rejected") &&
           check(!zero_channels.is_valid(), "zero channels rejected") &&
           check(!zero_rate.is_valid(), "zero sample_rate rejected");
}

bool test_xrun_discontinuity_and_error_states() {
    std::array<std::int32_t, 16> cap{};
    std::array<std::int32_t, 16> play{};

    WorkerContext ctx{};
    ctx.capture_frames_s32 = cap.data();
    ctx.playback_frames_s32 = play.data();
    ctx.frame_count = 8;
    ctx.sample_rate = 192000;
    ctx.state = BlockState::XrunDetected;
    ctx.backend_errno = -32;

    if (!check(ctx.is_valid(), "xrun block retains valid descriptor") ||
        !check(ctx.has_discontinuity(), "xrun signals discontinuity") ||
        !check(!ctx.is_ok(), "xrun block is not ok")) {
        return false;
    }

    ctx.state = BlockState::Discontinuity;
    if (!check(ctx.has_discontinuity(), "discontinuity state detected")) {
        return false;
    }

    ctx.state = BlockState::Error;
    return check(!ctx.has_discontinuity(), "error state is distinct from discontinuity") &&
           check(!ctx.is_ok(), "error state is not ok");
}

} // namespace

int main() {
    const bool ok =
        test_default_state_is_invalid_and_clean() &&
        test_non_owning_f64_buffer_contract() &&
        test_mixed_s16_to_s32_and_f32_contracts() &&
        test_invalid_dimensions_and_missing_buffers() &&
        test_xrun_discontinuity_and_error_states();
    if (ok) {
        std::puts("PASS WorkerContext contract: 5 cases");
    }
    return ok ? 0 : 1;
}
