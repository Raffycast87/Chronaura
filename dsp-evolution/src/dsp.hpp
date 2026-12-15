// ChronAura v2 - nucleo DSP (nessun I/O, nessuna dipendenza da ALSA). C++17.
//
// Catena:  S16 stereo -> [EQ opzionale, double] -> FIR polifase Lx -> [ASRC 12 punti]
//          -> guadagno/fade -> quantizzazione (TPDF, lrint) -> S32 (24 o 32 bit)
//
// Il DAC e' il master del clock: l'ASRC assorbe la differenza fra il clock della
// scheda di acquisizione e quello del DAC (di norma +-100 ppm), controllato da un PI
// sul livello del buffer. Con drift=off il percorso e' il solo FIR (nessun ASRC).
#pragma once
#include <algorithm>
// MSVC x64 guarantees SSE2 but does not define GCC's __SSE2__ macro.
// Keep one explicit project feature macro so the Windows Engine does not
// silently fall back to scalar DSP on an otherwise SSE2-capable x64 target.
#if defined(__SSE2__) || defined(_M_X64) || defined(_M_AMD64) || (defined(_M_IX86_FP) && _M_IX86_FP >= 2)
#define CHRONAURA_HAS_SSE2 1
#include <emmintrin.h>
#else
#define CHRONAURA_HAS_SSE2 0
#endif
#include <array>
#include <atomic>
#include <memory>
#include <mutex>
#include <cmath>
#include <chrono>
#include <cfenv>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <sstream>
#include <string>
#include <random>
#include <type_traits>
#include <vector>

namespace ca {

constexpr double PI = 3.14159265358979323846;

// ------------------------------------------------------------------ filtro (.caf)
struct Filter {
    int L = 0, T = 0, fs_in = 0, phase = 0;  // phase: 0 lineare, 1 minima
    std::vector<double> c;                    // [p*T + t], somma per fase = 1
    std::string name, path;                   // impostati da load()
    // ritardo = baricentro dell'energia della risposta all'impulso (= (N-1)/2 per fase lineare): CALCOLATO dai coefficienti
    double centroid_delay_ms() const {
        double s1 = 0, e = 0;
        for (int p = 0; p < L; p++) for (int t = 0; t < T; t++) { double v = c[(size_t)p * T + t]; s1 += ((double)t * L + p) * v * v; e += v * v; }
        return e > 0 ? s1 / e / ((double)fs_in * L) * 1e3 : 0.0;
    }

    bool load_bytes(const std::vector<unsigned char>& raw, const std::string& source_path, std::string& err) {
        path = source_path;
        size_t k = source_path.find_last_of("/\\");
        name = k == std::string::npos ? source_path : source_path.substr(k + 1);
        if (raw.size() < 28 || raw.size() > 50'000'000 || std::memcmp(raw.data(), "CAF1", 4) != 0) {
            err = "intestazione o dimensione CAF non valida: " + source_path; return false;
        }
        uint32_t h[6]{}; std::memcpy(h, raw.data() + 4, sizeof(h));
        if (h[0] != 1 || h[5] != 0) { err = "versione o campi riservati CAF non validi"; return false; }
        L = static_cast<int>(h[1]); T = static_cast<int>(h[2]); fs_in = static_cast<int>(h[3]); phase = static_cast<int>(h[4]);
        if (L < 2 || L > 64 || T < 8 || T > 8192 || (T % 8) || fs_in < 8000 || fs_in > 192000 || phase < 0 || phase > 1) {
            err = "parametri del filtro fuori range"; return false;
        }
        const size_t count = static_cast<size_t>(L) * static_cast<size_t>(T);
        if (raw.size() != 28 + count * sizeof(double)) { err = "dimensione CAF non coerente con L×T"; return false; }
        c.resize(count);
        std::memcpy(c.data(), raw.data() + 28, count * sizeof(double));
        for (int p = 0; p < L; p++) {
            double sum = 0;
            for (int t = 0; t < T; t++) {
                const double value = c[static_cast<size_t>(p) * T + t];
                if (!std::isfinite(value)) { err = "coefficiente non finito"; return false; }
                sum += value;
            }
            if (std::fabs(sum - 1.0) > 0.01) { err = "somma di fase diversa da 1 (fase " + std::to_string(p) + ")"; return false; }
        }
        return true;
    }

    bool load(const std::string& source_path, std::string& err) {
        std::ifstream in(source_path, std::ios::binary);
        if (!in) { err = "impossibile aprire " + source_path; return false; }
        in.seekg(0, std::ios::end); const auto end = in.tellg();
        if (end < 0 || static_cast<uint64_t>(end) > 50'000'000ULL) { err = "CAF oltre il limite"; return false; }
        in.seekg(0, std::ios::beg);
        std::vector<unsigned char> raw(static_cast<size_t>(end));
        if (!raw.empty()) in.read(reinterpret_cast<char*>(raw.data()), static_cast<std::streamsize>(raw.size()));
        if (!in && !raw.empty()) { err = "file filtro troncato"; return false; }
        return load_bytes(raw, source_path, err);
    }
};

// ------------------------------------------------------------------ EQ opzionale
struct Biquad {
    double b0 = 1, b1 = 0, b2 = 0, a1 = 0, a2 = 0;
    double z1[2] = {0, 0}, z2[2] = {0, 0};
    inline double run(int ch, double x) {  // forma diretta II trasposta, riferimento scalare
        double y = b0 * x + z1[ch];
        z1[ch] = b1 * x - a1 * y + z2[ch];
        z2[ch] = b2 * x - a2 * y;
        return y;
    }
    // Due canali indipendenti nelle due lane SSE2. Ogni lane conserva lo stesso
    // ordine di arrotondamento del percorso scalare; non usa FMA ne' fast-math.
    inline void run_stereo(double& left, double& right) noexcept {
#if CHRONAURA_HAS_SSE2
        const __m128d x = _mm_set_pd(right, left);
        const __m128d z1v = _mm_loadu_pd(z1);
        const __m128d z2v = _mm_loadu_pd(z2);
        const __m128d y = _mm_add_pd(_mm_mul_pd(_mm_set1_pd(b0), x), z1v);
        const __m128d next_z1 = _mm_add_pd(
            _mm_sub_pd(_mm_mul_pd(_mm_set1_pd(b1), x), _mm_mul_pd(_mm_set1_pd(a1), y)), z2v);
        const __m128d next_z2 = _mm_sub_pd(_mm_mul_pd(_mm_set1_pd(b2), x), _mm_mul_pd(_mm_set1_pd(a2), y));
        _mm_storeu_pd(z1, next_z1);
        _mm_storeu_pd(z2, next_z2);
        alignas(16) double out[2];
        _mm_store_pd(out, y);
        left = out[0]; right = out[1];
#else
        left = run(0, left);
        right = run(1, right);
#endif
    }
    void reset_state() noexcept { z1[0] = z1[1] = z2[0] = z2[1] = 0.0; }
    double mag(double w) const {
        double nr = b0 + b1 * std::cos(w) + b2 * std::cos(2 * w), ni = -(b1 * std::sin(w) + b2 * std::sin(2 * w));
        double dr = 1 + a1 * std::cos(w) + a2 * std::cos(2 * w), di = -(a1 * std::sin(w) + a2 * std::sin(2 * w));
        return std::sqrt((nr * nr + ni * ni) / (dr * dr + di * di));
    }
};

struct EqBand { std::string type; double f, gain_db, q; };   // q = Q (peaking/highpass) oppure S (highshelf)
struct EqChain {
    std::vector<Biquad> bq;
    std::vector<EqBand> bands;      // descrizione dei parametri (stessi usati per costruire i biquad)
    std::string name;
    // risposta analitica (dB) calcolata dai coefficienti REALMENTE caricati: non e' una misura
    void reset_state() noexcept { for (auto& band : bq) band.reset_state(); }
    std::vector<double> curve_db(const std::vector<double>& freqs, double fs) const {
        std::vector<double> o;
        for (double f : freqs) { double g = 1; for (auto& b : bq) g *= b.mag(2 * PI * f / fs); o.push_back(20 * std::log10(g)); }
        return o;
    }
    static Biquad peaking(double f, double gdb, double Q, double fs) {
        Biquad b; double A = std::pow(10.0, gdb / 40.0), w = 2 * PI * f / fs, al = std::sin(w) / (2 * Q), c = std::cos(w);
        double a0 = 1 + al / A;
        b.b0 = (1 + al * A) / a0; b.b1 = -2 * c / a0; b.b2 = (1 - al * A) / a0; b.a1 = -2 * c / a0; b.a2 = (1 - al / A) / a0;
        return b;
    }
    static Biquad highpass(double f, double Q, double fs) {
        Biquad b; double w = 2 * PI * f / fs, al = std::sin(w) / (2 * Q), c = std::cos(w), a0 = 1 + al;
        b.b0 = (1 + c) / 2 / a0; b.b1 = -(1 + c) / a0; b.b2 = (1 + c) / 2 / a0; b.a1 = -2 * c / a0; b.a2 = (1 - al) / a0;
        return b;
    }
    static Biquad highshelf(double f, double gdb, double S, double fs) {
        Biquad b; double A = std::pow(10.0, gdb / 40.0), w = 2 * PI * f / fs, sw = std::sin(w), cw = std::cos(w);
        double al = sw / 2 * std::sqrt((A + 1 / A) * (1 / S - 1) + 2), sq = 2 * std::sqrt(A) * al;
        double a0 = (A + 1) - (A - 1) * cw + sq;
        b.b0 = A * ((A + 1) + (A - 1) * cw + sq) / a0; b.b1 = -2 * A * ((A - 1) + (A + 1) * cw) / a0;
        b.b2 = A * ((A + 1) + (A - 1) * cw - sq) / a0; b.a1 = 2 * ((A - 1) - (A + 1) * cw) / a0;
        b.a2 = ((A + 1) - (A - 1) * cw - sq) / a0;
        return b;
    }
    // CAEQ1: formato testuale limitato generato dal Virtual DAC Lab. Non esegue codice.
    // Sintassi: CHRONAURAEQ, version=1, sample_rate=..., band=type,f,gain,Q.
    bool load_caeq(const std::string& path, double fs, std::string& err) {
        std::ifstream in(path);
        if (!in) { err = "impossibile aprire EQ CAEQ: " + path; return false; }
        std::string line;
        if (!std::getline(in, line) || line != "CHRONAURAEQ") { err = "header CAEQ non valido"; return false; }
        std::string loaded_name = "custom-caeq";
        int sample_rate = 0; int count = 0; bool saw_version = false; bool saw_rate = false;
        std::vector<Biquad> next_bq;
        std::vector<EqBand> next_bands;
        while (std::getline(in, line)) {
            if (line.empty() || line[0] == '#') continue;
            const auto eq = line.find('=');
            if (eq == std::string::npos) { err = "riga CAEQ non valida"; return false; }
            const std::string key = line.substr(0, eq), value = line.substr(eq + 1);
            if (key == "version") { if (value != "1" || saw_version) { err = "versione CAEQ non supportata o duplicata"; return false; } saw_version = true; }
            else if (key == "name") { if (value.size() < 3 || value.size() > 80) { err = "nome CAEQ non valido"; return false; } loaded_name = value; }
            else if (key == "sample_rate") {
                size_t used = 0;
                try { sample_rate = std::stoi(value, &used); } catch (...) { err = "sample_rate CAEQ non valido"; return false; }
                if (used != value.size() || saw_rate) { err = "sample_rate CAEQ non valido o duplicato"; return false; }
                saw_rate = true;
            } else if (key == "source") { if (value.size() > 180) { err = "provenienza CAEQ troppo lunga"; return false; } }
            else if (key == "band") {
                std::istringstream ss(value); std::string type, sf, sg, sq;
                if (!std::getline(ss, type, ',') || !std::getline(ss, sf, ',') || !std::getline(ss, sg, ',') || !std::getline(ss, sq, ',')) {
                    err = "banda CAEQ incompleta"; return false;
                }
                double f=0, gain=0, q=0;
                size_t uf=0, ug=0, uq=0;
                try { f=std::stod(sf,&uf); gain=std::stod(sg,&ug); q=std::stod(sq,&uq); } catch (...) { err = "coefficiente CAEQ non numerico"; return false; }
                if (uf!=sf.size() || ug!=sg.size() || uq!=sq.size()) { err = "coefficiente CAEQ contiene testo residuo"; return false; }
                if (next_bq.size() >= 12 || !std::isfinite(f) || !std::isfinite(gain) || !std::isfinite(q) ||
                    f < 10.0 || f > std::min(20000.0, fs * 0.45) || q < 0.25 || q > 8.0 || gain < -12.0 || gain > 12.0) {
                    err = "parametri banda CAEQ fuori range"; return false;
                }
                Biquad b;
                if (type == "peaking") b = peaking(f, gain, q, fs);
                else if (type == "highpass" && std::fabs(gain) < 1e-9) b = highpass(f, q, fs);
                else if (type == "highshelf") b = highshelf(f, gain, q, fs);
                else { err = "tipo banda CAEQ non supportato"; return false; }
                if (!(std::fabs(b.a2) < 1.0 && 1.0 + b.a1 + b.a2 > 0.0 && 1.0 - b.a1 + b.a2 > 0.0)) {
                    err = "biquad CAEQ non stabile"; return false;
                }
                next_bq.push_back(b); next_bands.push_back({type, f, gain, q}); ++count;
            } else { err = "chiave CAEQ sconosciuta: " + key; return false; }
        }
        if (!saw_version || !saw_rate || sample_rate != (int)fs) { err = "sample rate/versione CAEQ assenti o diversi dal sample rate di ingresso"; return false; }
        if (count == 0) { err = "CAEQ senza bande"; return false; }
        bq.swap(next_bq); bands.swap(next_bands); name = loaded_name; err.clear(); return true;
    }

