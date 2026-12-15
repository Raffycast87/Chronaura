#include "dsp.hpp"
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <iostream>
#include <limits>

int main() {
    ca::RealtimePeakLimiter limiter;
    if (!limiter.configure(705600.0, -1.0, 80.0)) return 1;
    const double ceiling = std::pow(10.0, -1.0 / 20.0);
    double max_peak = 0.0;
    for (int i = 0; i < 200000; ++i) {
        double l = (i % 997 < 40) ? 1.75 * std::sin(i * 0.17) : 0.62 * std::sin(i * 0.013);
        double r = (i % 991 < 55) ? -1.35 * std::cos(i * 0.11) : 0.58 * std::cos(i * 0.017);
        limiter.process(l, r);
        const double peak = std::max(std::fabs(l), std::fabs(r));
        if (!std::isfinite(peak) || peak > ceiling + 1e-12) {
            std::cerr << "ceiling violation at " << i << ": " << peak << " > " << ceiling << '\n';
            return 2;
        }
        max_peak = std::max(max_peak, peak);
    }
    if (limiter.reduced_samples() == 0 || limiter.max_reduction_db() < 1.0) return 3;

    // Release must recover to unity after a sufficiently long low-level interval.
    for (int i = 0; i < 500000; ++i) { double l = 0.1, r = -0.1; limiter.process(l, r); }
    if (limiter.gain() < 0.999) return 4;

    // Non-finite input fails closed; the following finite sample must recover safely.
    double nan = std::numeric_limits<double>::quiet_NaN(), finite = 0.25;
    limiter.process(nan, finite);
    if (nan != 0.0 || finite != 0.0) return 5;
    double l = 0.25, r = -0.25; limiter.process(l, r);
    if (!std::isfinite(l) || !std::isfinite(r) || std::max(std::fabs(l), std::fabs(r)) > ceiling + 1e-12) return 6;

    ca::RealtimePeakLimiter invalid;
    if (invalid.configure(0.0, -1.0, 80.0) || invalid.configure(48000.0, 1.0, 80.0) ||
        invalid.configure(48000.0, -1.0, 1.0)) return 7;
    std::cout << "PASS realtime_peak_limiter ceiling=" << ceiling
              << " reduced_samples=" << limiter.reduced_samples()
              << " max_reduction_db=" << limiter.max_reduction_db()
              << " max_observed_peak=" << max_peak << '\n';
    return 0;
}
