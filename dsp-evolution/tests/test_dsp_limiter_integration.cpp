#include "dsp.hpp"
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdio>
#include <string>

int main(int argc, char** argv) {
    if (argc != 2) return 2;
    ca::Filter filter; std::string err;
    if (!filter.load(argv[1], err)) { std::fprintf(stderr, "%s\n", err.c_str()); return 3; }
    ca::DspParams p; p.bits = 24; p.drift = false; p.eq = "off"; p.gain_db = 0.0;
    p.fade_ms = 0.1; p.seed = 123; p.dither = false; p.realtime_peak_limiter = true;
    ca::Dsp limited;
    if (!limited.init(filter, p, err)) { std::fprintf(stderr, "%s\n", err.c_str()); return 4; }
    limited.force_gain(1.0);
    std::array<double, ca::Dsp::B_MAX * 2> in{};
    std::array<double, ca::Dsp::B_MAX * 16 * 2 + 64> out{};
    for (int i = 0; i < ca::Dsp::B_MAX; ++i) {
        in[2*i] = (i & 1) ? 0.99 : -0.99;
        in[2*i+1] = (i % 3) ? 0.97 : -0.97;
    }
    const int n = limited.process_normalized(in.data(), ca::Dsp::B_MAX, out.data());
    if (n <= 0) return 5;
    const double ceiling = std::pow(10.0, -1.0/20.0);
    double peak = 0.0;
    for (int i = 0; i < n*2; ++i) peak = std::max(peak, std::fabs(out[i]));
    if (peak > ceiling + 1e-12) {
        std::fprintf(stderr, "integrated output peak %.12f > %.12f\n", peak, ceiling); return 6;
    }
    // Legacy/default configuration remains disabled and must not be silently changed.
    p.realtime_peak_limiter = false;
    ca::Dsp bypass;
    if (!bypass.init(filter, p, err)) return 7;
    bypass.force_gain(1.0);
    const int m = bypass.process_normalized(in.data(), ca::Dsp::B_MAX, out.data());
    if (m <= 0) return 8;
    double bypass_peak = 0.0;
    for (int i = 0; i < m*2; ++i) bypass_peak = std::max(bypass_peak, std::fabs(out[i]));
    if (bypass_peak <= ceiling) { std::fprintf(stderr, "test stimulus did not exercise bypass peak\n"); return 9; }
    std::puts("PASS DSP integrated peak limiter ceiling; disabled default path remains un-limited");
    return 0;
}
