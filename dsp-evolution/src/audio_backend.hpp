// ChronAura audio backend contract. The DSP engine depends only on this API;
// concrete transports (ALSA today, PipeWire/JACK later) live behind adapters.
#pragma once
#include <cstddef>
#include <cstdint>
#include <memory>
#include <string>
#if defined(_WIN32)
#include <cerrno>
// Keep the backend's negative-errno contract portable across MSVC/UCRT.
#ifndef ENODEV
#define ENODEV 19
#endif
#ifndef ESTRPIPE
#define ESTRPIPE 86
#endif
#ifndef EPIPE
#define EPIPE 32
#endif
#ifndef EAGAIN
#define EAGAIN 11
#endif
#ifndef EBUSY
#define EBUSY 16
#endif
#ifndef EINVAL
#define EINVAL 22
#endif
#ifndef EIO
#define EIO 5
#endif
#ifndef EINTR
#define EINTR 4
#endif
#ifndef EOVERFLOW
#define EOVERFLOW 75
#endif
#ifndef ETIMEDOUT
#define ETIMEDOUT 110
#endif
#endif

namespace ca::audio {

enum class Direction { Capture, Playback };
enum class SampleFormat { S16_LE, S24_3LE, S32_LE };
enum class AccessMode { Shared, Exclusive };

inline unsigned sample_format_container_bits(SampleFormat format) noexcept {
    switch (format) {
    case SampleFormat::S16_LE: return 16;
    case SampleFormat::S24_3LE: return 24;
    case SampleFormat::S32_LE: return 32;
    }
    return 0;
}

inline std::size_t sample_format_bytes(SampleFormat format) noexcept {
    return sample_format_container_bits(format) / 8U;
}

inline bool valid_pcm_precision(unsigned valid_bits, SampleFormat format) noexcept {
    const unsigned container_bits = sample_format_container_bits(format);
    return (valid_bits == 16U || valid_bits == 24U || valid_bits == 32U) &&
           container_bits != 0U && valid_bits <= container_bits;
}

inline const char* sample_format_name(SampleFormat format) noexcept {
    switch (format) {
    case SampleFormat::S16_LE: return "S16_LE";
    case SampleFormat::S24_3LE: return "S24_3LE";
    case SampleFormat::S32_LE: return "S32_LE";
    }
    return "UNKNOWN";
}

// Samples are signed 32-bit words with valid bits left-aligned. Pack those
// words into a little-endian PCM container without allocating.
inline bool pack_s32_samples_le(const std::int32_t* samples, std::size_t sample_count,
                                unsigned valid_bits, SampleFormat format,
                                std::uint8_t* destination, std::size_t destination_size) noexcept {
    if (!valid_pcm_precision(valid_bits, format)) return false;
    if (sample_count == 0U) return true;
    if (!samples || !destination) return false;
    const std::size_t bytes_per_sample = sample_format_bytes(format);
    if (sample_count > destination_size / bytes_per_sample) return false;
    const unsigned shift = 32U - sample_format_container_bits(format);
    for (std::size_t i = 0; i < sample_count; ++i) {
        const std::uint32_t value = static_cast<std::uint32_t>(samples[i]) >> shift;
        for (std::size_t byte = 0; byte < bytes_per_sample; ++byte)
            destination[i * bytes_per_sample + byte] =
                static_cast<std::uint8_t>(value >> (byte * 8U));
    }
    return true;
}

struct OpenRequest {
    std::string device;
    Direction direction = Direction::Playback;
    SampleFormat format = SampleFormat::S32_LE;
    unsigned valid_bits = 32;
    unsigned rate = 0;
    unsigned channels = 2;
    std::uint64_t period_frames = 0;
    std::uint64_t buffer_frames = 0;
    bool disable_resampling = true;
    // Relevant to endpoint APIs such as WASAPI. ALSA hw: remains direct;
    // ALSA plug/dmix behavior is still determined by the selected device.
    AccessMode access_mode = AccessMode::Shared;
};

struct Negotiated {
    unsigned rate = 0;
    unsigned channels = 0;
    std::uint64_t period_frames = 0;
    std::uint64_t buffer_frames = 0;
    std::string format;
    bool shared_mixer_bypassed = false;
    std::string clock_domain;
};

class PcmStream {
public:
    virtual ~PcmStream() = default;
    virtual int prepare() noexcept = 0;
    virtual int start() noexcept = 0;
    virtual int wait(int timeout_ms) noexcept = 0;
    virtual long read_s16(std::int16_t* dst, std::uint64_t frames) noexcept = 0;
    virtual long write_frames(const void* src, std::uint64_t frames) noexcept = 0;
    virtual int recover(int error, int silent) noexcept = 0;
    virtual int state() const noexcept = 0;
    virtual const char* state_name(int state) const noexcept = 0;
    virtual int delay(long& frames) noexcept = 0;
    virtual int drain() noexcept = 0;
};

class AudioBackend {
public:
    virtual ~AudioBackend() = default;
    virtual const char* name() const noexcept = 0;
    virtual std::unique_ptr<PcmStream> open(const OpenRequest& request,
                                            Negotiated& negotiated,
                                            int& error_code,
                                            std::string& error) = 0;
};

// Factory implemented in audio_backend_factory.cpp. The engine never needs to
// include a concrete backend header.
std::unique_ptr<AudioBackend> make_audio_backend(const std::string& name, std::string& error);

} // namespace ca::audio
