#include "../src/dsd_stream.hpp"
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <string>
#include <vector>

int main() {
    const char* profiles[] = {"ca.ref.05", "ca.temporal.07", "ca.dynamic.05", "ca.multistage.32", "ca.feedback.05"};
    struct Case { unsigned rate; size_t frames; size_t expected_bytes; };
    // Dsp::max_out(): B_MAX*L + 64. Exercise both maximum ASRC output bounds.
    const Case cases[] = {{352800U, 2112U, 33792U}, {705600U, 4160U, 33280U}};
    std::vector<double> input;
    std::vector<std::uint8_t> packed;
    std::string err;
    for (const auto& c : cases) {
        input.assign(c.frames * 2U, 0.0);
        // Low-level non-zero tone ensures that the test exercises the modulator,
        // not merely the all-zero fast/edge path.
        for (size_t i = 0; i < c.frames; ++i) {
            const double x = 0.08 * std::sin(2.0 * 3.14159265358979323846 * 997.0 * double(i) / c.rate);
            input[2U*i] = x;
            input[2U*i+1U] = -0.73 * x;
        }
        for (const char* profile : profiles) {
            ca::Dsd256DoPStreamEncoder enc(c.rate, profile);
            if (!enc.valid()) { std::fprintf(stderr, "FAIL invalid profile %s\n", profile); return 1; }
            packed.clear();
            packed.reserve(c.expected_bytes);
            if (!enc.process_block(input.data(), c.frames, packed, err)) {
                std::fprintf(stderr, "FAIL profile=%s rate=%u frames=%zu: %s\n", profile, c.rate, c.frames, err.c_str());
                return 2;
            }
            if (packed.size() != c.expected_bytes || (packed.size() % 8U)) {
                std::fprintf(stderr, "FAIL size profile=%s rate=%u got=%zu expected=%zu\n", profile, c.rate, packed.size(), c.expected_bytes);
                return 3;
            }
            for (size_t f = 0; f < packed.size()/8U; ++f) {
                const std::uint8_t marker = (f & 1U) ? 0xFAU : 0x05U;
                if (packed[8U*f+3U] != marker || packed[8U*f+7U] != marker || packed[8U*f] != 0U || packed[8U*f+4U] != 0U) {
                    std::fprintf(stderr, "FAIL DoP marker/pad profile=%s frame=%zu\n", profile, f); return 4;
                }
            }
            std::printf("PASS profile=%s rate=%u frames=%zu clocks=%zu bytes=%zu\n", profile, c.rate, c.frames,
                        c.frames * (c.rate == 352800U ? 32U : 16U), packed.size());
        }
    }
    return 0;
}
