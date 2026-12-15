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
#include <atomic>
#include <memory>
#include <mutex>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <string>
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

    bool load(const std::string& path, std::string& err) {
        this->path = path; { size_t k = path.find_last_of('/'); name = k == std::string::npos ? path : path.substr(k + 1); }
        FILE* f = fopen(path.c_str(), "rb");
        if (!f) { err = "impossibile aprire " + path; return false; }
        char magic[4];
        uint32_t h[6];
        bool ok = fread(magic, 1, 4, f) == 4 && memcmp(magic, "CAF1", 4) == 0 && fread(h, 4, 6, f) == 6;
        if (!ok || h[0] != 1) { fclose(f); err = "intestazione filtro non valida: " + path; return false; }
        L = (int)h[1]; T = (int)h[2]; fs_in = (int)h[3]; phase = (int)h[4];
        if (L < 2 || L > 64 || T < 8 || T > 8192 || (T % 8) || fs_in < 8000 || fs_in > 192000) {
            fclose(f); err = "parametri del filtro fuori range"; return false;
        }
        c.resize((size_t)L * T);
        size_t n = fread(c.data(), sizeof(double), c.size(), f);
        fclose(f);
        if (n != c.size()) { err = "file filtro troncato"; return false; }
        for (int p = 0; p < L; p++) {
            double s = 0;
            for (int t = 0; t < T; t++) {
                double v = c[(size_t)p * T + t];
                if (!std::isfinite(v)) { err = "coefficiente non finito"; return false; }
                s += v;
            }
            if (std::fabs(s - 1.0) > 0.01) { err = "somma di fase diversa da 1 (fase " + std::to_string(p) + ")"; return false; }
        }
        return true;
    }
};

