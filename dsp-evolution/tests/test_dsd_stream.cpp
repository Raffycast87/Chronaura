// Test di regressione per interpolazione DSD streaming e packing ALSA U32_BE.
#include "../src/dsd_stream.hpp"
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstdint>
#include <string>
#include <vector>

using namespace ca;
static constexpr double TEST_PI = 3.141592653589793238462643383279502884;

static bool near_vec(const std::vector<double>& a, const std::vector<double>& b,
                     double tol, double& max_err) {
    if (a.size() != b.size()) return false;
    max_err = 0.0;
    for (size_t i = 0; i < a.size(); ++i) {
        const double e = std::fabs(a[i] - b[i]);
        max_err = std::max(max_err, e);
        if (e > tol) return false;
    }
    return true;
}


static std::vector<double> reference_halfband31(const std::vector<double>& in) {
    const auto& h = Halfband2xStream::coefficients();
    std::vector<double> out(2U * in.size(), 0.0);
    for (size_t i = 0; i < in.size(); ++i) {
        double even = 0.0;
        for (unsigned j = 0; j < 16; ++j) if (i >= j) even += h[2U*j] * in[i-j];
        out[2U*i] = even;
        if (i >= 7U) out[2U*i+1U] = h[15] * in[i-7U];
    }
    return out;
}

static bool test_halfband_frequency() {
    const auto& h = Halfband2xStream::coefficients();
    constexpr double PI = 3.141592653589793238462643383279502884;
    double pass_min = 1e9, pass_max = -1e9, image_max = -1e9;
    for (int k = 0; k <= 400; ++k) {
        double f = (20000.0 / 705600.0) * k / 400.0;
        double re = 0, im = 0;
        for (unsigned n = 0; n < h.size(); ++n) { re += h[n] * std::cos(2*PI*f*n); im -= h[n] * std::sin(2*PI*f*n); }
        double db = 20*std::log10(std::hypot(re,im)/2.0);
        pass_min = std::min(pass_min, db); pass_max = std::max(pass_max, db);
    }
    for (int k = 0; k <= 400; ++k) {
        double f = 0.5 - (20000.0 / 705600.0) * k / 400.0;
        double re = 0, im = 0;
        for (unsigned n = 0; n < h.size(); ++n) { re += h[n] * std::cos(2*PI*f*n); im -= h[n] * std::sin(2*PI*f*n); }
        double db = 20*std::log10(std::max(1e-18, std::hypot(re,im)/2.0));
        image_max = std::max(image_max, db);
    }
    const double ripple = pass_max - pass_min;
    std::printf("halfband31 response: passband ripple %.8f dB, image-band max %.2f dB\n", ripple, image_max);
    return ripple < 0.0001 && image_max < -120.0;
}

static bool test_single_stage() {
    constexpr size_t N = 4097;
    std::vector<double> x(N), batch, stream;
    uint32_t seed = 0x12345678U;
    for (size_t i = 0; i < N; ++i) {
        seed = seed * 1664525U + 1013904223U;
        x[i] = (double((seed >> 8U) & 0xffffU) / 32768.0) - 1.0;
    }
    batch = reference_halfband31(x);
    Halfband2xStream s;
    stream.reserve(2U * N);
    for (double v : x) {
        double a = 0.0, b = 0.0;
        s.process(v, a, b);
        stream.push_back(a);
        stream.push_back(b);
    }
    batch.resize(2U * N); // la coda FIR del batch non appartiene allo stream in tempo reale
    double max_err = 0.0;
    if (!near_vec(batch, stream, 2e-12, max_err)) {
        std::fprintf(stderr, "half-band 2x mismatch, max err %.3g\n", max_err);
        return false;
    }
    return true;
}