    // Q Acoustics 3020i ASR/Amir: coefficienti storici conservati; alias "amir" per compatibilita'.
    bool preset(const std::string& name, double fs) {
        bq.clear(); bands.clear(); this->name.clear();
        if (name == "q-acoustics-3020i-asr-amir" || name == "amir") {
            bq.push_back(highpass(30.0, 0.707, fs));        bands.push_back({"highpass", 30.0, 0.0, 0.707});
            bq.push_back(peaking(65.0, 1.5, 0.8, fs));      bands.push_back({"peaking", 65.0, 1.5, 0.8});
            bq.push_back(peaking(2800.0, 2.5, 1.2, fs));    bands.push_back({"peaking", 2800.0, 2.5, 1.2});
            bq.push_back(highshelf(12000.0, -0.8, 1.0, fs)); bands.push_back({"highshelf", 12000.0, -0.8, 1.0});
            this->name = "q-acoustics-3020i-asr-amir";
            return true;
        }
        return false;
    }
    double max_boost_db(double fs) const {  // massimo guadagno 20 Hz - 20 kHz
        double m = 0;
        for (int i = 0; i <= 400; i++) {
            double f = 20.0 * std::pow(1000.0, i / 400.0), g = 1;
            for (auto& b : bq) g *= b.mag(2 * PI * f / fs);
            m = std::max(m, 20 * std::log10(g));
        }
        return m;
    }
};

// ------------------------------------------------------------------ PCM Direct primitive: no FIR, no modulator, S16 input/output.
// Dsp::process_s16 always selects strict memcpy; callers that explicitly select
// an EQ or ASRC use the sample-changing branches below instead.
// ASRC: 128 taps / 1024 phases, fixed table built once before real-time start; ratio
// updates touch only the read cursor. Stereo is accumulated as an SSE2 two-lane vector.
class DirectPcmPath {
public:
    static constexpr int TAPS = 128;
    static constexpr int PHASES = 1024;
    static constexpr int LEFT = 63;
    static constexpr int RIGHT = 64;

    bool init(int max_frames, bool asrc_enabled, std::string& err) {
        if (max_frames <= 0 || max_frames > 8192) { err = "Direct Path: dimensione blocco non valida"; return false; }
        max_frames_ = max_frames;
        scratch_l_.assign((size_t)max_frames_, 0.0);
        scratch_r_.assign((size_t)max_frames_, 0.0);
        buf_.assign(16384U * 2U, 0.0); // interleaved L/R, contiguous for SSE2 loads
        coeff_.assign((size_t)PHASES * TAPS, 0.0);
        asrc_ready_ = asrc_enabled;
        ratio_ = 1.0;
        reset();
        if (asrc_ready_) build_coefficients();
        err.clear();
        return true;
    }

    void reset() noexcept {
        count_ = LEFT;
        pos_ = (double)LEFT;
        if (!buf_.empty()) std::fill(buf_.begin(), buf_.begin() + (size_t)LEFT * 2U, 0.0);
    }

    void set_ratio(double ratio) noexcept {
        if (!std::isfinite(ratio)) ratio = 1.0;
        ratio_ = std::max(0.999, std::min(1.001, ratio));
    }

