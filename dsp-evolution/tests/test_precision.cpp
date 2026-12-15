// ChronAura 2.2 - test del confine DSP/backend.
// Verifica che l'uscita double pre-quantizzazione e il percorso PCM S32
// rappresentino lo stesso segnale e che la quantizzazione storica resti invariata.
#include "../src/dsp.hpp"
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <limits>
#include <vector>

using namespace ca;

int main(int argc, char** argv) {
    if (argc != 2) {
        std::fprintf(stderr, "uso: test_precision <filtro.caf>\n");
        return 2;
    }
    Filter f;
    std::string err;
    if (!f.load(argv[1], err)) {
        std::fprintf(stderr, "filtro: %s\n", err.c_str());
        return 1;
    }

    DspParams p;
    p.bits = 32;       // confronto deterministico con la quantizzazione S32
    p.dither = false; // disabilita esplicitamente il TPDF predefinito
    p.drift = false;
    p.seed = 0x12345678;

    Dsp high_precision, pcm;
    if (!high_precision.init(f, p, err) || !pcm.init(f, p, err)) {
        std::fprintf(stderr, "DSP: %s\n", err.c_str());
        return 1;
    }
    high_precision.force_gain(1.0);
    pcm.force_gain(1.0);

    std::vector<int16_t> in(2 * Dsp::B_MAX);
    std::vector<double> out64(2 * high_precision.max_out());
    std::vector<int32_t> out32(2 * pcm.max_out());
    uint64_t compared = 0;
    uint64_t fractional = 0;
    double max_abs = 0.0;

    for (int block = 0; block < 200; ++block) {
        for (int i = 0; i < Dsp::B_MAX; ++i) {
            const int n = block * Dsp::B_MAX + i;
            const double a = 0.43 * std::sin(2.0 * PI * 997.0 * n / f.fs_in);
            const double b = 0.21 * std::sin(2.0 * PI * 7311.0 * n / f.fs_in + 0.37);
            in[2 * i] = (int16_t)std::lrint(a * 32767.0);
            in[2 * i + 1] = (int16_t)std::lrint(b * 32767.0);
        }
        const int n64 = high_precision.process_double(in.data(), Dsp::B_MAX, out64.data());
        const int n32 = pcm.process(in.data(), Dsp::B_MAX, out32.data());
        if (n64 != n32) {
            std::fprintf(stderr, "numero frame differente: double=%d PCM=%d\n", n64, n32);
            return 1;
        }
        for (int i = 0; i < 2 * n64; ++i) {
            const double x = out64[i];
            if (!std::isfinite(x)) {
                std::fprintf(stderr, "campione double non finito\n");
                return 1;
            }
            const double scaled = std::max(-2147483648.0, std::min(2147483647.0, x * 2147483648.0));
            const int32_t expected = (int32_t)std::llrint(scaled);
            if (expected != out32[i]) {
                std::fprintf(stderr, "quantizzazione non coerente al campione %llu: %d != %d\n",
                             (unsigned long long)compared, expected, out32[i]);
                return 1;
            }
            if (std::fabs(x * 2147483648.0 - std::nearbyint(x * 2147483648.0)) > 1e-5) ++fractional;
            max_abs = std::max(max_abs, std::fabs(x));
            ++compared;
        }
    }
    if (fractional == 0 || compared == 0) {
        std::fprintf(stderr, "uscita double priva di risoluzione frazionaria o nessun campione\n");
        return 1;
    }
    std::printf("PASS: %llu campioni; quantizzazione S32 coerente; %llu campioni conservano frazioni pre-quantizzazione; picco %.9f FS\n",
                (unsigned long long)compared, (unsigned long long)fractional, max_abs);
    return 0;
}
