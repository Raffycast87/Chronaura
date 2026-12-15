// ChronAura DSD-180 Lab - Step 5 FIR look-ahead experiment
// Offline experimental pruned-tree/look-ahead 1-bit sigma-delta modulator.
// NOT production code. No ALSA, no realtime guarantees.
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <limits>
#include <string>
#include <vector>

namespace {
constexpr double PI = 3.1415926535897932384626433832795;
constexpr int MAX_ORDER = 8;
constexpr int MAX_HORIZON = 12;

struct Node {
    std::array<double, MAX_ORDER> eh{};
    std::array<double, MAX_ORDER> hh{};
    double lp1 = 0.0;
    double lp2 = 0.0;
    double cost = 0.0;
    std::array<int8_t, MAX_HORIZON> path{};
};

static double choose(int n, int k) {
    double v = 1.0;
    for (int i = 1; i <= k; ++i) v *= double(n - i + 1) / double(i);
    return v;
}

// Exact rational NTF: ((1-z^-1)/(1-p z^-1))^order.
// H(z)=1-NTF(z) is implemented as an IIR error-feedback filter.
static void make_ntf(int order, double peak, double& p_out,
                     std::array<double, MAX_ORDER + 1>& a,
                     std::array<double, MAX_ORDER + 1>& c) {
    // FIR NTF = (peak / 2^L) * (1-z^-1)^L. No recursive NTF poles.
    p_out = 0.0;
    const double scale = peak / std::pow(2.0, order);
    for (int k = 0; k <= order; ++k) {
        const double bk = scale * choose(order, k) * ((k & 1) ? -1.0 : 1.0);
        a[k] = 0.0;
        c[k] = -bk;
    }
}

static double input_at(size_t n, int fs, double amp) {
    return amp * std::sin(2.0 * PI * 1000.0 * double(n) / double(fs));
}

static double step(const double x, int8_t y,
                   const std::array<double, MAX_ORDER + 1>& a,
                   const std::array<double, MAX_ORDER + 1>& c,
                   int order, Node& s, double alpha) {
    double h = 0.0;
    for (int k = 1; k <= order; ++k)
        h += c[k] * s.eh[k - 1] - a[k] * s.hh[k - 1];
    const double v = x - h;
    const double e = double(y) - v;
    for (int k = order - 1; k > 0; --k) {
        s.eh[k] = s.eh[k - 1];
        s.hh[k] = s.hh[k - 1];
    }
    s.eh[0] = e;
    s.hh[0] = h;
    s.lp1 = alpha * s.lp1 + (1.0 - alpha) * e;
    s.lp2 = alpha * s.lp2 + (1.0 - alpha) * s.lp1;
    return e;
}

static int8_t causal_step(double x,
                          const std::array<double, MAX_ORDER + 1>& a,
                          const std::array<double, MAX_ORDER + 1>& c,
                          int order, Node& s, double alpha) {
    double h = 0.0;
    for (int k = 1; k <= order; ++k)
        h += c[k] * s.eh[k - 1] - a[k] * s.hh[k - 1];
    const double v = x - h;
    const int8_t y = v >= 0.0 ? 1 : -1;
    step(x, y, a, c, order, s, alpha);
    return y;
}

static int8_t lookahead_step(size_t n, int fs, double amp,
                             const std::array<double, MAX_ORDER + 1>& a,
                             const std::array<double, MAX_ORDER + 1>& c,
                             int order, const Node& actual,
                             int beam_width, int horizon, double alpha) {
    std::vector<Node> beam(1, actual);
    for (int depth = 0; depth < horizon; ++depth) {
        std::vector<Node> expanded;
        expanded.reserve(beam.size() * 2);
        const double x = input_at(n + size_t(depth), fs, amp);
        for (const Node& parent : beam) {
            for (int bit : {-1, 1}) {
                Node child = parent;
                const double e = step(x, static_cast<int8_t>(bit), a, c, order, child, alpha);
                double state_energy = 0.0;
                for (int k = 0; k < order; ++k)
                    state_energy += child.eh[k] * child.eh[k] + child.hh[k] * child.hh[k];
                child.cost += child.lp2 * child.lp2 + 1.0e-3 * e * e + 1.0e-5 * state_energy;
                child.path[depth] = static_cast<int8_t>(bit);
                expanded.push_back(std::move(child));
            }
        }
        const size_t keep = std::min<size_t>(size_t(beam_width), expanded.size());
        std::partial_sort(expanded.begin(), expanded.begin() + keep, expanded.end(),
            [](const Node& lhs, const Node& rhs) { return lhs.cost < rhs.cost; });
        expanded.resize(keep);
        beam.swap(expanded);
    }
    return beam.front().path[0];
}
}