    int process(const int16_t* in, int n, int16_t* out,
                EqChain& eq, bool eq_on, bool asrc_on, double ratio) {
        if (!in || !out || n < 0 || n > max_frames_) return 0;
        if (n == 0) return 0;
        if (!eq_on && !asrc_on) {
            std::memcpy(out, in, (size_t)n * 2U * sizeof(int16_t));
            return n; // exact S16 words: no float conversion, gain, dither, fade or quantizer
        }

        // Direct EQ is selected at startup; live toggles are rejected by the control plane.
        for (int i = 0; i < n; ++i) {
            const double x0 = (double)in[2 * i] * (1.0 / 32768.0);
            const double x1 = (double)in[2 * i + 1] * (1.0 / 32768.0);
            double y0 = x0, y1 = x1;
            if (eq_on) for (auto& b : eq.bq) b.run_stereo(y0, y1);
            scratch_l_[i] = eq_on ? y0 : x0;
            scratch_r_[i] = eq_on ? y1 : x1;
        }

        if (!asrc_on) {
            for (int i = 0; i < n; ++i) {
                out[2 * i] = quant_s16(scratch_l_[i]);
                out[2 * i + 1] = quant_s16(scratch_r_[i]);
            }
            return n;
        }
        if (!asrc_ready_) return 0;

        set_ratio(ratio);
        if (count_ + n + RIGHT + 1 >= (int)(buf_.size() / 2U)) compact_all();
        if (count_ + n + RIGHT + 1 >= (int)(buf_.size() / 2U)) return 0;
        for (int i = 0; i < n; ++i) {
            const size_t dst = (size_t)(count_ + i) * 2U;
            buf_[dst] = scratch_l_[i];
            buf_[dst + 1U] = scratch_r_[i];
        }
        count_ += n;

        int produced = 0;
        const int limit = max_frames_ + 64;
        while (produced < limit) {
            const int center = (int)std::floor(pos_);
            if (center + RIGHT >= count_) break;
            const double frac = pos_ - (double)center;
            int phase = (int)std::llround(frac * PHASES);
            if (phase >= PHASES) phase = PHASES - 1;
            if (phase < 0) phase = 0;
            const double* c = coeff_.data() + (size_t)phase * TAPS;
            const int base = center - LEFT;
#if CHRONAURA_HAS_SSE2
            __m128d a0 = _mm_setzero_pd(), a1 = _mm_setzero_pd();
            __m128d a2 = _mm_setzero_pd(), a3 = _mm_setzero_pd();
            for (int t = 0; t < TAPS; t += 4) {
                const __m128d x0 = _mm_loadu_pd(buf_.data() + (size_t)(base + t) * 2U);
                const __m128d x1 = _mm_loadu_pd(buf_.data() + (size_t)(base + t + 1) * 2U);
                const __m128d x2 = _mm_loadu_pd(buf_.data() + (size_t)(base + t + 2) * 2U);
                const __m128d x3 = _mm_loadu_pd(buf_.data() + (size_t)(base + t + 3) * 2U);
                a0 = _mm_add_pd(a0, _mm_mul_pd(x0, _mm_set1_pd(c[t])));
                a1 = _mm_add_pd(a1, _mm_mul_pd(x1, _mm_set1_pd(c[t + 1])));
                a2 = _mm_add_pd(a2, _mm_mul_pd(x2, _mm_set1_pd(c[t + 2])));
                a3 = _mm_add_pd(a3, _mm_mul_pd(x3, _mm_set1_pd(c[t + 3])));
            }
            const __m128d sum = _mm_add_pd(_mm_add_pd(a0, a1), _mm_add_pd(a2, a3));
            double lr[2]; _mm_storeu_pd(lr, sum);
            const double yl = lr[0], yr = lr[1];
#else
            double yl = 0.0, yr = 0.0;
            for (int t = 0; t < TAPS; ++t) {
                const size_t idx = (size_t)(base + t) * 2U;
                const double k = c[t];
                yl += buf_[idx] * k;
                yr += buf_[idx + 1U] * k;
            }
#endif
            out[2 * produced] = quant_s16(yl);
            out[2 * produced + 1] = quant_s16(yr);
            ++produced;
            pos_ += ratio_;
        }
        const int drop = (int)std::floor(pos_) - LEFT;
        if (drop > 0) {
            const int remain = count_ - drop;
            if (remain > 0) {
                std::memmove(buf_.data(), buf_.data() + (size_t)drop * 2U, (size_t)remain * 2U * sizeof(double));
            }
            count_ = std::max(0, remain);
            pos_ -= (double)drop;
        }
        return produced;
    }

    uint64_t clips() const noexcept { return clips_; }
    // Read-only coefficient access for offline filter-response validation.
    const double* phase_coefficients(int phase) const noexcept {
        if (phase < 0 || phase >= PHASES || coeff_.empty()) return nullptr;
        return coeff_.data() + (size_t)phase * TAPS;
    }

private:
    int16_t quant_s16(double x) noexcept {
        if (!std::isfinite(x)) { ++clips_; return 0; }
        if (x >= 1.0) { ++clips_; return 32767; }
        if (x <= -1.0) { ++clips_; return -32768; }
        long q = std::lrint(x * 32768.0);
        if (q > 32767) q = 32767;
        if (q < -32768) q = -32768;
        return (int16_t)q;
    }

    void build_coefficients() {
        // Fixed passband: 0.95 x Nyquist. The Direct ASRC only corrects a
        // bounded clock mismatch (<= 1000 ppm); this table is built once and
        // remains valid while the read ratio moves. At 44.1 kHz this retains
        // 20 kHz essentially flat while suppressing content at Nyquist.
        // This is not a general-purpose sample-rate converter.
        const double cutoff = 0.95;
        for (int ph = 0; ph < PHASES; ++ph) {
            const double frac = (double)ph / PHASES;
            double sum = 0.0;
            double tmp[TAPS];
            for (int t = 0; t < TAPS; ++t) {
                const double d = (double)(t - LEFT) - frac;
                const double ad = std::fabs(d);
                double w = 0.0;
                if (ad < (double)TAPS / 2.0) {
                    const double z = d / ((double)TAPS / 2.0);
                    w = 0.42 + 0.5 * std::cos(PI * z) + 0.08 * std::cos(2.0 * PI * z);
                }
                const double u = cutoff * d;
                const double sinc = std::fabs(u) < 1e-14 ? 1.0 : std::sin(PI * u) / (PI * u);
                tmp[t] = cutoff * sinc * w;
                sum += tmp[t];
            }
            if (std::fabs(sum) < 1e-15) sum = 1.0;
            for (int t = 0; t < TAPS; ++t) coeff_[(size_t)ph * TAPS + t] = tmp[t] / sum;
        }
    }

    void compact_all() {
        const int keep = std::min(count_, LEFT);
        if (keep > 0) {
            std::memmove(buf_.data(), buf_.data() + (size_t)(count_ - keep) * 2U, (size_t)keep * 2U * sizeof(double));
        }
        count_ = keep;
        pos_ = (double)LEFT;
    }

