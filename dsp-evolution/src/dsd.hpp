// ChronAura 2.2 - motore DSD di riferimento OFFLINE (C++17, senza ALSA).
// Ingresso: double stereo a 352.8 kHz (CAF x8) o 705.6 kHz (CAF x16).
// Catena: cascata di interpolatori half-band 2x -> modulatore 1-bit EF di 2° ordine.
// L'uscita è un bit per byte e NON è ancora un formato di trasporto ALSA/DoP/DSF.
#pragma once
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <string>
#include <vector>

namespace ca {

struct DsdRate {
    int hz = 0;
    const char* name = "";
};

inline DsdRate dsd_rate_from_hz(int hz) {
    switch (hz) {
        case 2822400:  return {hz, "DSD64"};
        case 5644800:  return {hz, "DSD128"};
        case 11289600: return {hz, "DSD256"};
        case 22579200: return {hz, "DSD512"};
        default:       return {};
    }
}

inline double bessel_i0(double x) {
    // Serie convergente per i beta usati dal filtro Kaiser (beta=8.6).
    double sum = 1.0, term = 1.0;
    const double y = x * x * 0.25;
    for (int k = 1; k < 80; ++k) {
        term *= y / (double(k) * double(k));
        sum += term;
        if (term < sum * 1e-16) break;
    }
    return sum;
}

class Halfband2x {
public:
    static constexpr int TAPS = 127;

    Halfband2x() { design(); }

    // Interpolazione causale 2x. L'uscita include il transitorio iniziale;
    // il ritardo è deterministico e viene misurato/documentato dal test.
    void process(const std::vector<double>& in, std::vector<double>& out) const {
        // Lunghezza della convoluzione completa: sequenza zero-stuffed (2N-1)
        // convoluta con FIR di 127 tap -> 2N+125 campioni.
        out.assign(in.empty() ? 0 : (2 * in.size() + TAPS - 2), 0.0);
        for (size_t m = 0; m < out.size(); ++m) {
            const int phase = int(m & 1U);
            const int q = int(m >> 1);
            const auto& hp = poly_[phase];
            double acc = 0.0;
            const int j0 = std::max(0, q - int(in.size()) + 1);
            const int j1 = std::min<int>(int(hp.size()) - 1, q);
            for (int j = j0; j <= j1; ++j)
                acc += hp[(size_t)j] * in[(size_t)(q - j)];
            out[m] = acc;
        }
    }

    const std::vector<double>& taps() const { return h_; }

private:
    void design() {
        h_.resize(TAPS);
        const double beta = 8.6;
        const double denom = bessel_i0(beta);
        const double mid = (TAPS - 1) * 0.5;
        double sum = 0.0;
        for (int n = 0; n < TAPS; ++n) {
            const double r = n - mid;
            const double sinc = (std::fabs(r) < 1e-14) ? 1.0 : std::sin(0.5 * M_PI * r) / (0.5 * M_PI * r);
            const double z = (2.0 * n / (TAPS - 1)) - 1.0;
            const double win = bessel_i0(beta * std::sqrt(std::max(0.0, 1.0 - z * z))) / denom;
            h_[(size_t)n] = 0.5 * sinc * win; // 2*fc, fc=0.25 cicli/campione
            sum += h_[(size_t)n];
        }
        // Guadagno 2 per compensare l'inserimento degli zeri.
        const double scale = 2.0 / sum;
        for (double& v : h_) v *= scale;
        for (int p = 0; p < 2; ++p) {
            for (int n = p; n < TAPS; n += 2) {
                // Gli zeri teorici della half-band vengono eliminati numericamente.
                if (std::fabs(h_[(size_t)n]) > 1e-14) poly_[p].push_back(h_[(size_t)n]);
                else poly_[p].push_back(0.0);
            }
        }
    }

    std::vector<double> h_;
    std::vector<double> poly_[2];
};

class DsdModulator2 {
public:
    // Error-feedback: NTF = (1-z^-1)^2. Prototipo conservativo, non un
    // modulatore finale certificato per ogni segnale/ampiezza.
    bool process(const std::vector<double>& in, std::vector<uint8_t>& bits,
                 std::string& err, double& max_state) {
        e1_ = e2_ = 0.0;
        bits.resize(in.size());
        max_state = 0.0;
        for (size_t i = 0; i < in.size(); ++i) {
            const double x = in[i];
            if (!std::isfinite(x) || std::fabs(x) > 0.90) {
                err = "ingresso DSD non valido o oltre 0.90 FS al campione " + std::to_string(i);
                bits.clear(); return false;
            }
            const double v = x - 2.0 * e1_ + e2_;
            const double y = (v >= 0.0) ? 1.0 : -1.0;
            const double e = y - v;
            e2_ = e1_;
            e1_ = e;
            max_state = std::max(max_state, std::max(std::fabs(v), std::max(std::fabs(e1_), std::fabs(e2_))));
            if (!std::isfinite(max_state) || max_state > 64.0) {
                err = "modulatore DSD fuori dal limite di stato al campione " + std::to_string(i);
                bits.clear(); return false;
            }
            bits[i] = (y > 0.0) ? 1U : 0U; // 1=+1, 0=-1; un bit per byte
        }
        return true;
    }
private:
    double e1_ = 0.0, e2_ = 0.0;
};

struct DsdOfflineResult {
    int input_rate = 0;
    int output_rate = 0;
    int interpolation_stages = 0;
    int group_delay_output_samples = 0;
    double max_state_l = 0.0, max_state_r = 0.0;
    std::vector<uint8_t> left_bits, right_bits; // unpacked: 0/1 per byte
};

class DsdOfflineEncoder {
public:
    bool encode(const std::vector<double>& left, const std::vector<double>& right,
                int input_rate, int output_rate, DsdOfflineResult& result,
                std::string& err) const {
        if (left.empty() || left.size() != right.size()) {
            err = "ingressi stereo vuoti o di lunghezza diversa"; return false;
        }
        if (input_rate <= 0 || output_rate <= input_rate || output_rate % input_rate != 0) {
            err = "rapporto di conversione DSD non valido"; return false;
        }
        const int ratio = output_rate / input_rate;
        if ((ratio & (ratio - 1)) != 0 || ratio > 64) {
            err = "il rapporto di interpolazione deve essere una potenza di 2 fino a 64"; return false;
        }
        const DsdRate known = dsd_rate_from_hz(output_rate);
        if (known.hz == 0) { err = "frequenza DSD non supportata"; return false; }

        std::vector<double> l = left, r = right, next_l, next_r;
        Halfband2x hb;
        int stages = 0;
        for (int f = 1; f < ratio; f *= 2) {
            hb.process(l, next_l); hb.process(r, next_r);
            l.swap(next_l); r.swap(next_r);
            ++stages;
        }
        DsdModulator2 ml, mr;
        DsdOfflineResult tmp;
        tmp.input_rate = input_rate; tmp.output_rate = output_rate;
        tmp.interpolation_stages = stages;
        tmp.group_delay_output_samples = 63 * (ratio - 1);
        if (!ml.process(l, tmp.left_bits, err, tmp.max_state_l)) return false;
        if (!mr.process(r, tmp.right_bits, err, tmp.max_state_r)) return false;
        result = std::move(tmp);
        return true;
    }
};

} // namespace ca