// ------------------------------------------------------------------ EQ opzionale
struct Biquad {
    double b0 = 1, b1 = 0, b2 = 0, a1 = 0, a2 = 0;
    double z1[2] = {0, 0}, z2[2] = {0, 0};
    inline double run(int ch, double x) {  // forma diretta II trasposta
        double y = b0 * x + z1[ch];
        z1[ch] = b1 * x - a1 * y + z2[ch];
        z2[ch] = b2 * x - a2 * y;
        return y;
    }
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
    // Preset "amir": il tuo EQ storico (HPF 30 Hz, +1.5 dB @65, +2.5 dB @2.8k, shelf -0.8 dB @12k).
    bool preset(const std::string& name, double fs) {
        bq.clear(); bands.clear(); this->name.clear();
        if (name == "amir") {
            bq.push_back(highpass(30.0, 0.707, fs));        bands.push_back({"highpass", 30.0, 0.0, 0.707});
            bq.push_back(peaking(65.0, 1.5, 0.8, fs));      bands.push_back({"peaking", 65.0, 1.5, 0.8});
            bq.push_back(peaking(2800.0, 2.5, 1.2, fs));    bands.push_back({"peaking", 2800.0, 2.5, 1.2});
            bq.push_back(highshelf(12000.0, -0.8, 1.0, fs)); bands.push_back({"highshelf", 12000.0, -0.8, 1.0});
            this->name = name;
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

// ------------------------------------------------------------------ PRNG / dither
struct Rng {
    uint64_t s = 0x9E3779B97F4A7C15ULL;
    inline uint64_t next() { s ^= s >> 12; s ^= s << 25; s ^= s >> 27; return s * 0x2545F4914F6CDD1DULL; }
    inline double uni() { return (double)(next() >> 11) * (1.0 / 9007199254740992.0) - 0.5; }  // [-0.5, 0.5)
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
    void reset() { std::fill(bl_.begin(), bl_.end(), 0.0); std::fill(br_.begin(), br_.end(), 0.0); cnt_ = -LO; pos_ = -LO; }
    void push(const double* l, const double* r, int n) {
        if (cnt_ + n > cap_) { cap_ = cnt_ + n + 64; bl_.resize(cap_); br_.resize(cap_); }
        memcpy(&bl_[cnt_], l, n * sizeof(double)); memcpy(&br_[cnt_], r, n * sizeof(double)); cnt_ += n;
    }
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

// ------------------------------------------------------------------ motore DSP
struct DspParams {
    double gain_db = -6.0;       // headroom manuale (vedi tools/build_catalog.py: valori consigliati misurati per filtro/EQ)
    int bits = 24;               // 24 (con TPDF) oppure 32
    bool drift = true;           // ASRC attivo
    std::string eq = "off";      // off | amir
    bool eq_auto_headroom = true; // con EQ attivo il gain scende ANCHE del boost massimo dell'EQ (si somma a gain_db)
    double fade_ms = 40.0;
    uint64_t seed = 0;           // 0 = casuale
};

// filtro pronto per lo scambio a caldo: costruito dal thread di controllo, scambiato dal thread DSP senza allocazioni
struct Prepared { Filter f; double delay_ms = 0; };
struct Pending {
    bool has_gain = false; double gain_db = 0;
    bool has_eq = false, eq_on = false;
    bool has_eq_auto = false, eq_auto = true;
    std::shared_ptr<Prepared> filt;
    bool hold_reset = false;
};
struct Peaks { double pre[2] = {0, 0}, out[2] = {0, 0}; };   // lineari; 1.0 = fondo scala

class Dsp {
public:
    static constexpr int B_MAX = 256;  // frame in ingresso per blocco
    static constexpr int HMAX = 8192;  // lunghezza della storia dei campioni (>= tap per fase massimi del formato .caf)

    bool init(const Filter& f, const DspParams& p, std::string& err) {
        L_ = f.L; T_ = f.T; fs_in_ = f.fs_in; c_ = f.c; drift_ = p.drift;
        fname_ = f.name; fpath_ = f.path; fphase_ = f.phase; fdelay_ms_ = f.centroid_delay_ms();
        if (p.bits != 24 && p.bits != 32) { err = "bits deve essere 24 o 32"; return false; }
        bits_ = p.bits; shift_ = 32 - bits_; scale_ = std::ldexp(1.0, bits_ - 1); dither_ = (bits_ == 24);
        if (p.eq != "off" && p.eq != "amir") { err = "preset EQ sconosciuto: " + p.eq; return false; }
        eq_.preset("amir", fs_in_); eq_boost_db_ = eq_.max_boost_db(fs_in_);   // il profilo e' sempre caricato; eq_on_ dice se e' nel percorso audio
        eq_on_ = p.eq != "off"; eq_auto_ = p.eq_auto_headroom; gain_manual_db_ = p.gain_db;
        recompute_gain(true);
        fade_step_ = 1.0 / (p.fade_ms * 1e-3 * fs_out());
        if (T_ > HMAX) { err = "tap per fase oltre il limite della storia"; return false; }
        for (int c = 0; c < 2; c++) { raw_[c].assign(2 * HMAX, 0.0); eqh_[c].assign(2 * HMAX, 0.0); }   // storia indipendente dal filtro: grezza e post-EQ
        int blk = B_MAX * L_;
        tl_.assign(blk, 0.0); tr_.assign(blk, 0.0); al_.assign(blk + 64, 0.0); ar_.assign(blk + 64, 0.0);
        asrc_.init(blk);
        rng_.s ^= p.seed ? p.seed : (uint64_t)(uintptr_t)this * 0x9E3779B97F4A7C15ULL ^ 0xA5A5A5A5DEADBEEFULL;
        for (int i = 0; i < 16; i++) rng_.next();
        return true;
    }
    int L() const { return L_; }
    int T() const { return T_; }
    int fs_in() const { return fs_in_; }
    int fs_out() const { return fs_in_ * L_; }
    int max_out() const { return B_MAX * L_ + 64; }
    int latency_filter_samples() const { return (L_ * T_ - 1) / 2; }  // solo per fase lineare
    // --- stato attuale (da leggere solo dal thread DSP, o dopo service()) ---
    const std::string& filter_name() const { return fname_; }
    const std::string& filter_path() const { return fpath_; }
    int filter_phase() const { return fphase_; }
    double filter_delay_ms() const { return fdelay_ms_; }
    bool eq_on() const { return eq_on_; }
    bool eq_auto() const { return eq_auto_; }
    double eq_boost_db() const { return eq_boost_db_; }
    double gain_manual_db() const { return gain_manual_db_; }
    double gain_db_effective() const { return gain_db_eff_; }
    double gain_linear() const { return gain_tgt_; }
    double gain_linear_now() const { return gain_; }
    bool drift_enabled() const { return drift_; }
    int bits() const { return bits_; }
    void set_ratio(double r) { ratio_ = r; }
    void set_target_gain(double g) { fade_tgt_ = g; }
    void force_gain(double g) { fade_ = fade_tgt_ = g; }
    uint64_t clips() const { return clips_; }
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
        std::lock_guard<std::mutex> lk(pm_);
        if (q.has_gain) { pend_.has_gain = true; pend_.gain_db = q.gain_db; }
        if (q.has_eq) { pend_.has_eq = true; pend_.eq_on = q.eq_on; }
        if (q.has_eq_auto) { pend_.has_eq_auto = true; pend_.eq_auto = q.eq_auto; }
        if (q.filt) pend_.filt = q.filt;
        if (q.hold_reset) pend_.hold_reset = true;
        pend_any_ = true; return ++serial_;
    }
    uint64_t applied_serial() const { return applied_.load(); }
    // Applica le richieste. Gain/azzeramento picchi: subito (il gain con rampa di 30 ms). EQ/filtro: dissolvenza a silenzio, scambio, ripartenza:
    // il cambio avviene solo quando l'uscita e' a zero (silent=true se il chiamante sta gia' scrivendo silenzio).
    void service(bool silent) {
        std::unique_lock<std::mutex> lk(pm_, std::try_to_lock); if (!lk.owns_lock() || !pend_any_) return;
        bool g = false;
        if (pend_.has_gain) { gain_manual_db_ = pend_.gain_db; pend_.has_gain = false; g = true; }
        if (pend_.has_eq_auto) { eq_auto_ = pend_.eq_auto; pend_.has_eq_auto = false; g = true; }
        if (pend_.hold_reset) { hold_ = Peaks(); pend_.hold_reset = false; }
        if (pend_.has_eq || pend_.filt) {
            mute_ = true;
            if (silent || fade_ <= 1e-6) {
                if (pend_.has_eq) { eq_on_ = pend_.eq_on; pend_.has_eq = false; g = true; }   // i biquad girano sempre: stato gia' caldo, nessun transitorio
                if (pend_.filt) {
                    auto& pr = *pend_.filt; T_ = pr.f.T; c_.swap(pr.f.c); asrc_.reset();   // la storia dei campioni resta: il nuovo filtro vede subito il passato reale
                    fname_ = pr.f.name; fpath_ = pr.f.path; fphase_ = pr.f.phase; fdelay_ms_ = pr.delay_ms; pend_.filt.reset();
                }
                mute_ = false;
            }
        }
        if (g) recompute_gain(silent);
        if (!pend_.has_eq && !pend_.filt) { pend_any_ = false; applied_.store(serial_); }
    }

    // n <= B_MAX frame S16 stereo -> frame S32 stereo; ritorna il numero di frame prodotti (<= max_out())
    int process(const int16_t* in, int n, int32_t* out) {
        service(false);
        const int L = L_, T = T_;
        for (int i = 0; i < n; i++) {
            double x0 = in[2 * i] * (1.0 / 32768.0), x1 = in[2 * i + 1] * (1.0 / 32768.0), e0 = x0, e1 = x1;
            for (auto& b : eq_.bq) { e0 = b.run(0, e0); e1 = b.run(1, e1); }          // l'EQ gira SEMPRE (stato caldo); eq_on_ sceglie quale storia legge il FIR
            widx_ = widx_ == 0 ? HMAX - 1 : widx_ - 1;
            raw_[0][widx_] = raw_[0][widx_ + HMAX] = x0; raw_[1][widx_] = raw_[1][widx_ + HMAX] = x1;
            eqh_[0][widx_] = eqh_[0][widx_ + HMAX] = e0; eqh_[1][widx_] = eqh_[1][widx_ + HMAX] = e1;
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
            asrc_.push(tl_.data(), tr_.data(), n * L);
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
            peak_ = std::max(peak_, std::max(std::fabs(yl), std::fabs(yr)));
            double pl = std::fabs(sl[k]), pr = std::fabs(sr[k]);
            if (pl > pk_.pre[0]) pk_.pre[0] = pl;
            if (pr > pk_.pre[1]) pk_.pre[1] = pr;
            int32_t ql = quant(yl), qr = quant(yr); out[2 * k] = ql; out[2 * k + 1] = qr;
            double ol = std::fabs((double)ql) * (1.0 / 2147483648.0), orr = std::fabs((double)qr) * (1.0 / 2147483648.0);   // picco sui campioni realmente consegnati
            if (ol > pk_.out[0]) pk_.out[0] = ol;
            if (orr > pk_.out[1]) pk_.out[1] = orr;
        }
        for (int c = 0; c < 2; c++) { hold_.pre[c] = std::max(hold_.pre[c], pk_.pre[c]); hold_.out[c] = std::max(hold_.out[c], pk_.out[c]); }
        return m;
    }

private:
    static inline double dot8(const double* __restrict h, const double* __restrict c, int T) {
        double a0 = 0, a1 = 0, a2 = 0, a3 = 0, a4 = 0, a5 = 0, a6 = 0, a7 = 0;
        for (int t = 0; t < T; t += 8) {
            a0 += h[t] * c[t];         a1 += h[t + 1] * c[t + 1]; a2 += h[t + 2] * c[t + 2]; a3 += h[t + 3] * c[t + 3];
            a4 += h[t + 4] * c[t + 4]; a5 += h[t + 5] * c[t + 5]; a6 += h[t + 6] * c[t + 6]; a7 += h[t + 7] * c[t + 7];
        }
        return ((a0 + a1) + (a2 + a3)) + ((a4 + a5) + (a6 + a7));
    }
    inline int32_t quant(double x) {
        double v = x * scale_;
        if (dither_) v += rng_.uni() + rng_.uni();   // TPDF +-1 LSB
        double lo = -scale_, hi = scale_ - 1.0;
        if (v > hi) { v = hi; clips_++; } else if (v < lo) { v = lo; clips_++; }
        return (int32_t)((int64_t)std::llrint(v) * (int64_t)(1LL << shift_));
    }
    // gain effettivo = gain manuale - (boost massimo dell'EQ, se EQ attivo e auto-headroom attivo): i due SI SOMMANO
    void recompute_gain(bool immediate) {
        double eff = gain_manual_db_ - ((eq_on_ && eq_auto_ && eq_boost_db_ > 0) ? eq_boost_db_ : 0.0);
        gain_db_eff_ = eff; gain_tgt_ = std::pow(10.0, eff / 20.0);
        if (immediate) { gain_ = gain_tgt_; gain_step_ = 0; }
        else gain_step_ = std::max(1e-12, std::fabs(gain_tgt_ - gain_) / (0.03 * (double)(fs_in_ * L_)));   // rampa di 30 ms
    }

    int L_ = 0, T_ = 0, fs_in_ = 0, bits_ = 24, shift_ = 8, widx_ = 0, fphase_ = 0;
    bool drift_ = true, eq_on_ = false, eq_auto_ = true, dither_ = true, mute_ = false;
    double scale_ = 8388608.0, gain_ = 1.0, gain_tgt_ = 1.0, gain_step_ = 0, gain_manual_db_ = 0, gain_db_eff_ = 0, eq_boost_db_ = 0, fdelay_ms_ = 0;
    double ratio_ = 1.0, fade_ = 0.0, fade_tgt_ = 0.0, fade_step_ = 1e-3, peak_ = 0;
    uint64_t clips_ = 0, serial_ = 0;
    std::string fname_, fpath_;
    std::vector<double> c_, raw_[2], eqh_[2], tl_, tr_, al_, ar_;
    EqChain eq_;
    Asrc asrc_;
    Rng rng_;
    Peaks pk_, hold_;
    std::mutex pm_; Pending pend_; bool pend_any_ = false; std::atomic<uint64_t> applied_{0};
};

}  // namespace ca
