// ChronAura 2.2 - laboratorio sperimentale NTF.
// NON e' il modulatore di produzione e NON va collegato ad ALSA.
// NTF razionale di prova: T(z) = ((1-z^-1)/(1-p z^-1))^L.
// Realizzazione error-feedback: H(z)=1-T(z), v=x-H*e, y=sign(v), e=y-v.
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <limits>
#include <string>
#include <vector>

static double binomial(int n, int k) {
    double v = 1.0;
    for (int i = 1; i <= k; ++i) v *= double(n - i + 1) / double(i);
    return v;
}

int main(int argc, char** argv) {
    if (argc < 5 || argc > 6) {
        std::fprintf(stderr, "uso: dsd_ntf_probe <rate> <ordine 2..12> <ampiezza 0..0.9> <durata_s> [dump.raw]\n");
        return 2;
    }
    const int fs = std::atoi(argv[1]);
    const int order = std::atoi(argv[2]);
    const double amp = std::atof(argv[3]);
    const double duration = std::atof(argv[4]);
    const std::string dump = argc == 6 ? argv[5] : "";
    if ((fs != 11289600 && fs != 22579200) || order < 2 || order > 12 ||
        !std::isfinite(amp) || amp < 0.0 || amp > 0.9 ||
        !std::isfinite(duration) || duration <= 0.0 || duration > 1.0) {
        std::fprintf(stderr, "parametri non validi (rate DSD256/512, ordine 2..12, amp 0..0.9, durata <=1s)\n");
        return 2;
    }
    // Imposta il picco teorico della NTF a 1.5 in Nyquist.
    const double p = 2.0 / std::pow(1.5, 1.0 / double(order)) - 1.0;
    const size_t count = static_cast<size_t>(std::llround(double(fs) * duration));
    std::vector<double> a(order + 1), b(order + 1), c(order + 1);
    for (int k = 0; k <= order; ++k) {
        a[k] = binomial(order, k) * std::pow(-p, k); // (1-p z^-1)^L
        b[k] = binomial(order, k) * ((k & 1) ? -1.0 : 1.0); // (1-z^-1)^L
        c[k] = a[k] - b[k]; // H numerator; c[0] = 0
    }
    std::vector<double> eh(order, 0.0), hh(order, 0.0);
    std::vector<int8_t> output;
    output.reserve(count);
    double max_v = 0.0, max_h = 0.0, max_e = 0.0;
    size_t failed_at = count;
    constexpr double f0 = 1000.0;
    for (size_t n = 0; n < count; ++n) {
        const double x = amp * std::sin(2.0 * 3.14159265358979323846 * f0 * double(n) / double(fs));
        double h = 0.0;
        for (int k = 1; k <= order; ++k)
            h += c[k] * eh[k - 1] - a[k] * hh[k - 1];
        const double v = x - h;
        const double y = (v >= 0.0) ? 1.0 : -1.0;
        const double e = y - v;
        for (int k = order - 1; k > 0; --k) {
            eh[k] = eh[k - 1];
            hh[k] = hh[k - 1];
        }
        eh[0] = e;
        hh[0] = h;
        max_v = std::max(max_v, std::fabs(v));
        max_h = std::max(max_h, std::fabs(h));
        max_e = std::max(max_e, std::fabs(e));
        if (!std::isfinite(v) || !std::isfinite(h) || !std::isfinite(e) ||
            std::fabs(v) > 1.0e4 || std::fabs(h) > 1.0e4) {
            failed_at = n;
            break;
        }
        output.push_back(static_cast<int8_t>(y > 0.0 ? 1 : -1));
    }
    if (!dump.empty()) {
        std::ofstream f(dump, std::ios::binary);
        f.write(reinterpret_cast<const char*>(output.data()),
                static_cast<std::streamsize>(output.size()));
        if (!f) { std::fprintf(stderr, "errore scrittura dump\n"); return 3; }
    }
    const double h_inf = std::pow(2.0 / (1.0 + p), order);
    std::printf("rate=%d order=%d p=%.12f Hinf=%.6f amp=%.4f samples=%zu stable=%s max_v=%.6g max_h=%.6g max_e=%.6g",
                fs, order, p, h_inf, amp, output.size(), failed_at == count ? "yes" : "NO",
                max_v, max_h, max_e);
    if (failed_at != count) std::printf(" failed_at=%zu", failed_at);
    std::printf("\n");
    return failed_at == count ? 0 : 1;
}
