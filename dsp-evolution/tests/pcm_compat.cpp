// Deterministic PCM compatibility fixture. Compile once with the 2.1 header
// and once with the release header, then compare the raw S32_LE output.
#include <dsp.hpp>
#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cmath>
#include <cstdlib>
#include <string>
#include <vector>

using namespace ca;

static uint32_t rng_state = 0x8f31a2c7u;
static uint32_t next_u32() {
    rng_state = rng_state * 1664525u + 1013904223u;
    return rng_state;
}

int main(int argc, char** argv) {
    if (argc != 5) {
        std::fprintf(stderr, "usage: pcm_compat FILTER BITS DRIFT EQ\n");
        return 2;
    }
    const std::string filter_path = argv[1];
    const int bits = std::atoi(argv[2]);
    const bool drift = std::string(argv[3]) == "on";
    const std::string eq = argv[4];

    Filter f;
    std::string err;
    if (!f.load(filter_path, err)) {
        std::fprintf(stderr, "filter load failed: %s\n", err.c_str());
        return 1;
    }
    DspParams p;
    p.bits = bits;
    p.drift = drift;
    p.eq = eq;
    p.eq_auto_headroom = true;
    p.gain_db = -6.0;
    p.fade_ms = 40.0;
    p.seed = 0x123456789abcdef0ULL;

    Dsp dsp;
    if (!dsp.init(f, p, err)) {
        std::fprintf(stderr, "DSP init failed: %s\n", err.c_str());
        return 1;
    }
    if (drift) dsp.set_ratio(1.0001);

    constexpr int TOTAL_FRAMES = 300000;
    std::vector<int16_t> in(2 * Dsp::B_MAX);
    std::vector<int32_t> out(2 * dsp.max_out());
    int done = 0;
    while (done < TOTAL_FRAMES) {
        const int n = std::min(Dsp::B_MAX, TOTAL_FRAMES - done);
        for (int i = 0; i < n; ++i) {
            // Deterministic broadband sequence plus two low-level tones.
            const int frame = done + i;
            const int32_t noise_l = static_cast<int32_t>(next_u32() >> 16) - 32768;
            const int32_t noise_r = static_cast<int32_t>(next_u32() >> 16) - 32768;
            const double tone_l = 0.17 * 32767.0 * std::sin(2.0 * PI * 997.0 * frame / f.fs_in);
            const double tone_r = 0.11 * 32767.0 * std::sin(2.0 * PI * 7311.0 * frame / f.fs_in + 0.37);
            in[2 * i] = static_cast<int16_t>(std::clamp(noise_l / 3 + static_cast<int32_t>(std::lrint(tone_l)), -32768, 32767));
            in[2 * i + 1] = static_cast<int16_t>(std::clamp(noise_r / 3 + static_cast<int32_t>(std::lrint(tone_r)), -32768, 32767));
        }
        const int produced = dsp.process(in.data(), n, out.data());
        if (produced < 0 || produced > dsp.max_out()) return 1;
        if (produced && std::fwrite(out.data(), sizeof(int32_t) * 2, produced, stdout) != static_cast<size_t>(produced)) return 1;
        done += n;
    }
    return std::fflush(stdout) == 0 ? 0 : 1;
}
