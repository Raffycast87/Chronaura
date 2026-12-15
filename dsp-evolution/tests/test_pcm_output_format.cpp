#include "../src/audio_backend.hpp"
#include <array>
#include <cstdint>
#include <cstdio>

static std::int32_t aligned_sample(unsigned valid_bits, std::int64_t value) {
    const unsigned shift = 32U - valid_bits;
    return static_cast<std::int32_t>(value * (std::int64_t{1} << shift));
}

static std::int32_t decode_le(const std::uint8_t* bytes, unsigned container_bits) {
    const unsigned count = container_bits / 8U;
    std::uint32_t value = 0;
    for (unsigned i = 0; i < count; ++i)
        value |= static_cast<std::uint32_t>(bytes[i]) << (8U * i);
    if (container_bits < 32U) {
        const std::uint32_t mask = (std::uint32_t{1} << container_bits) - 1U;
        if (value & (std::uint32_t{1} << (container_bits - 1U))) value |= ~mask;
    }
    return static_cast<std::int32_t>(value);
}

int main() {
    struct FormatCase { unsigned valid_bits; ca::audio::SampleFormat format; };
    const std::array<FormatCase, 6> cases{{
        {16U, ca::audio::SampleFormat::S16_LE},
        {16U, ca::audio::SampleFormat::S24_3LE},
        {16U, ca::audio::SampleFormat::S32_LE},
        {24U, ca::audio::SampleFormat::S24_3LE},
        {24U, ca::audio::SampleFormat::S32_LE},
        {32U, ca::audio::SampleFormat::S32_LE},
    }};
    for (const auto& test : cases) {
        const std::int64_t scale = std::int64_t{1} << (test.valid_bits - 1U);
        const std::array<std::int64_t, 4> values{{-scale, -1, 0, scale - 1}};
        std::array<std::int32_t, values.size()> aligned{};
        std::array<std::uint8_t, values.size() * 4U> packed{};
        for (std::size_t i = 0; i < values.size(); ++i)
            aligned[i] = aligned_sample(test.valid_bits, values[i]);
        const std::size_t bytes_per_sample = ca::audio::sample_format_bytes(test.format);
        if (!ca::audio::pack_s32_samples_le(aligned.data(), aligned.size(), test.valid_bits,
                test.format, packed.data(), packed.size())) {
            std::fprintf(stderr, "FAIL pack %u-bit %s\n", test.valid_bits,
                         ca::audio::sample_format_name(test.format));
            return 1;
        }
        const unsigned container_bits = ca::audio::sample_format_container_bits(test.format);
        const unsigned shift = 32U - container_bits;
        const std::int64_t divisor = std::int64_t{1} << shift;
        for (std::size_t i = 0; i < values.size(); ++i) {
            const std::int32_t actual = decode_le(packed.data() + i * bytes_per_sample, container_bits);
            const std::int32_t expected = static_cast<std::int32_t>(aligned[i] / divisor);
            if (actual != expected) {
                std::fprintf(stderr, "FAIL pack round-trip %u-bit %s sample %zu: %d != %d\n",
                             test.valid_bits, ca::audio::sample_format_name(test.format), i,
                             actual, expected);
                return 1;
            }
        }
        if (ca::audio::pack_s32_samples_le(aligned.data(), aligned.size(), test.valid_bits,
                test.format, packed.data(), aligned.size() * bytes_per_sample - 1U)) {
            std::fprintf(stderr, "FAIL short destination accepted for %u-bit %s\n", test.valid_bits,
                         ca::audio::sample_format_name(test.format));
            return 1;
        }
    }

    if (ca::audio::valid_pcm_precision(24U, ca::audio::SampleFormat::S16_LE) ||
        ca::audio::valid_pcm_precision(32U, ca::audio::SampleFormat::S24_3LE) ||
        ca::audio::valid_pcm_precision(20U, ca::audio::SampleFormat::S32_LE)) {
        std::fprintf(stderr, "FAIL incompatible precision/container pair accepted\n");
        return 1;
    }
    std::puts("PASS PCM packing: 16/24/32 valid bits across S16_LE, S24_3LE and S32_LE containers");
    return 0;
}