    int max_frames_ = 0, count_ = 0;
    double pos_ = 0.0, ratio_ = 1.0;
    bool asrc_ready_ = false;
    uint64_t clips_ = 0;
    std::vector<double> scratch_l_, scratch_r_, buf_, coeff_;
};

// ------------------------------------------------------------------ PRNG / PCM dither
// TPDF is the flat reference. HP-TPDF, NS1 and NS2 are experimental modes;
// their use is restricted to the final PCM quantizer, never FIR/CAF or PCM->DSD.
enum class PcmDitherMode : uint8_t {
    Off = 0, Tpdf = 1, TpdfNs2 = 2, HpTpdf = 3,
    TpdfNs1 = 4, HpTpdfNs1 = 5, HpTpdfNs2 = 6
};
inline const char* pcm_dither_mode_name(PcmDitherMode mode) noexcept {
    switch (mode) {
        case PcmDitherMode::Off: return "off";
        case PcmDitherMode::Tpdf: return "tpdf";
        case PcmDitherMode::TpdfNs1: return "tpdf_ns1";
        case PcmDitherMode::TpdfNs2: return "tpdf_ns2";
        case PcmDitherMode::HpTpdf: return "hp_tpdf";
        case PcmDitherMode::HpTpdfNs1: return "hp_tpdf_ns1";
        case PcmDitherMode::HpTpdfNs2: return "hp_tpdf_ns2";
    }
    return "off";
}
inline bool pcm_dither_is_hp(PcmDitherMode mode) noexcept {
    return mode == PcmDitherMode::HpTpdf || mode == PcmDitherMode::HpTpdfNs1 || mode == PcmDitherMode::HpTpdfNs2;
}
inline int pcm_noise_shape_order(PcmDitherMode mode) noexcept {
    switch (mode) {
        case PcmDitherMode::TpdfNs1: case PcmDitherMode::HpTpdfNs1: return 1;
        case PcmDitherMode::TpdfNs2: case PcmDitherMode::HpTpdfNs2: return 2;
        default: return 0;
    }
}
inline bool parse_pcm_dither_mode(const std::string& name, PcmDitherMode& out) noexcept {
    if (name == "off") out = PcmDitherMode::Off;
    else if (name == "tpdf") out = PcmDitherMode::Tpdf;
    else if (name == "tpdf_ns1") out = PcmDitherMode::TpdfNs1;
    else if (name == "tpdf_ns2") out = PcmDitherMode::TpdfNs2;
    else if (name == "hp_tpdf") out = PcmDitherMode::HpTpdf;
    else if (name == "hp_tpdf_ns1") out = PcmDitherMode::HpTpdfNs1;
    else if (name == "hp_tpdf_ns2") out = PcmDitherMode::HpTpdfNs2;
    else return false;
    return true;
}

struct Rng {
    uint64_t s = 0x9E3779B97F4A7C15ULL;
    void seed(uint64_t value) noexcept {
        s = value ? value : 0x9E3779B97F4A7C15ULL;
        for (int i = 0; i < 8; ++i) (void)next();
    }
    inline uint64_t next() noexcept { s ^= s >> 12; s ^= s << 25; s ^= s >> 27; return s * 0x2545F4914F6CDD1DULL; }
    inline double uni() noexcept { return (double)(next() >> 11) * (1.0 / 9007199254740992.0) - 0.5; }  // [-0.5, 0.5)
};

// ------------------------------------------------------------------ ring SPSC (frame stereo S16)
class Ring {
public:
    explicit Ring(size_t cap_frames) {
        cap_ = 1; while (cap_ < cap_frames) cap_ <<= 1;
        buf_.assign(cap_ * 2, 0);
    }
    size_t capacity() const { return cap_; }
    size_t fill() const { return (size_t)(w_.load(std::memory_order_acquire) - r_.load(std::memory_order_acquire)); }
    size_t write(const int16_t* in, size_t n) {  // solo thread produttore
        uint64_t w = w_.load(std::memory_order_relaxed), r = r_.load(std::memory_order_acquire);
        n = std::min(n, cap_ - (size_t)(w - r));
        for (size_t i = 0; i < n; i++) { size_t k = (size_t)((w + i) & (cap_ - 1)) * 2; buf_[k] = in[2 * i]; buf_[k + 1] = in[2 * i + 1]; }
        w_.store(w + n, std::memory_order_release);
        return n;
    }
    size_t discard_all() noexcept {  // solo thread consumatore; il produttore resta proprietario di w_
        const uint64_t w = w_.load(std::memory_order_acquire);
        const uint64_t r = r_.load(std::memory_order_relaxed);
        r_.store(w, std::memory_order_release);
        return (size_t)(w - r);
    }
    size_t read(int16_t* out, size_t n) {  // solo thread consumatore
        uint64_t r = r_.load(std::memory_order_relaxed), w = w_.load(std::memory_order_acquire);
        n = std::min(n, (size_t)(w - r));
        for (size_t i = 0; i < n; i++) { size_t k = (size_t)((r + i) & (cap_ - 1)) * 2; out[2 * i] = buf_[k]; out[2 * i + 1] = buf_[k + 1]; }
        r_.store(r + n, std::memory_order_release);
        return n;
    }
private:
    size_t cap_;
    std::vector<int16_t> buf_;
    std::atomic<uint64_t> w_{0}, r_{0};
};

// ------------------------------------------------------------------ controllo deriva (PI)
// e = (livello_filtrato - setpoint)/fs_in [s];  r = 1 + kp*e + ki*I.
// Livello alto -> r>1 -> si consuma piu' in fretta. tau = costante di tempo (kp=2/tau, ki=1/tau^2).
// All'avvio c'e' un periodo di apprendimento (r=1): il livello medio misurato diventa il setpoint,
// cosi' l'ondulazione a dente di sega della cattura non crea un errore iniziale fittizio.
// Anti-windup: l'integratore non cresce mentre l'uscita e' satura nella direzione dell'errore.
class DriftCtl {
public:
    explicit DriftCtl(double tau_s = 30.0, double max_ppm = 1000.0, double avg_s = 3.0) { set_tau(tau_s); lim_ = max_ppm * 1e-6; avg_ = avg_s; }
    void set_tau(double tau) { double w = 1.0 / tau; kp_ = 2 * w; ki_ = w * w; tr_ = tau / 6.0; }
    void start(double nominal_target_frames, double learn_s = 4.0) {
        I_ = 0; ema_ = -1; r_ = 1.0; target_ = nominal_target_frames; learn_left_ = learn_s;
    }
    double ratio() const { return r_; }
    double filtered() const { return ema_; }
    double target() const { return target_; }
    bool learning() const { return learn_left_ > 0; }
    bool saturated() const { return std::fabs(r_ - 1.0) >= lim_ * 0.999; }
    // da chiamare a OGNI blocco: media esponenziale che cancella l'ondulazione del dente di sega
    void observe(double fill_frames, double dt) {
        if (ema_ < 0) ema_ = fill_frames;
        double tc = learn_left_ > 0 ? avg_ / 3.0 : avg_;
        ema_ += (1.0 - std::exp(-dt / tc)) * (fill_frames - ema_);
        if (learn_left_ > 0) { learn_left_ -= dt; if (learn_left_ <= 0) target_ = ema_; }
    }
    // da chiamare ~10 volte al secondo
    double update(double fs_in, double dt) {
        if (ema_ < 0 || learn_left_ > 0) return r_ = 1.0;
        double e = (ema_ - target_) / fs_in;
        double In = I_ + e * dt, u = kp_ * e + ki_ * In;
        bool sat_same = (u > lim_ && e > 0) || (u < -lim_ && e < 0);
        if (!sat_same) I_ = In;                      // anti-windup condizionale
        u = std::max(-lim_, std::min(lim_, kp_ * e + ki_ * I_));
        r_ += ((1.0 + u) - r_) * (1.0 - std::exp(-dt / tr_));   // passa-basso sull'uscita: niente rumore di fase da jitter del comando
        return r_;
    }
private:
    double kp_ = 0, ki_ = 0, I_ = 0, ema_ = -1, r_ = 1.0, lim_ = 1e-3, avg_ = 3.0, target_ = 0, learn_left_ = 0, tr_ = 5.0;
};

// Passive clock-domain drift monitor. It measures the slope of FIFO occupancy
// over a rolling 12 s window; it never changes samples or the ASRC ratio.
// This is a monitor/diagnostic, NOT a jitter-removal or clock-reclocking stage.
class ClockDriftMonitor {
public:
    static constexpr std::size_t POINTS = 24;
    void start(double fill_frames) noexcept {
        times_.fill(0.0); fills_.fill(0.0);
        times_[0] = 0.0; fills_[0] = fill_frames;
        count_ = 1; next_ = 1; elapsed_ = 0.0; next_sample_ = 0.5;
        ppm_ = 0.0; ready_ = false;
    }
    void observe(double fill_frames, double dt, double fs) noexcept {
        if (!(dt > 0.0) || !(fs > 0.0) || !std::isfinite(fill_frames)) return;
        elapsed_ += dt;
        if (elapsed_ + 1e-9 < next_sample_) return;
        times_[next_] = elapsed_; fills_[next_] = fill_frames;
        next_ = (next_ + 1U) % POINTS;
        if (count_ < POINTS) ++count_;
        next_sample_ += 0.5;
        if (count_ < 8U) return;
        double mt = 0.0, mf = 0.0;
        const std::size_t first = count_ == POINTS ? next_ : 0U;
        for (std::size_t i = 0; i < count_; ++i) {
            const std::size_t k = (first + i) % POINTS;
            mt += times_[k]; mf += fills_[k];
        }
        mt /= static_cast<double>(count_); mf /= static_cast<double>(count_);
        double cov = 0.0, var = 0.0;
        for (std::size_t i = 0; i < count_; ++i) {
            const std::size_t k = (first + i) % POINTS;
            const double x = times_[k] - mt;
            cov += x * (fills_[k] - mf); var += x * x;
        }
        if (var > 1e-9) {
            ppm_ = std::max(-10000.0, std::min(10000.0, (cov / var) / fs * 1e6));
            ready_ = true;
        }
    }
    bool ready() const noexcept { return ready_; }
    double ppm() const noexcept { return ppm_; }
private:
    std::array<double, POINTS> times_{};
    std::array<double, POINTS> fills_{};
    std::size_t count_ = 0, next_ = 0;
    double elapsed_ = 0.0, next_sample_ = 0.5, ppm_ = 0.0;
    bool ready_ = false;
};

// ------------------------------------------------------------------ ASRC (Lagrange 12 punti)
// Lavora sul flusso gia' sovracampionato Lx (OSR >= 8 rispetto ai 20 kHz): a 20 kHz l'errore
// teorico di interpolazione del 12 punti e' < -190 dB (da verificare con tests/).
class Asrc {
public:
    static constexpr int NL = 12, LO = -5;
    void init(int max_push) {
        cap_ = max_push + 64;
        bl_.assign(cap_, 0); br_.assign(cap_, 0);
        double fact[NL + 1]; fact[0] = 1; for (int i = 1; i <= NL; i++) fact[i] = fact[i - 1] * i;
        for (int k = 0; k < NL; k++) invD_[k] = 1.0 / ((((NL - 1 - k) & 1) ? -1.0 : 1.0) * fact[k] * fact[NL - 1 - k]);
        reset();
    }
    void reset() { std::fill(bl_.begin(), bl_.end(), 0.0); std::fill(br_.begin(), br_.end(), 0.0); discard(); }
    void discard() noexcept { cnt_ = -LO; pos_ = -LO; }
    // Real-time safe: never grow storage from the audio thread. The caller
    // handles capacity exhaustion as a bounded discontinuity instead of
    // triggering vector::resize/new inside the callback.
    bool push(const double* l, const double* r, int n) noexcept {
        if (!l || !r || n < 0 || cnt_ < 0 || cnt_ + n > cap_) return false;
        if (n == 0) return true;
        memcpy(&bl_[static_cast<std::size_t>(cnt_)], l, static_cast<std::size_t>(n) * sizeof(double));
        memcpy(&br_[static_cast<std::size_t>(cnt_)], r, static_cast<std::size_t>(n) * sizeof(double));
        cnt_ += n;
        return true;
    }
    int capacity() const noexcept { return cap_; }
    int buffered() const noexcept { return cnt_; }
    // produce campioni con passo 'ratio' (campioni in ingresso consumati per campione in uscita)
    int pull(double ratio, double* ol, double* orr, int max_out) {
        int m = 0;
        while (m < max_out) {
            int idx = (int)pos_;
            if (idx > cnt_ - (NL + LO)) break;       // servono i nodi fino a idx+6
            double mu = pos_ - idx, w[NL], pre[NL + 1], suf[NL + 1];
            pre[0] = 1; for (int k = 0; k < NL; k++) pre[k + 1] = pre[k] * (mu - (k + LO));
            suf[NL] = 1; for (int k = NL - 1; k >= 0; k--) suf[k] = suf[k + 1] * (mu - (k + LO));
            for (int k = 0; k < NL; k++) w[k] = pre[k] * suf[k + 1] * invD_[k];
            const double* a = &bl_[idx + LO]; const double* b = &br_[idx + LO];
            double sl = 0, sr = 0;
            for (int k = 0; k < NL; k++) { sl += w[k] * a[k]; sr += w[k] * b[k]; }
            ol[m] = sl; orr[m] = sr; m++;
            pos_ += ratio;
        }
        int drop = (int)pos_ + LO;                   // compattazione: tengo da idx+LO in poi
        if (drop > 0) {
            memmove(&bl_[0], &bl_[drop], (cnt_ - drop) * sizeof(double));
            memmove(&br_[0], &br_[drop], (cnt_ - drop) * sizeof(double));
            cnt_ -= drop; pos_ -= drop;
        }
        return m;
    }
private:
    std::vector<double> bl_, br_;
    int cap_ = 0, cnt_ = 0;
    double pos_ = 0, invD_[NL];
};

// ------------------------------------------------------------------ protezione realtime di picco sul segnale oversampled.
// Attack immediato + release esponenziale: zero lookahead/allocazioni/latency.
// E' un peak guard sample-accurate (non un true-peak analogico certificato).
class RealtimePeakLimiter {
public:
    bool configure(double sample_rate, double ceiling_dbfs = -1.0,
                   double release_ms = 80.0) noexcept {
        if (!std::isfinite(sample_rate) || sample_rate <= 0.0 ||
            !std::isfinite(ceiling_dbfs) || ceiling_dbfs > 0.0 || ceiling_dbfs < -24.0 ||
            !std::isfinite(release_ms) || release_ms < 5.0 || release_ms > 500.0)
            return false;
        ceiling_ = std::pow(10.0, ceiling_dbfs / 20.0);
        release_coeff_ = std::exp(-1.0 / (sample_rate * release_ms * 0.001));
        enabled_ = true;
        reset();
        return true;
    }
    void disable() noexcept { enabled_ = false; reset(); }
    void reset() noexcept { gain_ = 1.0; min_gain_ = 1.0; reduced_samples_ = 0; }
    void process(double& left, double& right) noexcept {
        if (!enabled_) return;
        if (!std::isfinite(left) || !std::isfinite(right)) { left = right = 0.0; return; }
        const double peak = std::max(std::fabs(left), std::fabs(right));
        double next_gain = 1.0 - (1.0 - gain_) * release_coeff_;
        if (peak > 0.0 && peak * next_gain > ceiling_) next_gain = ceiling_ / peak;
        if (next_gain < gain_) ++reduced_samples_;
        gain_ = std::min(1.0, std::max(0.0, next_gain));
        min_gain_ = std::min(min_gain_, gain_);
        left *= gain_; right *= gain_;
        // Defensive finite/ceiling postcondition, including extreme finite inputs.
        const double out_peak = std::max(std::fabs(left), std::fabs(right));
        if (!std::isfinite(out_peak)) { left = right = 0.0; gain_ = 0.0; }
        else if (out_peak > ceiling_) {
            const double correction = ceiling_ / out_peak;
            left *= correction; right *= correction; gain_ *= correction;
        }
    }
    bool enabled() const noexcept { return enabled_; }
    double ceiling() const noexcept { return ceiling_; }
    double gain() const noexcept { return gain_; }
    std::uint64_t reduced_samples() const noexcept { return reduced_samples_; }
    double max_reduction_db() const noexcept { return -20.0 * std::log10(std::max(min_gain_, 1.0e-15)); }
private:
    bool enabled_ = false;
    double ceiling_ = 0.8912509381337456;
    double release_coeff_ = 0.999;
    double gain_ = 1.0;
    double min_gain_ = 1.0;
    std::uint64_t reduced_samples_ = 0;
};

// ------------------------------------------------------------------ motore DSP
struct DspParams {
    bool direct = false;           // Direct PCM: no FIR, no PCM->DSD, S16 input/output
    bool direct_asrc = false;      // Direct PCM only: explicit opt-in ASRC (DriftCtl ratio -> DirectPcmPath kernel); false = strict sample-preserving memcpy
    double gain_db = -6.0;       // headroom manuale (vedi tools/build_catalog.py: valori consigliati misurati per filtro/EQ)
    int bits = 24;               // precisione PCM valida: 16, 24 o 32 bit
    bool drift = true;           // ASRC attivo
    bool dither = true;          // compatibilità legacy: false forza Off
    PcmDitherMode dither_mode = PcmDitherMode::Tpdf;
    std::string eq = "off";      // off | q-acoustics-3020i-asr-amir (legacy alias: amir)
    bool eq_auto_headroom = true; // con EQ attivo il gain scende ANCHE del boost massimo dell'EQ (si somma a gain_db)
    bool eq_warm_when_bypassed = true; // false solo per render statici: evita biquad e storia EQ se EQ resta OFF
    bool realtime_peak_limiter = false; // peak guard opzionale; Direct Path strict resta invariato
    double limiter_ceiling_dbfs = -1.0;
    double limiter_release_ms = 80.0;
    double fade_ms = 40.0;
    uint64_t seed = 0;           // 0 = casuale
};

// filtro pronto per lo scambio a caldo: costruito dal thread di controllo, scambiato dal thread DSP senza allocazioni
struct Prepared { Filter f; double delay_ms = 0; };
struct Pending {
    uint64_t serial = 0;
    bool has_gain = false; double gain_db = 0;
    bool has_eq = false, eq_on = false;
    bool has_eq_auto = false, eq_auto = true;
    bool has_dither = false, dither = true; // compatibilità con i caller legacy
    bool has_dither_mode = false;
    PcmDitherMode dither_mode = PcmDitherMode::Tpdf;
    std::shared_ptr<Prepared> filt;
    bool filter_pending = false;
    bool hold_reset = false;
};
struct Peaks { double pre[2] = {0, 0}, out[2] = {0, 0}; };   // lineari; 1.0 = fondo scala

class Dsp {
public:
    Dsp() = default;
    Dsp(const Dsp&) = delete;
    Dsp& operator=(const Dsp&) = delete;
    ~Dsp() {
        // Destruction is legal only after the audio/control threads have stopped.
        delete published_pending_.exchange(nullptr, std::memory_order_acq_rel);
        delete active_pending_;
        delete retired_pending_.exchange(nullptr, std::memory_order_acq_rel);
    }
    static constexpr int B_MAX = 256;  // frame in ingresso per blocco
    static constexpr int HMAX = 8192;  // lunghezza della storia dei campioni (>= tap per fase massimi del formato .caf)

