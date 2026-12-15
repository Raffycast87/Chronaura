#include <algorithm>
#include <cmath>
#include <iostream>
#include "../src/dsp.hpp"

static bool run_case(double injected_ppm) {
    constexpr double fs = 44100.0;
    constexpr double dt = 0.01;           // FIFO observation at 100 Hz
    constexpr int update_div = 10;        // PI update at 10 Hz
    constexpr double duration_s = 300.0;
    constexpr double ripple_frames = 20.0;
    ca::DriftCtl ctl(30.0, 1000.0, 3.0);
    double fill = 4096.0;
    ctl.start(4096.0, 4.0);
    double min_ratio = 2.0, max_ratio = 0.0;
    for (int i = 0; i < static_cast<int>(duration_s / dt); ++i) {
        const double t = i * dt;
        const double observed = fill + ripple_frames * std::sin(2.0 * 3.14159265358979323846 * 5.0 * t);
        ctl.observe(observed, dt);
        if ((i + 1) % update_div == 0) ctl.update(fs, dt * update_div);
        fill += (injected_ppm * 1e-6 - (ctl.ratio() - 1.0)) * fs * dt;
        if (t >= 180.0) {
            min_ratio = std::min(min_ratio, ctl.ratio());
            max_ratio = std::max(max_ratio, ctl.ratio());
        }
    }
    const double measured_ppm = (ctl.ratio() - 1.0) * 1e6;
    const double ripple_ppm = (max_ratio - min_ratio) * 1e6;
    const bool ok = std::fabs(measured_ppm - injected_ppm) < 5.0 && ripple_ppm < 10.0 && !ctl.saturated();
    if (!ok) {
        std::cerr << "DriftCtl " << injected_ppm << " ppm: settled=" << measured_ppm
                  << " ppm, residual ripple=" << ripple_ppm << " ppm, saturated=" << ctl.saturated() << "\n";
    }
    return ok;
}

int main() {
    if (!run_case(250.0) || !run_case(-250.0)) return 1;
    std::cout << "PASS DriftCtl: tracks +/-250 ppm slow drift; 5 Hz / 20-frame FIFO ripple remains below 10 ppm ratio excursion\n";
    return 0;
}
