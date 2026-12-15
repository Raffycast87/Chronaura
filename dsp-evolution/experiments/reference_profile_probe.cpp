// Probe offline del profilo di riferimento DSD256 adattato da SoX (LGPL-2.1-or-later).
// Output raw int8: +1/-1 per bit; non e' un file DSD e non va riprodotto direttamente.
#include "../src/dsd_reference_modulator.hpp"
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <string>
#include <vector>

int main(int argc, char** argv) {
    if (argc != 5 && argc != 6) {
        std::fprintf(stderr, "uso: reference_profile_probe <order-4|5|6|7> <amp 0..0.5> <durata_s> <output.raw> [frequenza_hz]\n");
        return 2;
    }
    const std::string filter = argv[1], path = argv[4];
    const double amp = std::atof(argv[2]), duration = std::atof(argv[3]);
    const double frequency = argc == 6 ? std::atof(argv[5]) : 1000.0;
    constexpr unsigned fs = 11289600U;
    constexpr double pi = 3.141592653589793238462643383279502884;
    if (!std::isfinite(amp) || amp < 0.0 || amp > 0.5 || !std::isfinite(duration) || duration <= 0.0 || duration > 4.0 ||
        !std::isfinite(frequency) || frequency < 20.0 || frequency > 20000.0 ||
        std::fabs(frequency * duration - std::round(frequency * duration)) > 1e-8) {
        std::fprintf(stderr, "ampiezza/durata/frequenza non valida (il tono deve essere coerente con la durata)\n"); return 2;
    }
    const size_t n = static_cast<size_t>(std::llround(duration * fs));
    ca::DsdReferenceModulator mod(filter);
    if (!mod.valid()) { std::fprintf(stderr, "filtro non disponibile\n"); return 2; }
    std::vector<int8_t> bits(n);
    std::string err;
    for (size_t i = 0; i < n; ++i) {
        const double x = amp * std::sin(2.0 * pi * frequency * double(i) / fs);
        uint8_t bit = 0;
        if (!mod.process_sample(x, bit, err)) {
            std::fprintf(stderr, "FAIL sample=%zu: %s\n", i, err.c_str()); return 1;
        }
        bits[i] = bit ? 1 : -1;
    }
    std::ofstream f(path, std::ios::binary);
    f.write(reinterpret_cast<const char*>(bits.data()), static_cast<std::streamsize>(bits.size()));
    if (!f) { std::fprintf(stderr, "scrittura dump fallita\n"); return 3; }
    std::printf("PASS filter=%s order=%u rate=%u duration=%.3f frequency=%.1f amp=%.4f samples=%zu max_v=%.6g max_state=%.6g\n",
                mod.name(), mod.order(), fs, duration, frequency, amp, n, mod.max_abs_v(), mod.max_abs_state());
    return 0;
}