    bool init(const Filter& f, const DspParams& p, std::string& err) {
        direct_ = p.direct;
        if (p.realtime_peak_limiter && !direct_) {
            if (!peak_limiter_.configure(static_cast<double>(f.fs_in) * static_cast<double>(f.L), p.limiter_ceiling_dbfs, p.limiter_release_ms)) {
                err = "parametri realtime peak limiter non validi"; return false;
            }
        } else peak_limiter_.disable();
        L_ = direct_ ? 1 : f.L; T_ = direct_ ? 0 : f.T; fs_in_ = f.fs_in; c_ = direct_ ? std::vector<double>() : f.c;
        // TST-110: Direct ASRC is an explicit opt-in (direct_asrc=true). Strict
        // Direct (default) keeps drift_ off and process_s16 on the memcpy branch.
        drift_ = direct_ ? p.direct_asrc : p.drift;
        // Preallocate status strings before audio starts. Hot-swap service may only
        // assign bounded metadata and must not allocate in the audio processing loop.
        fname_.reserve(128); fpath_.reserve(2048);
        fname_ = direct_ ? "Direct Path" : f.name; fpath_ = direct_ ? "(nessun filtro FIR)" : f.path; fphase_ = direct_ ? 1 : f.phase; fdelay_ms_ = direct_ ? 0.0 : f.centroid_delay_ms();
        if (p.bits != 16 && p.bits != 24 && p.bits != 32) { err = "bits deve essere 16, 24 o 32"; return false; }
        bits_ = direct_ ? 16 : p.bits; shift_ = 32 - bits_; scale_ = std::ldexp(1.0, bits_ - 1);
        dither_mode_ = (!direct_ && p.dither) ? p.dither_mode : PcmDitherMode::Off;
        if (direct_) {
            eq_on_ = false; eq_auto_ = false; eq_boost_db_ = 0.0;
            gain_manual_db_ = 0.0; gain_db_eff_ = 0.0; gain_ = gain_tgt_ = 1.0;
            if (!direct_path_.init(B_MAX, p.direct_asrc, err)) return false;
            return true;
        }
        eq_history_enabled_ = p.eq_warm_when_bypassed;
        if (p.eq == "off") {
            eq_.preset("q-acoustics-3020i-asr-amir", fs_in_); // catena residente; eq_on_ la esclude dal percorso audio
            eq_on_ = false;
        } else if (p.eq == "amir" || p.eq == "q-acoustics-3020i-asr-amir") {
            eq_.preset("q-acoustics-3020i-asr-amir", fs_in_); eq_on_ = true; eq_history_enabled_ = true;
        } else if (p.eq.size() > 6 && p.eq.compare(p.eq.size()-5, 5, ".caeq") == 0) {
            if (!eq_.load_caeq(p.eq, fs_in_, err)) return false;
            eq_on_ = true; eq_history_enabled_ = true;
        } else { err = "preset EQ sconosciuto o file CAEQ non valido: " + p.eq; return false; }
        eq_boost_db_ = eq_.max_boost_db(fs_in_);
        eq_auto_ = p.eq_auto_headroom; gain_manual_db_ = p.gain_db;
        recompute_gain(true);
        fade_step_ = 1.0 / (p.fade_ms * 1e-3 * fs_out());
        if (T_ > HMAX) { err = "tap per fase oltre il limite della storia"; return false; }
        for (int c = 0; c < 2; c++) { raw_[c].assign(2 * HMAX, 0.0); if (eq_history_enabled_) eqh_[c].assign(2 * HMAX, 0.0); else eqh_[c].clear(); }   // la storia post-EQ è opzionale per render statici con EQ OFF
        int blk = B_MAX * L_;
        tl_.assign(blk, 0.0); tr_.assign(blk, 0.0); al_.assign(blk + 64, 0.0); ar_.assign(blk + 64, 0.0);
        asrc_.init(blk);
        asrc_push_overflows_.store(0, std::memory_order_relaxed);
        // Dedicated, decorrelated TPDF streams for L/R. A fixed seed makes
        // offline qualification reproducible; runtime seed=0 uses the OS PRNG.
        uint64_t base_seed = p.seed;
        if (base_seed == 0) {
            try {
                std::random_device rd;
                base_seed = (static_cast<uint64_t>(rd()) << 32) ^ static_cast<uint64_t>(rd());
            } catch (...) {
                base_seed = static_cast<uint64_t>(std::chrono::steady_clock::now().time_since_epoch().count()) ^
                        static_cast<uint64_t>(reinterpret_cast<uintptr_t>(this)) ^ 0xA5A5A5A5DEADBEEFULL;
            }
        }
        auto splitmix64 = [](uint64_t x) noexcept {
            x += 0x9E3779B97F4A7C15ULL;
            x = (x ^ (x >> 30)) * 0xBF58476D1CE4E5B9ULL;
            x = (x ^ (x >> 27)) * 0x94D049BB133111EBULL;
            return x ^ (x >> 31);
        };
        rng_[0].seed(splitmix64(base_seed));
        rng_[1].seed(splitmix64(base_seed ^ 0xD1B54A32D192ED03ULL));
        return true;
    }
    int L() const { return L_; }
    int T() const { return T_; }
    uint64_t asrc_push_overflows() const noexcept { return asrc_push_overflows_.load(std::memory_order_relaxed); }
    int fs_in() const { return fs_in_; }
    int fs_out() const { return fs_in_ * L_; }
    int max_out() const { return direct_ ? B_MAX + 64 : B_MAX * L_ + 64; }
    double direct_asrc_delay_ms() const { return (direct_ && drift_) ? 1000.0 * DirectPcmPath::RIGHT / fs_in_ : 0.0; }
    int latency_filter_samples() const { return (L_ * T_ - 1) / 2; }  // solo per fase lineare
    // --- stato attuale (da leggere solo dal thread DSP, o dopo service()) ---
    const std::string& filter_name() const { return fname_; }
    const std::string& filter_path() const { return fpath_; }
    int filter_phase() const { return fphase_; }
    double filter_delay_ms() const { return fdelay_ms_; }
    bool eq_on() const { return eq_on_; }
    bool eq_history_enabled() const noexcept { return eq_history_enabled_; }
    bool eq_auto() const { return eq_auto_; }
    double eq_boost_db() const { return eq_boost_db_; }
    double gain_manual_db() const { return gain_manual_db_; }
    double gain_db_effective() const { return gain_db_eff_; }
    double gain_linear() const { return gain_tgt_; }
    double gain_linear_now() const { return gain_; }
    bool drift_enabled() const { return drift_; }
    int bits() const { return bits_; }
    bool dither_enabled() const { return dither_mode_ != PcmDitherMode::Off; }
    PcmDitherMode dither_mode() const { return dither_mode_; }
    const char* dither_mode_label() const { return pcm_dither_mode_name(dither_mode_); }
    bool direct() const { return direct_; }
    // Reset completo dopo una discontinuita' di cattura/playback: la storia FIR,
    // gli stati EQ e l'ASRC non devono attraversare un buco temporale.
    void reset_stream() {
        peak_limiter_.reset();
        if (direct_) { direct_path_.reset(); eq_.reset_state(); return; }
        for (int ch = 0; ch < 2; ++ch) {
            std::fill(raw_[ch].begin(), raw_[ch].end(), 0.0);
            std::fill(eqh_[ch].begin(), eqh_[ch].end(), 0.0);
        }
        widx_ = 0;
        eq_.reset_state();
        asrc_.reset();
        dither_error_1_[0] = dither_error_1_[1] = 0.0;
        dither_error_2_[0] = dither_error_2_[1] = 0.0;
        dither_previous_[0] = dither_previous_[1] = 0.0;
        std::fill(tl_.begin(), tl_.end(), 0.0); std::fill(tr_.begin(), tr_.end(), 0.0);
        std::fill(al_.begin(), al_.end(), 0.0); std::fill(ar_.begin(), ar_.end(), 0.0);
        ratio_ = 1.0;
        fade_ = fade_tgt_ = 0.0;
        mute_ = false;
    }
    void set_ratio(double r) { ratio_ = r; if (direct_) direct_path_.set_ratio(r); }
    void set_target_gain(double g) { fade_tgt_ = g; }
    void force_gain(double g) { fade_ = fade_tgt_ = g; }
    uint64_t clips() const { return clips_ + (direct_ ? direct_path_.clips() : 0U); }
    double take_peak() { double p = peak_; peak_ = 0; return p; }
    Peaks take_peaks() { Peaks p = pk_; pk_ = Peaks(); return p; }   // picchi dell'intervallo (pre-gain dopo FIR/ASRC; uscita sui campioni QUANTIZZATI)
    const Peaks& hold() const { return hold_; }                       // massimi dall'ultimo azzeramento
    EqChain& eq() { return eq_; }

