// ChronAura DSD-180 Lab Step 5: finite-impulse-response NTF reference.
// Offline research only; signed-byte output, not packed DSD/ALSA/DoP.
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <string>
#include <vector>

static double binom(int n, int k) {
    double v = 1.0;
    for (int i = 1; i <= k; ++i) v *= double(n - i + 1) / double(i);
    return v;
}
int main(int argc, char** argv) {
    if (argc != 7) {
        std::fprintf(stderr, "usage: dsd_fir_ntf_lab <rate> <order 2..8> <Hinf 1..2> <amplitude 0..0.9> <tone_hz> <duration_s>\n");
        return 2;
    }
    const int fs = std::atoi(argv[1]), order = std::atoi(argv[2]);
    const double peak = std::atof(argv[3]), amp = std::atof(argv[4]);
    const double tone = std::atof(argv[5]), duration = std::atof(argv[6]);
    if ((fs != 2822400 && fs != 11289600 && fs != 22579200) || order < 2 || order > 8 ||
        !std::isfinite(peak) || peak < 1.0 || peak > 2.0 || !std::isfinite(amp) || amp < 0 || amp > .9 ||
        !std::isfinite(tone) || tone < 20 || tone > 20000 || !std::isfinite(duration) || duration <= 0 || duration > .1) return 2;
    // NTF(z) = (Hinf / 2^L) * (1-z^-1)^L. Its zeros are exactly at DC;
    // its peak magnitude is Hinf at Nyquist. FIR error feedback has no IIR poles.
    const double scale = peak / std::pow(2.0, order);
    std::vector<double> b(order + 1), h(order + 1), error(order, 0.0);
    for (int k = 0; k <= order; ++k) b[k] = scale * ((k & 1) ? -1.0 : 1.0) * binom(order, k);
    for (int k = 0; k <= order; ++k) h[k] = -b[k];
    h[0] += 1.0;
    const size_t count = static_cast<size_t>(std::llround(fs * duration));
    std::vector<int8_t> bits; bits.reserve(count);
    double max_error = 0, max_feedback = 0;
    for (size_t n = 0; n < count; ++n) {
        const double x = amp * std::sin(2.0 * 3.14159265358979323846 * tone * double(n) / fs);
        double fb = 0;
        for (int k = 1; k <= order; ++k) fb += h[k] * error[k - 1];
        const double u = x - fb;
        const int8_t y = u >= 0 ? 1 : -1;
        const double e = double(y) - u;
        for (int k = order - 1; k > 0; --k) error[k] = error[k - 1];
        error[0] = e;
        max_error = std::max(max_error, std::fabs(e));
        max_feedback = std::max(max_feedback, std::fabs(fb));
        bits.push_back(y);
        if (!std::isfinite(e) || std::fabs(e) > 1e8 || !std::isfinite(fb) || std::fabs(fb) > 1e8) {
            std::fprintf(stderr, "DIVERGENCE sample=%zu\n", n); return 1;
        }
    }
    const std::string path = "/tmp/chronaura_fir_dsd.raw";
    std::ofstream f(path, std::ios::binary);
    f.write(reinterpret_cast<const char*>(bits.data()), static_cast<std::streamsize>(bits.size()));
    if (!f) return 3;
    std::printf("bounded=yes (not a stability proof) rate=%d order=%d Hinf=%.4f amplitude=%.4f tone=%.3f duration=%.6f samples=%zu max_error=%.9g max_feedback=%.9g output=%s\n",
                fs, order, peak, amp, tone, duration, count, max_error, max_feedback, path.c_str());
}
