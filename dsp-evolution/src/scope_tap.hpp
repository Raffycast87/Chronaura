#pragma once

#include <array>
#include <atomic>
#include <cstddef>
#include <cstdint>

namespace ca {

// Runtime PCM scope snapshot. Samples are copied as signed integer words exactly
// as they exist at the tap point; format/rate metadata are never inferred.
// DOP256 is a transport marker, not a PCM waveform, and therefore has no samples;
// the PCM feeding the modulator is copied (S32 words) into the otherwise unused
// output slot and published as modulator_input.samples_interleaved (TST-100).
static constexpr std::size_t SCOPE_INPUT_MAX_FRAMES = 256;
static constexpr std::size_t SCOPE_OUTPUT_MAX_FRAMES = 4096; // Dsp::B_MAX * 16

enum ScopeFormat : std::uint32_t {
    SCOPE_FORMAT_NONE = 0,
    SCOPE_FORMAT_S16_LE = 1,
    SCOPE_FORMAT_S32_LE = 2,
    SCOPE_FORMAT_DOP256 = 3,
    SCOPE_FORMAT_S24_3LE = 4
};

struct ScopeFrame {
    std::uint64_t sequence = 0;
    std::uint64_t input_frame_index = 0;
    std::uint64_t output_frame_index = 0; // PCM output index, or pre-write DoP transport frame index
    std::uint64_t modulator_input_frame_index = 0;
    std::uint32_t input_rate = 0;
    std::uint32_t output_rate = 0;
    std::uint32_t input_frames = 0;
    std::uint32_t output_frames = 0; // zero for DoP: bitstream is deliberately not misrepresented as PCM
    std::uint32_t modulator_input_rate = 0;
    std::uint32_t modulator_input_frames = 0;
    std::uint32_t modulator_input_copied_frames = 0; // PCM pre-modulatore copiati in output[] (solo DoP256)
    double filter_delay_ms = 0.0; // ritardo di gruppo del FIR attivo, per l'allineamento temporale GUI
    std::uint32_t output_format = SCOPE_FORMAT_NONE;
    std::uint32_t output_valid_bits = 0;
    std::uint32_t output_container_bits = 0;
    std::uint32_t oversampling = 1;
    std::array<std::int32_t, SCOPE_INPUT_MAX_FRAMES * 2> input{};
    std::array<std::int32_t, SCOPE_OUTPUT_MAX_FRAMES * 2> output{};
};

// Single-producer / single-consumer bounded queue. The audio thread only reserves
// a slot, fills it, and publishes it. It never waits for the consumer and never
// allocates. The control/analyzer thread releases consumed slots.
template <std::size_t Slots>
class SpscScopeQueue {
    static_assert(Slots >= 2, "SPSC queue needs at least two slots");
public:
    ScopeFrame* producer_acquire() noexcept {
        const std::uint32_t w = write_index_;
        const std::uint32_t r = read_published_.load(std::memory_order_acquire);
        if (static_cast<std::uint32_t>(w - r) >= Slots) {
            dropped_.fetch_add(1, std::memory_order_relaxed);
            return nullptr;
        }
        return &slots_[w % Slots];
    }

    void producer_publish() noexcept {
        ++write_index_;
        write_published_.store(write_index_, std::memory_order_release);
    }

    const ScopeFrame* consumer_acquire() const noexcept {
        const std::uint32_t r = read_index_;
        const std::uint32_t w = write_published_.load(std::memory_order_acquire);
        if (r == w) return nullptr;
        return &slots_[r % Slots];
    }

    void consumer_release() noexcept {
        ++read_index_;
        read_published_.store(read_index_, std::memory_order_release);
    }

    std::uint64_t dropped() const noexcept { return dropped_.load(std::memory_order_relaxed); }
    std::uint32_t pending() const noexcept {
        const auto w = write_published_.load(std::memory_order_acquire);
        const auto r = read_published_.load(std::memory_order_acquire);
        return static_cast<std::uint32_t>(w - r);
    }

private:
    std::array<ScopeFrame, Slots> slots_{};
    alignas(64) std::atomic<std::uint32_t> write_published_{0};
    alignas(64) std::atomic<std::uint32_t> read_published_{0};
    alignas(64) std::uint64_t write_index_ = 0;
    alignas(64) std::uint64_t read_index_ = 0;
    alignas(64) std::atomic<std::uint64_t> dropped_{0};
};

} // namespace ca