    // ---- modifiche a caldo: richieste da un altro thread, applicate dal thread DSP ----
    static std::shared_ptr<Prepared> prepare(const Filter& f) {
        auto p = std::make_shared<Prepared>(); p->f = f; p->delay_ms = f.centroid_delay_ms(); return p;
    }
    bool can_swap(const Filter& f) const { return f.L == L_ && f.fs_in == fs_in_; }   // altro L = altra frequenza d'uscita = serve riaprire il DAC
    uint64_t request(const Pending& q) {
        if (q.filt && (q.filt->f.name.size() > 127 || q.filt->f.path.size() > 2047)) return 0;
        if (q.has_eq && q.eq_on && !eq_history_enabled_) return 0; // render statico senza storia EQ: riattivazione richiede reinizializzazione
        // The control side is serialized; the audio side never takes this mutex.
        std::lock_guard<std::mutex> lk(pm_);
        bool expected = false;
        if (!request_inflight_.compare_exchange_strong(expected, true, std::memory_order_acq_rel)) return 0;
        Pending* command = nullptr;
        try { command = new Pending(q); }
        catch (...) { request_inflight_.store(false, std::memory_order_release); return 0; }
        command->filter_pending = static_cast<bool>(command->filt);
        command->serial = ++serial_;
        Pending* empty = nullptr;
        if (!published_pending_.compare_exchange_strong(empty, command,
                std::memory_order_release, std::memory_order_relaxed)) {
            delete command;
            request_inflight_.store(false, std::memory_order_release);
            return 0;
        }
        return command->serial;
    }
    uint64_t applied_serial() const { return applied_.load(std::memory_order_acquire); }
    // Audio-thread only. A single immutable command is transferred through an
    // atomic pointer; no mutex, allocation, destruction or shared_ptr decrement
    // is performed in this function. Reclamation is delegated to control thread.
    void service(bool silent) noexcept {
        if (!active_pending_) active_pending_ = published_pending_.exchange(nullptr, std::memory_order_acq_rel);
        Pending* command = active_pending_;
        if (!command) return;
        if (direct_) {
            if (command->has_eq) { eq_on_ = command->eq_on; command->has_eq = false; }
            if (command->has_eq_auto) { eq_auto_ = command->eq_auto; command->has_eq_auto = false; }
            command->has_dither = false; command->has_dither_mode = false;
            command->hold_reset = false;
            // Direct path intentionally rejects gain/FIR changes without touching audio.
            command->has_gain = false; command->filter_pending = false;
            finish_command(command);
            return;
        }
        bool recompute = false;
        if (command->has_dither || command->has_dither_mode) {
            const PcmDitherMode requested = command->has_dither_mode
                ? command->dither_mode
                : (command->dither ? PcmDitherMode::Tpdf : PcmDitherMode::Off);
            if (requested != dither_mode_) {
                dither_mode_ = requested;
                dither_error_1_[0] = dither_error_1_[1] = 0.0;
                dither_error_2_[0] = dither_error_2_[1] = 0.0;
                dither_previous_[0] = dither_previous_[1] = 0.0;
            }
            command->has_dither = false; command->has_dither_mode = false;
        }
        if (command->has_gain) { gain_manual_db_ = command->gain_db; command->has_gain = false; recompute = true; }
        if (command->has_eq_auto) { eq_auto_ = command->eq_auto; command->has_eq_auto = false; recompute = true; }
        if (command->hold_reset) { hold_ = Peaks(); command->hold_reset = false; }
        if (command->has_eq || command->filter_pending) {
            mute_ = true;
            if (silent || fade_ <= 1e-6) {
                if (command->has_eq) { eq_on_ = command->eq_on; command->has_eq = false; recompute = true; }
                if (command->filter_pending && command->filt) {
                    auto& prepared = *command->filt;
                    T_ = prepared.f.T;
                    c_.swap(prepared.f.c); // old coefficient storage stays in command until non-RT reclaim
                    asrc_.reset();
                    fname_.assign(prepared.f.name.data(), prepared.f.name.size());
                    fpath_.assign(prepared.f.path.data(), prepared.f.path.size());
                    fphase_ = prepared.f.phase; fdelay_ms_ = prepared.delay_ms;
                    command->filter_pending = false;
                }
                mute_ = false;
            }
        }
        if (recompute) recompute_gain(silent);
        if (!command->has_eq && !command->filter_pending) finish_command(command);
    }
    void reclaim_retired() {
        Pending* retired = retired_pending_.exchange(nullptr, std::memory_order_acq_rel);
        if (!retired) return;
        delete retired; // destroys old CAF coefficients on the control thread
        request_inflight_.store(false, std::memory_order_release);
    }
private:
    void finish_command(Pending* command) noexcept {
        applied_.store(command->serial, std::memory_order_release);
        active_pending_ = nullptr;
        // request_inflight_ remains true until control thread deletes this object.
        retired_pending_.store(command, std::memory_order_release);
    }
public:
    // Interfaccia ad alta precisione: produce campioni normalizzati double prima
    // della quantizzazione/encoding del backend. Non applica dither ne' clipping PCM.
    // n <= B_MAX frame S16 stereo -> double stereo; ritorna i frame prodotti.
    int process_double(const int16_t* in, int n, double* out) {
        return process_impl(in, n, out, 1.0 / 32768.0);
    }

