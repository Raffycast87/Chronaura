#include "../src/dsp.hpp"
#include <cstdio>
#include <vector>
#include <cstdint>

int main(int argc, char** argv) {
    if (argc != 2) return 2;
    ca::Filter f; std::string err;
    if (!f.load(argv[1], err)) { std::fprintf(stderr, "FAIL filter: %s\n", err.c_str()); return 1; }
    ca::DspParams p; p.drift = true; p.eq = "amir"; p.bits = 32; p.dither = false; p.seed = 1234;
    ca::Dsp recovered, fresh;
    if (!recovered.init(f, p, err) || !fresh.init(f, p, err)) { std::fprintf(stderr, "FAIL init: %s\n", err.c_str()); return 1; }
    std::vector<int16_t> warm(2 * ca::Dsp::B_MAX), input(2 * ca::Dsp::B_MAX);
    std::vector<int32_t> scratch(2 * recovered.max_out()), a(2 * recovered.max_out()), b(2 * fresh.max_out());
    for (int i = 0; i < ca::Dsp::B_MAX; ++i) {
        const int16_t w = (int16_t)(((i * 7919) & 0xffff) - 32768);
        warm[2*i] = w; warm[2*i+1] = (int16_t)-w;
        const int16_t v = (int16_t)(((i * 3571 + 123) & 0x7fff) - 16384);
        input[2*i] = v; input[2*i+1] = (int16_t)(v / 2);
    }
    recovered.force_gain(1.0); fresh.force_gain(1.0);
    for (int k = 0; k < 12; ++k) recovered.process(warm.data(), ca::Dsp::B_MAX, scratch.data());
    recovered.reset_stream();
    recovered.force_gain(1.0); fresh.force_gain(1.0);
    const int ma = recovered.process(input.data(), ca::Dsp::B_MAX, a.data());
    const int mb = fresh.process(input.data(), ca::Dsp::B_MAX, b.data());
    if (ma != mb) { std::fprintf(stderr, "FAIL output frame count %d != %d\n", ma, mb); return 1; }
    for (int i = 0; i < ma * 2; ++i) if (a[i] != b[i]) {
        std::fprintf(stderr, "FAIL reset mismatch at sample %d: %d != %d\n", i, a[i], b[i]); return 1;
    }
    ca::EqChain eq; eq.preset("amir", f.fs_in);
    double l = 0.5, r = -0.25;
    for (int i = 0; i < 128; ++i) for (auto& q : eq.bq) q.run_stereo(l, r);
    eq.reset_state();
    for (const auto& q : eq.bq) for (int ch = 0; ch < 2; ++ch)
        if (q.z1[ch] != 0.0 || q.z2[ch] != 0.0) { std::fprintf(stderr, "FAIL EQ state not cleared\n"); return 1; }
    ca::Ring ring(16);
    std::vector<int16_t> ring_data(8 * 2, 7), ring_out(8 * 2, 0);
    if (ring.write(ring_data.data(), 8) != 8 || ring.discard_all() != 8 || ring.fill() != 0) {
        std::fprintf(stderr, "FAIL SPSC ring discard after source discontinuity\n"); return 1;
    }
    std::fill(ring_data.begin(), ring_data.end(), 9);
    if (ring.write(ring_data.data(), 8) != 8 || ring.read(ring_out.data(), 8) != 8 || ring_out != ring_data) {
        std::fprintf(stderr, "FAIL SPSC ring did not preserve post-reset frames\n"); return 1;
    }
    std::puts("PASS full DSP stream reset: FIR history, EQ biquads and ASRC match a fresh pipeline");
    std::puts("PASS SPSC ring discard: stale pre-gap frames removed; post-gap frames preserved");
    return 0;
}
