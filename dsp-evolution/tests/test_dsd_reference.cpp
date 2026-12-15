// Validazione deterministica del profilo di riferimento DSD256.
#include "../src/dsd_reference_modulator.hpp"
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstdint>
#include <string>
#include <vector>

static constexpr double PI_TEST = 3.141592653589793238462643383279502884;

static bool test_filter(const char* name) {
    constexpr unsigned fs = 11289600;
    constexpr double amp = 0.5, freq = 1000.0, duration = 0.02;
    const size_t n = static_cast<size_t>(fs * duration);
    ca::DsdReferenceModulator mod(name);
    if (!mod.valid()) {
        std::fprintf(stderr, "%s: filtro non trovato\n", name);
        return false;
    }
    double dc = 0.0, c = 0.0, s = 0.0;
    std::string err;
    for (size_t i = 0; i < n; ++i) {
        const double x = amp * std::sin(2.0 * PI_TEST * freq * double(i) / fs);
        uint8_t bit = 0;
        if (!mod.process_sample(x, bit, err) || bit > 1U) {
            std::fprintf(stderr, "%s sample %zu: %s\n", name, i, err.c_str());
            return false;
        }
        const double y = bit ? 1.0 : -1.0;
        dc += y;
        c += y * std::cos(2.0 * PI_TEST * freq * double(i) / fs);
        s += y * std::sin(2.0 * PI_TEST * freq * double(i) / fs);
    }
    const double density = dc / double(n);
    const double fundamental = 2.0 * std::hypot(c, s) / double(n);
    if (std::fabs(density) > 0.01 || std::fabs(fundamental - amp) > 0.015 ||
        !std::isfinite(mod.max_abs_state()) || !std::isfinite(mod.max_abs_v())) {
        std::fprintf(stderr, "%s: density %.5f fundamental %.5f state %.5g v %.5g\n",
                     name, density, fundamental, mod.max_abs_state(), mod.max_abs_v());
        return false;
    }
    std::printf("PASS %s order=%u density=%.5f fundamental=%.5f max_state=%.5g max_v=%.5g\n",
                name, mod.order(), density, fundamental, mod.max_abs_state(), mod.max_abs_v());
    return true;
}

int main() {
    for (const char* f : {"ca.ref.05", "reference-05", "clans-5"})
        if (!test_filter(f)) return 1;

    ca::DsdReferenceModulator guard("ca.ref.05");
    uint8_t bit = 0;
    std::string err;
    if (guard.process_sample(0.5001, bit, err)) {
        std::fprintf(stderr, "guard reference: accettato ingresso oltre +/-0.5 FS\n");
        return 1;
    }
    std::puts("PASS: limiti input e alias di migrazione verificati");
    return 0;
}