    // Normalized floating-point input for file decoders (PCM16/24/32, FLAC
    // decoder adapters, etc.). Values must be finite and in [-1, 1].
    int process_normalized(const double* in, int n, double* out) {
        if (direct_ || n < 0 || n > B_MAX || (n > 0 && (!in || !out))) return 0;
        for (int i = 0; i < n * 2; ++i)
            if (!std::isfinite(in[i]) || in[i] < -1.0 || in[i] >= 1.0) return 0;
        return process_impl(in, n, out, 1.0);
    }

    int process_normalized(const double* in, int n, int32_t* out) {
        if (direct_ || n < 0 || n > B_MAX || (n > 0 && (!in || !out))) return 0;
        for (int i = 0; i < n * 2; ++i)
            if (!std::isfinite(in[i]) || in[i] < -1.0 || in[i] >= 1.0) return 0;
        return process_impl(in, n, out, 1.0);
    }

    // Interfaccia PCM storica: mantenuta per compatibilita' e regressione bit-exact.
    // n <= B_MAX frame S16 stereo -> S32 stereo; ritorna i frame prodotti.
    int process(const int16_t* in, int n, int32_t* out) {
        return process_impl(in, n, out, 1.0 / 32768.0);
    }

    // PCM Direct Path: S16_LE -> S16_LE. Strict (default): byte-for-byte memcpy.
    // With direct_asrc opt-in the DriftCtl ratio (set_ratio) drives the DirectPcmPath
    // interpolator instead: samples are resampled, no longer bit-identical, and the
    // state is reported as ASRC ACTIVE (never sample-preserving).
    int process_s16(const int16_t* in, int n, int16_t* out) {
        if (!direct_) return 0;
        const int m = direct_path_.process(in, n, out, eq_, false, drift_, ratio_);
        pk_ = Peaks();
        for (int i = 0; i < n; ++i) {
            const double a = std::fabs((double)in[2*i] / 32768.0), b = std::fabs((double)in[2*i+1] / 32768.0);
            pk_.pre[0] = std::max(pk_.pre[0], a); pk_.pre[1] = std::max(pk_.pre[1], b);
        }
        for (int i = 0; i < m; ++i) {
            const double a = std::fabs((double)out[2*i] / 32768.0), b = std::fabs((double)out[2*i+1] / 32768.0);
            pk_.out[0] = std::max(pk_.out[0], a); pk_.out[1] = std::max(pk_.out[1], b);
        }
        for (int ch = 0; ch < 2; ++ch) { hold_.pre[ch] = std::max(hold_.pre[ch], pk_.pre[ch]); hold_.out[ch] = std::max(hold_.out[ch], pk_.out[ch]); }
        return m;
    }

private:
    template <typename Input, typename Output>
    int process_impl(const Input* in, int n, Output* out, double input_scale) {
        static_assert(std::is_same<Input, double>::value || std::is_same<Input, int16_t>::value,
                      "Input deve essere double normalizzato o int16_t");
        static_assert(std::is_same<Output, double>::value || std::is_same<Output, int32_t>::value,
                      "Output deve essere double o int32_t");
        if (n < 0 || n > B_MAX || (n > 0 && (!in || !out))) return 0;
        struct RoundingGuard {
            int previous;
            bool active;
            explicit RoundingGuard(bool enable) : previous(enable ? std::fegetround() : FE_TONEAREST),
                active(enable && previous != FE_TONEAREST && previous != -1) {
                if (active) std::fesetround(FE_TONEAREST);
            }
            ~RoundingGuard() { if (active) std::fesetround(previous); }
        } rounding_guard(std::is_same<Output, int32_t>::value);
        service(false);
        const int L = L_, T = T_;
        for (int i = 0; i < n; i++) {
            double x0 = static_cast<double>(in[2 * i]) * input_scale;
            double x1 = static_cast<double>(in[2 * i + 1]) * input_scale;
            double e0 = x0, e1 = x1;
            if (eq_history_enabled_) for (auto& b : eq_.bq) b.run_stereo(e0, e1); // percorso statico EQ OFF evita il calcolo biquad
            widx_ = widx_ == 0 ? HMAX - 1 : widx_ - 1;
            raw_[0][widx_] = raw_[0][widx_ + HMAX] = x0; raw_[1][widx_] = raw_[1][widx_ + HMAX] = x1;
            if (eq_history_enabled_) { eqh_[0][widx_] = eqh_[0][widx_ + HMAX] = e0; eqh_[1][widx_] = eqh_[1][widx_ + HMAX] = e1; }
            const double* h0 = (eq_on_ ? eqh_[0].data() : raw_[0].data()) + widx_;   // EQ PRIMA del sovracampionamento, a fs_in
            const double* h1 = (eq_on_ ? eqh_[1].data() : raw_[1].data()) + widx_;
            for (int p = 0; p < L; p++) {
                const double* cp = &c_[(size_t)p * T];
                tl_[i * L + p] = dot8(h0, cp, T);
                tr_[i * L + p] = dot8(h1, cp, T);
            }
        }
        int m;
        const double *sl, *sr;
        if (drift_) {
            if (!asrc_.push(tl_.data(), tr_.data(), n * L)) {
                // Fail closed: discard the damaged interpolation window and
                // let the next block restart from a clean ASRC history. No
                // allocation, blocking, or unbounded recovery is performed.
                asrc_.discard();
                asrc_push_overflows_.fetch_add(1, std::memory_order_relaxed);
                return 0;
            }
            m = asrc_.pull(ratio_, al_.data(), ar_.data(), max_out());
            sl = al_.data(); sr = ar_.data();
        } else { m = n * L; sl = tl_.data(); sr = tr_.data(); }
        const double tgt = mute_ ? 0.0 : fade_tgt_;
        for (int k = 0; k < m; k++) {
            if (fade_ < tgt) fade_ = std::min(tgt, fade_ + fade_step_);
            else if (fade_ > tgt) fade_ = std::max(tgt, fade_ - fade_step_);
            if (gain_ != gain_tgt_) { double d = gain_tgt_ - gain_; gain_ = std::fabs(d) <= gain_step_ ? gain_tgt_ : gain_ + (d > 0 ? gain_step_ : -gain_step_); }
            double f = fade_ * fade_ * (3.0 - 2.0 * fade_), g = gain_ * f;
            double yl = sl[k] * g, yr = sr[k] * g;
            peak_limiter_.process(yl, yr);
            peak_ = std::max(peak_, std::max(std::fabs(yl), std::fabs(yr)));
            double pl = std::fabs(sl[k]), pr = std::fabs(sr[k]);
            if (pl > pk_.pre[0]) pk_.pre[0] = pl;
            if (pr > pk_.pre[1]) pk_.pre[1] = pr;
            double ol, orr;
            if constexpr (std::is_same<Output, int32_t>::value) {
                int32_t ql = 0, qr = 0;
                quant_pair(yl, yr, ql, qr);
                out[2 * k] = ql; out[2 * k + 1] = qr;
                ol = std::fabs((double)ql) * (1.0 / 2147483648.0);
                orr = std::fabs((double)qr) * (1.0 / 2147483648.0);
            } else {
                out[2 * k] = yl; out[2 * k + 1] = yr;
                ol = std::fabs(yl); orr = std::fabs(yr);
            }
            if (ol > pk_.out[0]) pk_.out[0] = ol;
            if (orr > pk_.out[1]) pk_.out[1] = orr;
        }
        for (int c = 0; c < 2; c++) { hold_.pre[c] = std::max(hold_.pre[c], pk_.pre[c]); hold_.out[c] = std::max(hold_.out[c], pk_.out[c]); }
        return m;
    }

private:
    static inline double dot8(const double* __restrict h, const double* __restrict c, int T) {
#if CHRONAURA_HAS_SSE2 && !defined(CHRONAURA_FORCE_SCALAR_DOT8)
        // Four independent two-lane accumulators preserve the scalar kernel's
        // eight recurrence chains and final reduction order. No horizontal-add,
        // FMA, AVX or reassociation is used: SSE2 and scalar results are bit-exact.
        __m128d a01 = _mm_setzero_pd(), a23 = _mm_setzero_pd();
        __m128d a45 = _mm_setzero_pd(), a67 = _mm_setzero_pd();
        for (int t = 0; t < T; t += 8) {
            a01 = _mm_add_pd(a01, _mm_mul_pd(_mm_loadu_pd(h + t),     _mm_loadu_pd(c + t)));
            a23 = _mm_add_pd(a23, _mm_mul_pd(_mm_loadu_pd(h + t + 2), _mm_loadu_pd(c + t + 2)));
            a45 = _mm_add_pd(a45, _mm_mul_pd(_mm_loadu_pd(h + t + 4), _mm_loadu_pd(c + t + 4)));
            a67 = _mm_add_pd(a67, _mm_mul_pd(_mm_loadu_pd(h + t + 6), _mm_loadu_pd(c + t + 6)));
        }
        alignas(16) double v01[2], v23[2], v45[2], v67[2];
        _mm_store_pd(v01, a01); _mm_store_pd(v23, a23);
        _mm_store_pd(v45, a45); _mm_store_pd(v67, a67);
        return ((v01[0] + v01[1]) + (v23[0] + v23[1])) +
               ((v45[0] + v45[1]) + (v67[0] + v67[1]));
#else
        double a0 = 0, a1 = 0, a2 = 0, a3 = 0, a4 = 0, a5 = 0, a6 = 0, a7 = 0;
        for (int t = 0; t < T; t += 8) {
            a0 += h[t] * c[t];         a1 += h[t + 1] * c[t + 1]; a2 += h[t + 2] * c[t + 2]; a3 += h[t + 3] * c[t + 3];
            a4 += h[t + 4] * c[t + 4]; a5 += h[t + 5] * c[t + 5]; a6 += h[t + 6] * c[t + 6]; a7 += h[t + 7] * c[t + 7];
        }
        return ((a0 + a1) + (a2 + a3)) + ((a4 + a5) + (a6 + a7));
#endif
    }
    inline void quant_pair(double left, double right, int32_t& out_left, int32_t& out_right) {
        double values[2] = {left * scale_, right * scale_};
        bool clipped[2] = {false, false};
        const int shape_order = pcm_noise_shape_order(dither_mode_);
        for (unsigned ch = 0; ch < 2; ++ch) {
            double& v = values[ch];
            if (!std::isfinite(v)) { v = 0.0; clipped[ch] = true; clips_++; }
            if (dither_mode_ != PcmDitherMode::Off) {
                const double current = rng_[ch].uni() + rng_[ch].uni();
                if (pcm_dither_is_hp(dither_mode_)) {
                    v += (current - dither_previous_[ch]) * 0.70710678118654752440;
                    dither_previous_[ch] = current;
                } else v += current;
            }
            if (shape_order == 1) v -= dither_error_1_[ch];
            else if (shape_order == 2) v += -2.0 * dither_error_1_[ch] + dither_error_2_[ch];
            const double lo = -scale_, hi = scale_ - 1.0;
            if (v > hi) { v = hi; clips_++; clipped[ch] = true; }
            else if (v < lo) { v = lo; clips_++; clipped[ch] = true; }
        }

        int32_t quantized[4] = {0, 0, 0, 0};
#if CHRONAURA_HAS_SSE2
        // Stereo CVTPD2DQ kernel: SSE2 baseline, rounding mode pinned to nearest-even
        // by process_impl's scoped FE_TONEAREST guard. No AVX/SSE4.1 requirement.
        const __m128d pair = _mm_set_pd(values[1], values[0]);
        const __m128i converted = _mm_cvtpd_epi32(pair);
        _mm_storeu_si128(reinterpret_cast<__m128i*>(quantized), converted);
#else
        quantized[0] = static_cast<int32_t>(std::llrint(values[0]));
        quantized[1] = static_cast<int32_t>(std::llrint(values[1]));
#endif
        int32_t* result[2] = {&out_left, &out_right};
        for (unsigned ch = 0; ch < 2; ++ch) {
            const int64_t q = quantized[ch];
            if (shape_order != 0) {
                // Error is q-v in LSB units. Saturation resets feedback to avoid overload memory.
                const double error = static_cast<double>(q) - values[ch];
                if (clipped[ch]) {
                    dither_error_1_[ch] = dither_error_2_[ch] = 0.0;
                } else {
                    if (shape_order == 2) dither_error_2_[ch] = dither_error_1_[ch];
                    dither_error_1_[ch] = std::max(-1.0, std::min(1.0, error));
                }
            }
            *result[ch] = static_cast<int32_t>(q * static_cast<int64_t>(1LL << shift_));
        }
    }

