#include "../src/dsp.hpp"
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <random>

int main() {
    ca::Biquad scalar, stereo;
    scalar = ca::EqChain::peaking(3200.0, -2.75, 0.707, 44100.0);
    stereo = scalar;
    std::mt19937_64 rng(0x4348524f4e415552ULL);
    std::uniform_real_distribution<double> dist(-0.95, 0.95);
    for (int i = 0; i < 2'000'000; ++i) {
        const double in_l = dist(rng), in_r = dist(rng);
        const double ref_l = scalar.run(0, in_l);
        const double ref_r = scalar.run(1, in_r);
        double got_l = in_l, got_r = in_r;
        stereo.run_stereo(got_l, got_r);
        if (std::memcmp(&ref_l, &got_l, sizeof(double)) != 0 ||
            std::memcmp(&ref_r, &got_r, sizeof(double)) != 0 ||
            std::memcmp(scalar.z1, stereo.z1, sizeof(scalar.z1)) != 0 ||
            std::memcmp(scalar.z2, stereo.z2, sizeof(scalar.z2)) != 0) {
            std::fprintf(stderr, "FAIL bit-exact at frame %d\n", i);
            return 1;
        }
    }
    std::puts("PASS biquad stereo SSE2: 2,000,000 frame pairs, output and states bit-identical");
    return 0;
}
