#include "../src/dsp.hpp"
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <complex>
#include <cstdio>
#include <cstring>
#include <vector>

using namespace ca;

static bool make_identity(Filter& f, int fs) {
    f.L = 1; f.T = 1; f.fs_in = fs; f.phase = 1; f.c = {1.0};
    f.name = "Direct Path"; f.path = "(none)"; return true;
}

int main() {
    constexpr int B = Dsp::B_MAX;
    std::array<int16_t, B * 2> in{};
    std::array<int16_t, (B + 64) * 2> out{};
    for (int i = 0; i < B; ++i) {
        in[2*i] = (int16_t)((i * 7919 + 12345) & 0xffff);
        in[2*i+1] = (int16_t)(-((i * 3571 + 777) & 0x7fff));
    }
    in[0] = -32768; in[1] = 32767; in[2] = 0; in[3] = -1;

    // Offline response audit of the optional Direct ASRC interpolator.
    DirectPcmPath kernel; std::string kernel_err;
    if (!kernel.init(B, true, kernel_err)) { std::fprintf(stderr, "FAIL ASRC kernel init: %s\n", kernel_err.c_str()); return 1; }
    auto response_db = [&](int phase, double hz, double fs) {
        const double* h = kernel.phase_coefficients(phase);
        std::complex<double> sum(0.0, 0.0);
        for (int t = 0; t < DirectPcmPath::TAPS; ++t) {
            const double a = -2.0 * PI * hz * (double)(t - DirectPcmPath::LEFT) / fs;
            sum += h[t] * std::complex<double>(std::cos(a), std::sin(a));
        }
        return 20.0 * std::log10(std::max(1e-15, std::abs(sum)));
    };
    for (int ph : {0, 512}) {
        const double pass = response_db(ph, 20000.0, 44100.0);
        const double nyq = response_db(ph, 22050.0, 44100.0);
        if (pass < -0.05 || nyq > -60.0) {
            std::fprintf(stderr, "FAIL ASRC response phase %d: 20k=%.3f dB, Nyquist=%.2f dB\n", ph, pass, nyq); return 1;
        }
    }
    const double c0 = kernel.phase_coefficients(0)[17];
    kernel.set_ratio(1.001);
    if (kernel.phase_coefficients(0)[17] != c0) {
        std::fprintf(stderr, "FAIL ASRC coefficient table changed during ratio update\n"); return 1;
    }

    // Passive monitor: a +100 ppm FIFO slope must be estimated without touching samples.
    ClockDriftMonitor monitor; constexpr double monitor_fs = 44100.0, monitor_ppm = 100.0;
    monitor.start(8192.0);
    for (int i = 1; i <= 240; ++i) {
        const double t = 0.1 * i;
        const double fill = 8192.0 + monitor_fs * monitor_ppm * 1e-6 * t;
        monitor.observe(fill, 0.1, monitor_fs);
    }
    if (!monitor.ready() || std::fabs(monitor.ppm() - monitor_ppm) > 0.05) {
        std::fprintf(stderr, "FAIL passive clock monitor: ready=%d estimate=%.3f ppm\n", monitor.ready(), monitor.ppm()); return 1;
    }

    // Dsp-level strict bypass test: same S16 words at input and output.
    Filter f; make_identity(f, 44100);
    DspParams p; p.direct = true; p.gain_db = 0.0; p.bits = 32; p.drift = false; p.eq = "off"; p.dither = true;
    Dsp d; std::string err;
    if (!d.init(f, p, err)) { std::fprintf(stderr, "FAIL direct init: %s\n", err.c_str()); return 1; }
    if (d.dither_enabled()) { std::fprintf(stderr, "FAIL Direct S16 must ignore TPDF even if config requests it\n"); return 1; }
    for (int block = 0; block < 16; ++block) {
        for (int i = 0; i < B; ++i) {
            in[2*i] = (int16_t)((block * 31 + i * 7919 + 12345) & 0xffff);
            in[2*i+1] = (int16_t)((block * 17 - i * 3571 - 777) & 0xffff);
        }
        std::fill(out.begin(), out.end(), 0);
        const int n = d.process_s16(in.data(), B, out.data());
        if (n != B || std::memcmp(in.data(), out.data(), B * 2U * sizeof(int16_t)) != 0) {
            std::fprintf(stderr, "FAIL byte-identical direct bypass at block %d (n=%d)\n", block, n); return 1;
        }
    }

    // Direct Bypass must ignore an EQ that remains selected in configuration.
    p.eq = "amir";
    Dsp eqd; if (!eqd.init(f, p, err)) { std::fprintf(stderr, "FAIL EQ direct init: %s\n", err.c_str()); return 1; }
    for (int i = 0; i < B; ++i) { in[2*i] = (int16_t)(12000.0 * std::sin(2.0 * PI * 2800.0 * i / 44100.0)); in[2*i+1] = in[2*i]; }
    const auto original = in;
    const int eqn = eqd.process_s16(in.data(), B, out.data());
    if (eqd.eq_on() || eqn != B || std::memcmp(original.data(), out.data(), B * 2U * sizeof(int16_t)) != 0) {
        std::fprintf(stderr, "FAIL Direct Bypass applied a configured EQ\n"); return 1;
    }

    // The Dsp Direct Bypass wrapper ignores ASRC even when it remains configured.
    p.eq = "off"; p.drift = true;
    Dsp strict; if (!strict.init(f, p, err)) { std::fprintf(stderr, "FAIL strict direct init: %s\n", err.c_str()); return 1; }
    if (strict.drift_enabled()) { std::fprintf(stderr, "FAIL Direct Bypass enabled configured ASRC\n"); return 1; }
    const int strict_n = strict.process_s16(in.data(), B, out.data());
    if (strict_n != B || std::memcmp(in.data(), out.data(), B * 2U * sizeof(int16_t)) != 0) {
        std::fprintf(stderr, "FAIL strict Direct Bypass changed samples\n"); return 1;
    }

    // The lower-level ASRC primitive remains measurable, but is not selected by Direct Bypass.
    DirectPcmPath asrc; if (!asrc.init(B, true, err)) { std::fprintf(stderr, "FAIL ASRC primitive init: %s\n", err.c_str()); return 1; }
    asrc.set_ratio(1.0); asrc.reset();
    EqChain no_eq;
    std::vector<int16_t> source, reconstructed;
    for (int block = 0; block < 12; ++block) {
        for (int i = 0; i < B; ++i) {
            const int k = block * B + i;
            in[2*i] = (int16_t)(10000.0 * std::sin(2.0 * PI * 1000.0 * k / 44100.0));
            in[2*i+1] = (int16_t)(9000.0 * std::sin(2.0 * PI * 4000.0 * k / 44100.0));
        }
        source.insert(source.end(), in.begin(), in.end());
        const int n = asrc.process(in.data(), B, out.data(), no_eq, false, true, 1.0);
        if (n <= 0 || n > B + 64) { std::fprintf(stderr, "FAIL ASRC output block size %d\n", n); return 1; }
        reconstructed.insert(reconstructed.end(), out.begin(), out.begin() + 2 * n);
    }
    if (reconstructed.size() / 2U != source.size() / 2U - DirectPcmPath::RIGHT) {
        std::fprintf(stderr, "FAIL ASRC unity frame accounting: source=%zu out=%zu\n", source.size()/2U, reconstructed.size()/2U); return 1;
    }
    // The interpolator has a 64-frame startup look-ahead transient because
    // samples before stream start are unknown. After that, unity-ratio
    // reconstruction of a passband-limited signal should be within 1 LSB.
    int max_error = 0;
    const size_t skip_words = 2U * DirectPcmPath::RIGHT;
    for (size_t i = skip_words; i < reconstructed.size(); ++i)
        max_error = std::max(max_error, std::abs((int)source[i] - (int)reconstructed[i]));
    if (max_error > 1) {
        std::fprintf(stderr, "FAIL ASRC unity reconstruction error=%d LSB after startup transient\n", max_error); return 1;
    }

    // Drift correction must remain bounded and alter output frame count gradually.
    asrc.set_ratio(1.001); asrc.reset();
    size_t total_out = 0;
    for (int block = 0; block < 64; ++block) {
        for (int i = 0; i < B; ++i) { in[2*i] = 8000; in[2*i+1] = -8000; }
        int n = asrc.process(in.data(), B, out.data(), no_eq, false, true, 1.001);
        if (n < 0 || n > B + 64) { std::fprintf(stderr, "FAIL ASRC drift frame count\n"); return 1; }
        total_out += (size_t)n;
    }
    const size_t total_in = 64U * B;
    if (total_out >= total_in - 20U || total_out < total_in - 100U) {
        std::fprintf(stderr, "FAIL ASRC drift ratio accounting: in=%zu out=%zu\n", total_in, total_out); return 1;
    }
    std::puts("PASS Direct Path strict bypass: S16 byte-exact with configured EQ/ASRC ignored; ASRC primitive and passive +100 ppm monitor separately bounded");
    return 0;
}