static bool test_cascade_and_block_boundaries() {
    constexpr size_t N = 1025;
    constexpr unsigned STAGES = 5;
    std::vector<double> x(N);
    for (size_t i = 0; i < N; ++i)
        x[i] = 0.55 * std::sin(2.0 * TEST_PI * 997.0 * double(i) / 352800.0) +
               0.12 * std::cos(2.0 * TEST_PI * 7103.0 * double(i) / 352800.0);

    // Riferimento batch: stessa cascata FIR, confrontiamo soltanto il prefisso causale.
    std::vector<double> reference = x;
    for (unsigned s = 0; s < STAGES; ++s) reference = reference_halfband31(reference);

    HalfbandCascadeStream one(STAGES);
    std::vector<double> one_block;
    std::string err;
    if (!one.process_block(x.data(), x.size(), one_block, err)) {
        std::fprintf(stderr, "cascade one block: %s\n", err.c_str());
        return false;
    }
    double max_err = 0.0;
    if (!near_vec(reference, one_block, 5e-12, max_err)) {
        std::fprintf(stderr, "cascade/batch mismatch, max err %.3g\n", max_err);
        return false;
    }

    HalfbandCascadeStream chunked(STAGES);
    std::vector<double> joined, part;
    const size_t chunks[] = {1, 7, 31, 128, 3, 256, 599};
    size_t pos = 0, ci = 0;
    while (pos < x.size()) {
        const size_t n = std::min(chunks[ci++ % (sizeof(chunks) / sizeof(chunks[0]))], x.size() - pos);
        if (!chunked.process_block(x.data() + pos, n, part, err)) {
            std::fprintf(stderr, "cascade segmented: %s\n", err.c_str());
            return false;
        }
        joined.insert(joined.end(), part.begin(), part.end());
        pos += n;
    }
    if (!near_vec(one_block, joined, 0.0, max_err)) {
        std::fprintf(stderr, "chunk-boundary mismatch, max err %.3g\n", max_err);
        return false;
    }
    return true;
}

static bool test_packer() {
    const uint8_t l[32] = {
        1,0,1,0, 0,1,0,1, 1,0,1,0, 0,1,0,1,
        1,1,1,1, 0,0,0,0, 1,1,0,0, 0,0,1,1
    };
    const uint8_t r[32] = {
        0,0,0,0, 1,1,1,1, 0,0,0,0, 1,1,1,1,
        1,0,0,1, 0,1,1,0, 1,0,0,1, 0,1,1,0
    };
    const uint8_t expected[8] = {0xA5,0xA5,0xF0,0xC3, 0x0F,0x0F,0x96,0x96};
    DsdU32BePacker p;
    std::vector<uint8_t> out;
    std::string err;
    if (!p.push(l, r, 15, out, err) || !out.empty() || p.pending_bits() != 15) {
        std::fprintf(stderr, "packer first partial block failed: %s\n", err.c_str());
        return false;
    }
    if (!p.push(l + 15, r + 15, 17, out, err) || out.size() != 8 || !p.finish(err)) {
        std::fprintf(stderr, "packer completion failed: %s\n", err.c_str());
        return false;
    }
    if (!std::equal(out.begin(), out.end(), expected)) {
        std::fprintf(stderr, "U32_BE byte order/interleave mismatch: ");
        for (uint8_t b : out) std::fprintf(stderr, "%02X ", b);
        std::fprintf(stderr, "\n");
        return false;
    }
    p.reset();
    uint8_t bad = 2, zero = 0;
    if (p.push(&bad, &zero, 1, out, err)) {
        std::fprintf(stderr, "packer accepted a non-bit value\n");
        return false;
    }
    p.reset();
    if (!p.push(l, r, 31, out, err) || p.finish(err)) {
        std::fprintf(stderr, "packer did not detect a partial U32 sample\n");
        return false;
    }
    return true;
}

int main() {
    if (!test_halfband_frequency() || !test_single_stage() || !test_cascade_and_block_boundaries() || !test_packer())
        return 1;
    std::puts("PASS: half-band 31 tap validato in banda e streaming 2x equivale al riferimento batch; cascata 32x invariata fra blocchi; packing stereo DSD_U32_BE MSB-first verificato");
    return 0;
}