int main(int argc, char** argv) {
    if (argc < 8 || argc > 9) {
        std::fprintf(stderr, "uso: dsd_fir_lookahead_lab <rate 2822400|11289600|22579200> <ordine 2..8> <NTF_Hinf 1.0..2.0> <amp 0..0.7> <durata_s <=0.1> <beam 1..32> <horizon 1..12> [out.raw]\n");
        return 2;
    }
    const int fs = std::atoi(argv[1]);
    const int order = std::atoi(argv[2]);
    const double peak = std::atof(argv[3]);
    const double amp = std::atof(argv[4]);
    const double duration = std::atof(argv[5]);
    const int beam_width = std::atoi(argv[6]);
    const int horizon = std::atoi(argv[7]);
    const std::string out = argc == 9 ? argv[8] : "";
    if ((fs != 2822400 && fs != 11289600 && fs != 22579200) || order < 2 || order > 8 ||
        !std::isfinite(peak) || peak < 1.0 || peak > 2.0 ||
        !std::isfinite(amp) || amp < 0.0 || amp > 0.7 ||
        !std::isfinite(duration) || duration <= 0.0 || duration > 0.1 ||
        beam_width < 1 || beam_width > 32 || horizon < 1 || horizon > MAX_HORIZON) {
        std::fprintf(stderr, "parametri fuori intervallo\n"); return 2;
    }
    double p = 0.0;
    std::array<double, MAX_ORDER + 1> a{}, c{};
    make_ntf(order, peak, p, a, c);
    const double alpha = std::exp(-2.0 * PI * 20000.0 / double(fs));
    const size_t count = static_cast<size_t>(std::llround(double(fs) * duration));
    Node state;
    std::vector<int8_t> bits;
    bits.reserve(count);
    double max_state = 0.0;
    for (size_t n = 0; n < count; ++n) {
        int8_t y;
        if (beam_width == 1 && horizon == 1)
            y = causal_step(input_at(n, fs, amp), a, c, order, state, alpha);
        else {
            y = lookahead_step(n, fs, amp, a, c, order, state, beam_width, horizon, alpha);
            step(input_at(n, fs, amp), y, a, c, order, state, alpha);
        }
        for (int k = 0; k < order; ++k) max_state = std::max({max_state, std::fabs(state.eh[k]), std::fabs(state.hh[k])});
        if (!std::isfinite(max_state) || max_state > 1.0e8) {
            std::fprintf(stderr, "DIVERGENZA al campione %zu, stato massimo %.9g\n", n, max_state);
            return 1;
        }
        bits.push_back(y);
    }
    if (!out.empty()) {
        std::ofstream f(out, std::ios::binary);
        f.write(reinterpret_cast<const char*>(bits.data()), static_cast<std::streamsize>(bits.size()));
        if (!f) { std::fprintf(stderr, "errore scrittura bitstream\n"); return 3; }
    }
    std::printf("rate=%d order=%d FIR_NTF_Hinf=%.3f p=%.9f amp=%.4f duration=%.6f beam=%d horizon=%d samples=%zu stable=yes max_error_state=%.6g\n",
                fs, order, peak, p, amp, duration, beam_width, horizon, bits.size(), max_state);
    return 0;
}
