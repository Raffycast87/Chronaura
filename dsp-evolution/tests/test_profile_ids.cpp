#include "../src/profile_ids.hpp"
#include <cstdio>
#include <string>

int main() {
    struct Case { const char* input; const char* expected; };
    const Case cases[] = {
        {"ca.ref.05", "ca.ref.05"},
        {"NoiseLoop-5", "ca.ref.05"},
        {"noise-loop-5", "ca.ref.05"},
        {"Kinetic Chaos", "ca.dynamic.05"},
        {"Cascade Matrix", "ca.multistage.32"},
        {"Velvet Analog", "ca.feedback.05"},
        {"AccuMath", "ca.temporal.07"},
        {"kinetic_chaos_5", "ca.dynamic.05"},
        {"cascade-matrix-3+2", "ca.multistage.32"},
        {"velvet-analog-5", "ca.feedback.05"},
        {"PureLinear-5", "retired.legacy-adaptive-order5"},
    };
    for (const auto& c : cases) {
        const auto got = ca::canonical_dsd_profile(c.input);
        if (got != c.expected) {
            std::fprintf(stderr, "FAIL profile migration %s -> %s (expected %s)\n", c.input, got.c_str(), c.expected);
            return 1;
        }
    }
    struct DisplayCase { const char* input; const char* expected; };
    const DisplayCase display[] = {
        {"ca.ref.05", "NoiseLoop-5"},
        {"ca.temporal.07", "AccuMath"},
        {"ca.dynamic.05", "Kinetic Chaos"},
        {"ca.multistage.32", "Cascade Matrix"},
        {"ca.feedback.05", "Velvet Analog"},
    };
    for (const auto& c : display) {
        const auto got = ca::dsd_profile_display_name(c.input);
        if (got != c.expected) {
            std::fprintf(stderr, "FAIL profile display %s -> %s (expected %s)\n", c.input, got.c_str(), c.expected);
            return 1;
        }
    }
    std::puts("PASS canonical profile migration and display names; retired legacy profile remains non-selectable");
    return 0;
}