    // gain effettivo = gain manuale - (boost massimo dell'EQ, se EQ attivo e auto-headroom attivo): i due SI SOMMANO
    void recompute_gain(bool immediate) {
        double eff = gain_manual_db_ - ((eq_on_ && eq_auto_ && eq_boost_db_ > 0) ? eq_boost_db_ : 0.0);
        gain_db_eff_ = eff; gain_tgt_ = std::pow(10.0, eff / 20.0);
        if (immediate) { gain_ = gain_tgt_; gain_step_ = 0; }
        else gain_step_ = std::max(1e-12, std::fabs(gain_tgt_ - gain_) / (0.03 * (double)(fs_in_ * L_)));   // rampa di 30 ms
    }

    int L_ = 0, T_ = 0, fs_in_ = 0, bits_ = 24, shift_ = 8, widx_ = 0, fphase_ = 0;
    bool drift_ = true, eq_on_ = false, eq_auto_ = true, mute_ = false, eq_history_enabled_ = true;
    PcmDitherMode dither_mode_ = PcmDitherMode::Tpdf;
    double dither_error_1_[2] = {0.0, 0.0}, dither_error_2_[2] = {0.0, 0.0};
    double dither_previous_[2] = {0.0, 0.0};
    double scale_ = 8388608.0, gain_ = 1.0, gain_tgt_ = 1.0, gain_step_ = 0, gain_manual_db_ = 0, gain_db_eff_ = 0, eq_boost_db_ = 0, fdelay_ms_ = 0;
    double ratio_ = 1.0, fade_ = 0.0, fade_tgt_ = 0.0, fade_step_ = 1e-3, peak_ = 0;
    uint64_t clips_ = 0, serial_ = 0;
    std::string fname_, fpath_;
    std::vector<double> c_, raw_[2], eqh_[2], tl_, tr_, al_, ar_;
    EqChain eq_;
    RealtimePeakLimiter peak_limiter_;
    Asrc asrc_;
    DirectPcmPath direct_path_;
    bool direct_ = false;
    std::array<Rng, 2> rng_{}; // stream PRNG indipendenti per i due canali
    Peaks pk_, hold_;
    std::mutex pm_; // control-thread serialization only; never acquired by audio
    static_assert(std::atomic<Pending*>::is_always_lock_free,
                  "ChronAura realtime command handoff requires lock-free pointer atomics");
    std::atomic<Pending*> published_pending_{nullptr};
    Pending* active_pending_ = nullptr; // audio-thread owned
    std::atomic<Pending*> retired_pending_{nullptr};
    std::atomic<bool> request_inflight_{false};
    std::atomic<uint64_t> applied_{0};
    std::atomic<uint64_t> asrc_push_overflows_{0}; // lock-free diagnostic counter
};

}  // namespace ca
