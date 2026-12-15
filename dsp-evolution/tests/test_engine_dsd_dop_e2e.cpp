// End-to-end C++17 offline test for ChronAura DSD/DoP256 pipeline:
// Capture S16_LE -> EngineRuntime (OutputMode::DoP256) -> DsdDopRealtimeAdapter
// -> DoP256PackerS32 -> Playback S32_LE using FakePcmStream (no real hardware).
#include "audio_backend.hpp"
#include "dsd_dop_realtime.hpp"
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

class FakeDopPcmStream final : public ca::audio::PcmStream {
public:
    explicit FakeDopPcmStream(ca::audio::Direction dir, std::size_t channels)
        : dir_(dir), channels_(channels) {}

    int prepare() noexcept override {
        ++prepare_calls;
        return 0;
    }

    int start() noexcept override {
        ++start_calls;
        return 0;
    }

    int wait(int /*timeout_ms*/) noexcept override {
        ++wait_calls;
        return 1;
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
            dst[i] = static_cast<std::int16_t>(((sample_cursor_ + i) % 512U) - 256);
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
        const auto* samples = static_cast<const std::int32_t*>(src);
        const std::size_t total_samples = static_cast<std::size_t>(frames) * channels_;
        recorded_s32.insert(recorded_s32.end(), samples, samples + total_samples);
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

    int next_read_error = 0;
    int next_write_error = 0;
    int recover_return_value = 0;
    int last_recover_error = 0;
    int last_recover_silent = 0;

    std::vector<std::int32_t> recorded_s32;

private:
    ca::audio::Direction dir_;
    std::size_t channels_;
    std::size_t sample_cursor_ = 0;
};

bool verify_alternating_dop_markers(const std::vector<std::int32_t>& samples,
                                    std::size_t start_frame,
                                    std::size_t frame_count,
                                    std::uint8_t expected_first_marker) {
    std::uint8_t expected = expected_first_marker;
    for (std::size_t f = 0; f < frame_count; ++f) {
        const std::size_t idx = (start_frame + f) * 2U;
        CHECK(idx + 1U < samples.size());
        const auto word_l = static_cast<std::uint32_t>(samples[idx]);
        const auto word_r = static_cast<std::uint32_t>(samples[idx + 1U]);
        const auto marker_l = static_cast<std::uint8_t>((word_l >> 16U) & 0xFFU);
        const auto marker_r = static_cast<std::uint8_t>((word_r >> 16U) & 0xFFU);
        CHECK(marker_l == expected);
        CHECK(marker_r == expected);
        expected = (expected == ca::engine::DoP256PackerS32::kMarkerA)
                       ? ca::engine::DoP256PackerS32::kMarkerB
                       : ca::engine::DoP256PackerS32::kMarkerA;
    }
    return true;
}

bool test_dop256_pipeline_for_rate(std::uint64_t fir_output_rate) {
    constexpr std::size_t kFrames = 32;
    constexpr std::size_t kChannels = 2;
    const std::size_t dop_frames_per_block =
        (fir_output_rate == 352800ULL) ? (kFrames * 2U) : kFrames;

    FakeDopPcmStream capture(ca::audio::Direction::Capture, kChannels);
    FakeDopPcmStream playback(ca::audio::Direction::Playback, kChannels);
    std::vector<std::int16_t> cap_buf(kFrames * kChannels, 0);
    std::vector<std::int32_t> pb_buf(dop_frames_per_block * kChannels, 0);

    ca::engine::EngineRuntimeConfig cfg{};
    cfg.period_frames = kFrames;
    cfg.channels = kChannels;
    cfg.sample_rate = 352800ULL;
    cfg.fir_output_rate = fir_output_rate;
    cfg.output_mode = ca::engine::OutputMode::DoP256;

    ca::engine::DsdDopRealtimeAdapter adapter(fir_output_rate, "ca.ref.05");
    CHECK(adapter.valid());

    ca::engine::EngineRuntime runtime(&capture,
                                      &playback,
                                      cap_buf.data(),
                                      pb_buf.data(),
                                      dop_frames_per_block,
                                      cfg,
                                      &ca::engine::dsd_dop_process_fn,
                                      &adapter);

    CHECK(runtime.prepare_and_start());
    CHECK(runtime.step() == ca::engine::StepResult::Ok);
    CHECK(runtime.step() == ca::engine::StepResult::Ok);

    const std::size_t expected_total_dop_frames = dop_frames_per_block * 2U;
    CHECK(playback.recorded_s32.size() == expected_total_dop_frames * kChannels);
    CHECK(verify_alternating_dop_markers(playback.recorded_s32,
                                         0U,
                                         expected_total_dop_frames,
                                         ca::engine::DoP256PackerS32::kMarkerA));
    return true;
}

bool test_fail_closed_invalid_geometry() {
    constexpr std::size_t kFrames = 32;
    constexpr std::size_t kChannels = 2;

    FakeDopPcmStream capture(ca::audio::Direction::Capture, kChannels);
    FakeDopPcmStream playback(ca::audio::Direction::Playback, kChannels);
    std::vector<std::int16_t> cap_buf(kFrames * kChannels, 0);
    std::vector<std::int32_t> pb_buf(kFrames * 2U * kChannels, 0);
    ca::engine::DsdDopRealtimeAdapter adapter(352800ULL, "ca.ref.05");
    CHECK(adapter.valid());

    // Invalid sample_rate for DoP256 (must be 352800).
    {
        ca::engine::EngineRuntimeConfig cfg{};
        cfg.period_frames = kFrames;
        cfg.channels = 2U;
        cfg.sample_rate = 48000ULL;
        cfg.fir_output_rate = 352800ULL;
        cfg.output_mode = ca::engine::OutputMode::DoP256;

        ca::engine::EngineRuntime runtime(&capture,
                                          &playback,
                                          cap_buf.data(),
                                          pb_buf.data(),
                                          kFrames * 2U,
                                          cfg,
                                          &ca::engine::dsd_dop_process_fn,
                                          &adapter);
        CHECK(!runtime.prepare_and_start());
    }

    // Invalid channels != 2 for DoP256.
    {
        ca::engine::EngineRuntimeConfig cfg{};
        cfg.period_frames = kFrames;
        cfg.channels = 1U;
        cfg.sample_rate = 352800ULL;
        cfg.fir_output_rate = 352800ULL;
        cfg.output_mode = ca::engine::OutputMode::DoP256;

        ca::engine::EngineRuntime runtime(&capture,
                                          &playback,
                                          cap_buf.data(),
                                          pb_buf.data(),
                                          kFrames * 2U,
                                          cfg,
                                          &ca::engine::dsd_dop_process_fn,
                                          &adapter);
        CHECK(!runtime.prepare_and_start());
    }

    return true;
}

bool test_xrun_resets_dop_phase_and_clean_stop() {
    constexpr std::size_t kFrames = 16;
    constexpr std::size_t kChannels = 2;
    constexpr std::size_t kDopFramesPerBlock = kFrames * 2U; // 352.8 kHz -> 32x -> 2 DoP frames/sample

    FakeDopPcmStream capture(ca::audio::Direction::Capture, kChannels);
    FakeDopPcmStream playback(ca::audio::Direction::Playback, kChannels);
    std::vector<std::int16_t> cap_buf(kFrames * kChannels, 0);
    std::vector<std::int32_t> pb_buf(kDopFramesPerBlock * kChannels, 0);

    ca::engine::EngineRuntimeConfig cfg{};
    cfg.period_frames = kFrames;
    cfg.channels = kChannels;
    cfg.sample_rate = 352800ULL;
    cfg.fir_output_rate = 352800ULL;
    cfg.output_mode = ca::engine::OutputMode::DoP256;

    ca::engine::DsdDopRealtimeAdapter adapter(352800ULL, "ca.ref.05");
    CHECK(adapter.valid());

    ca::engine::EngineRuntime runtime(&capture,
                                      &playback,
                                      cap_buf.data(),
                                      pb_buf.data(),
                                      kDopFramesPerBlock,
                                      cfg,
                                      &ca::engine::dsd_dop_process_fn,
                                      &adapter);
    CHECK(runtime.prepare_and_start());

    // Block 1: normal.
    CHECK(runtime.step() == ca::engine::StepResult::Ok);
    CHECK(playback.recorded_s32.size() == kDopFramesPerBlock * kChannels);

    // Inject XRUN (-EPIPE) on capture for Block 2.
    capture.next_read_error = -EPIPE;
    CHECK(runtime.step() == ca::engine::StepResult::XrunRecovered);
    CHECK(capture.recover_calls == 1);
    CHECK(capture.last_recover_error == -EPIPE);

    // Block 3: after XRUN recovery, DoP256 phase must reset deterministically to 0x05.
    const std::size_t frames_before = playback.recorded_s32.size() / kChannels;
    CHECK(runtime.step() == ca::engine::StepResult::Ok);
    CHECK(playback.recorded_s32.size() == (frames_before + kDopFramesPerBlock) * kChannels);
    CHECK(verify_alternating_dop_markers(playback.recorded_s32,
                                         frames_before,
                                         kDopFramesPerBlock,
                                         ca::engine::DoP256PackerS32::kMarkerA));

    // Clean stop via run(stop_flag) + drain().
    std::atomic<bool> stop_flag{true};
    CHECK(runtime.run(stop_flag));
    CHECK(capture.drain_calls >= 1);
    CHECK(playback.drain_calls >= 1);
    CHECK(!runtime.is_fatal());

    return true;
}

} // namespace

int main() {
    if (!test_dop256_pipeline_for_rate(352800ULL)) {
        return 1;
    }
    if (!test_dop256_pipeline_for_rate(705600ULL)) {
        return 1;
    }
    if (!test_fail_closed_invalid_geometry()) {
        return 1;
    }
    if (!test_xrun_resets_dop_phase_and_clean_stop()) {
        return 1;
    }
    std::printf("test_engine_dsd_dop_e2e: ALL TESTS PASSED\n");
    return 0;
}
