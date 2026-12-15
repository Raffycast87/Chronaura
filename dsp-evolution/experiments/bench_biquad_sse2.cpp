#include "../src/dsp.hpp"
#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <vector>

static double median(std::vector<double> v) {
    std::sort(v.begin(), v.end()); return v[v.size() / 2];
}

int main(int argc, char** argv) {
    const std::string mode = argc > 1 ? argv[1] : "both";
    constexpr std::size_t frames = 1'500'000;
    std::vector<double> left(frames), right(frames);
    for (std::size_t i = 0; i < frames; ++i) {
        left[i] = 0.45 * std::sin(0.00131 * static_cast<double>(i)) + 0.1 * std::cos(0.0037 * static_cast<double>(i));
        right[i] = 0.4 * std::cos(0.00173 * static_cast<double>(i)) - 0.08 * std::sin(0.0041 * static_cast<double>(i));
    }
    auto make_filter = [] { return ca::EqChain::peaking(3200.0, -2.75, 0.707, 44100.0); };
    volatile double sink = 0.0;
    auto run_scalar = [&] {
        ca::Biquad b = make_filter(); double sum = 0.0;
        for (std::size_t i = 0; i < frames; ++i) {
            sum += b.run(0, left[i]);
            sum += b.run(1, right[i]);
        }
        sink = sink + sum;
    };
    auto run_sse2 = [&] {
        ca::Biquad b = make_filter();
        double l = 0.0, r = 0.0, sum = 0.0;
        for (std::size_t i = 0; i < frames; ++i) {
            l = left[i]; r = right[i]; b.run_stereo(l, r);
            sum += l + r;
        }
        sink = sink + sum;
    };
    if (mode != "--sse2") {
        std::vector<double> times;
        for (int rep = 0; rep < 5; ++rep) {
            const auto t0 = std::chrono::steady_clock::now(); run_scalar();
            times.push_back(std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count());
        }
        std::printf("scalar: %.3f ns/frame-pair\n", median(times) * 1e9 / frames);
    }
    if (mode != "--scalar") {
        std::vector<double> times;
        for (int rep = 0; rep < 5; ++rep) {
            const auto t0 = std::chrono::steady_clock::now(); run_sse2();
            times.push_back(std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count());
        }
        std::printf("SSE2 stereo: %.3f ns/frame-pair\n", median(times) * 1e9 / frames);
    }
    if (sink == 123456789.0) std::puts("unreachable");
    return 0;
}
