#include "dsp.hpp"
#include <cmath>
#include <iostream>
#include <string>
#include <vector>

int main(int argc, char** argv) {
    if (argc < 2) { std::cerr << "usage: test_caf_runtime_impulse filter.caf [...]\n"; return 2; }
    for (int arg = 1; arg < argc; ++arg) {
        ca::Filter filter; std::string err;
        if (!filter.load(argv[arg], err)) { std::cerr << argv[arg] << ": load failed: " << err << "\n"; return 1; }
        ca::DspParams params; params.drift = false; params.dither = false;
        params.dither_mode = ca::PcmDitherMode::Off; params.gain_db = 0.0; params.eq = "off";
        ca::Dsp dsp;
        if (!dsp.init(filter, params, err)) { std::cerr << argv[arg] << ": DSP init failed: " << err << "\n"; return 1; }
        dsp.force_gain(1.0);
        constexpr int block = ca::Dsp::B_MAX;
        std::vector<int16_t> input(block * 2, 0);
        std::vector<double> output(static_cast<size_t>(block) * filter.L * 2U + 64U, 0.0);
        input[0] = input[1] = 16384; // 0.5 FS impulse, identical L/R
        int produced = dsp.process_double(input.data(), block, output.data());
        if (produced != block * filter.L) { std::cerr << argv[arg] << ": unexpected output frame count\n"; return 1; }
        const int checked = std::min(filter.T, block);
        double max_error = 0.0;
        for (int t = 0; t < checked; ++t) {
            for (int p = 0; p < filter.L; ++p) {
                const size_t frame = static_cast<size_t>(t) * filter.L + p;
                const double expected = 0.5 * filter.c[static_cast<size_t>(p) * filter.T + t];
                max_error = std::max(max_error, std::fabs(output[2U * frame] - expected));
                max_error = std::max(max_error, std::fabs(output[2U * frame + 1U] - expected));
            }
        }
        if (max_error > 2e-12) {
            std::cerr << argv[arg] << ": runtime impulse mismatch, max_error=" << max_error << "\n"; return 1;
        }
        double phase_sum_error = 0.0, max_phase_l1 = 0.0;
        for (int p = 0; p < filter.L; ++p) {
            double sum = 0.0, l1 = 0.0;
            for (int t = 0; t < filter.T; ++t) {
                const double v = filter.c[static_cast<size_t>(p) * filter.T + t];
                if (!std::isfinite(v)) { std::cerr << argv[arg] << ": non-finite coefficient\n"; return 1; }
                sum += v; l1 += std::fabs(v);
            }
            phase_sum_error = std::max(phase_sum_error, std::fabs(sum - 1.0));
            max_phase_l1 = std::max(max_phase_l1, l1);
        }
        if (phase_sum_error > 0.01) { std::cerr << argv[arg] << ": phase DC sum out of bounds\n"; return 1; }
        std::cout << filter.name << " PASS L=" << filter.L << " T=" << filter.T
                  << " phase=" << filter.phase << " max_phase_L1=" << max_phase_l1
                  << " runtime_impulse_max_error=" << max_error << "\n";
    }
    return 0;
}
