// Banco di prova del nucleo DSP. Uso: test_dsp <comando> ...
//  tone <filtro.caf> <Hz> <eq:off|amir> <drift:0|1> <out.raw>   tono S16 -> S32 canale sinistro
//  asrc <ratio>                                               purezza del rate-adapter (double)
//  loop <filtro.caf> <ppm> <secondi> <tau>                    simulazione chiusa a tempo virtuale
//  misc <filtro.caf>                                          silenzio, clip, headroom, EQ
//  bench <filtro.caf>                                         ns/frame
#include "../src/dsp.hpp"
#include <chrono>
#include <cstdlib>
#include <random>
#include <cstring>
using namespace ca;

static bool load(const char* path, Filter& f) { std::string e; if (!f.load(path, e)) { fprintf(stderr, "ERRORE: %s\n", e.c_str()); return false; } return true; }

static int cmd_tone(int argc, char** argv) {
    if (argc < 7) return 2;
    Filter f; if (!load(argv[2], f)) return 1;
    double hz = atof(argv[3]); DspParams p; p.eq = argv[4]; p.drift = atoi(argv[5]) != 0; p.seed = 1;
    Dsp d; std::string e; if (!d.init(f, p, e)) { fprintf(stderr, "%s\n", e.c_str()); return 1; }
    d.force_gain(1.0);
    const int N = 1 << 16, W = 4096;
    int k = (int)std::lround(hz / f.fs_in * N); double fc = (double)k * f.fs_in / N;
    fprintf(stderr, "frequenza reale %.4f Hz, uscita %d Hz, gain %.2f dB\n", fc, d.fs_out(), d.gain_db_effective());
    FILE* fo = fopen(argv[6], "wb"); std::vector<int16_t> in(2 * Dsp::B_MAX); std::vector<int32_t> out(2 * d.max_out());
    long n = 0;
    while (n < N + W) {
        int b = std::min<long>(Dsp::B_MAX, N + W - n);
        for (int i = 0; i < b; i++) { int16_t v = (int16_t)std::lrint(0.5 * 32768.0 * std::sin(2 * PI * fc * (n + i) / f.fs_in)); in[2 * i] = in[2 * i + 1] = v; }
        int m = d.process(in.data(), b, out.data());
        if (n >= W) for (int j = 0; j < m; j++) fwrite(&out[2 * j], 4, 1, fo);
        n += b;
    }
    fclose(fo); return 0;
}

static int cmd_asrc(int argc, char** argv) {
    if (argc < 3) return 2;
    double ratio = atof(argv[2]); const double fs = 352800.0;
    printf("ratio %.8f  (errore max rispetto al seno analitico, dB rel. ampiezza 1.0)\n", ratio);
    for (double hz : {1000.0, 10000.0, 17000.0, 20000.0}) {
        Asrc a; a.init(4096); std::vector<double> x(4096), ol(8192), orr(8192);
        double maxerr = 0; long k = 0, total = 0;
        double phase0 = 0.3; long nin = 0;
        while (total < 400000) {
            for (int i = 0; i < 4096; i++) x[i] = std::sin(2 * PI * hz / fs * (nin + i) + phase0);
            a.push(x.data(), x.data(), 4096); nin += 4096;
            int m = a.pull(ratio, ol.data(), orr.data(), 8192);
            for (int i = 0; i < m; i++, k++) {
                if (k < 40) continue;                       // transitorio d'avvio (storia a zero)
                double expect = std::sin(2 * PI * hz / fs * (k * ratio) + phase0);
                maxerr = std::max(maxerr, std::fabs(ol[i] - expect));
            }
            total += m;
        }
        printf("  %6.0f Hz: %8.1f dB\n", hz, 20 * std::log10(maxerr + 1e-300));
    }
    return 0;
}

static int cmd_loop(int argc, char** argv) {
    if (argc < 6) return 2;
    Filter f; if (!load(argv[2], f)) return 1;
    double ppm = atof(argv[3]), secs = atof(argv[4]), tau = atof(argv[5]);
    DspParams p; p.drift = true; p.seed = 2; Dsp d; std::string e; if (!d.init(f, p, e)) return 1;
    Ring ring(1 << 16); DriftCtl ctl(tau);
    const int B = Dsp::B_MAX, fsin = f.fs_in; const double fsout = d.fs_out(), target = 0.2 * fsin;
    std::vector<int16_t> chunk(2 * 1024), in(2 * B); std::vector<int32_t> out(2 * d.max_out());
    std::mt19937 rng(7); std::uniform_real_distribution<double> jit(-0.004, 0.004);
    double now = 0, next_chunk = 0, last_upd = 0; long chunk_idx = 0, nsrc = 0, under = 0, overflow = 0, silence_blocks = 0;
    bool run = false; double fmin = 1e18, fmax = -1e18, settle = std::min(secs * 0.5, 3.5 * tau);
    long done = 0; double rs = 0, rs2 = 0; long rn = 0;
    while (now < secs) {
        while (next_chunk <= now) {                          // il produttore consegna a raffiche da 1024 frame
            for (int i = 0; i < 1024; i++) { int16_t v = (int16_t)std::lrint(0.5 * 32768 * std::sin(2 * PI * 1000.0 * nsrc / fsin)); chunk[2 * i] = chunk[2 * i + 1] = v; nsrc++; }
            if (ring.write(chunk.data(), 1024) < 1024) overflow++;
            chunk_idx++; double nominal = chunk_idx * 1024.0 / (fsin * (1.0 + ppm * 1e-6));
            next_chunk = std::max(next_chunk + 1e-4, nominal + jit(rng));
        }
        double fill = (double)ring.fill();
        if (!run) {
            if (fill >= target) { run = true; d.force_gain(0); d.set_target_gain(1); ctl.start(target, 4.0); last_upd = now; }
            else { now += (double)B * d.L() / fsout; silence_blocks++; continue; }
        }
        if (fill < B) { under++; run = false; continue; }
        if (now - last_upd >= 0.1) { d.set_ratio(ctl.update(fsin, now - last_upd)); last_upd = now; }
        ring.read(in.data(), B);
        int m = d.process(in.data(), B, out.data()); now += m / fsout; done += B; ctl.observe(fill, m / fsout);
        if (now > settle) { fmin = std::min(fmin, ctl.filtered()); fmax = std::max(fmax, ctl.filtered()); double rp = (ctl.ratio() - 1) * 1e6; rs += rp; rs2 += rp * rp; rn++; }
    }
    printf("simulati %.0f s, deriva %+.0f ppm, tau %.1f s\n", secs, ppm, tau);
    double rm = rs / std::max(1L, rn); printf("  rapporto dopo assestamento: media %+.1f ppm, dev.std %.1f ppm (atteso %+.1f)\n", rm, std::sqrt(std::max(0.0, rs2 / std::max(1L, rn) - rm * rm)), ppm);
    printf("  livello filtrato    : min %.0f ms, max %.0f ms (obiettivo %.0f ms) dopo l'assestamento\n", fmin * 1000 / fsin, fmax * 1000 / fsin, target * 1000 / fsin);
    printf("  underrun %ld, overflow %ld, clip %llu\n", under, overflow, (unsigned long long)d.clips());
    return 0;
}

static int cmd_misc(int argc, char** argv) {
    if (argc < 3) return 2;
    Filter f; if (!load(argv[2], f)) return 1;
    std::string e; std::vector<int32_t> out;
    { // silenzio
        DspParams p; p.drift = false; Dsp d; d.init(f, p, e); d.force_gain(1); out.resize(2 * d.max_out());
        std::vector<int16_t> z(2 * Dsp::B_MAX, 0); long nz = 0, tot = 0;
        for (int b = 0; b < 400; b++) { int m = d.process(z.data(), Dsp::B_MAX, out.data()); for (int i = 0; i < 2 * m; i++) { tot++; if (out[i]) nz++; } }
        printf("silenzio (dither 24 bit): %ld non-zero su %ld (atteso ~25%%: dither TPDF di +-1 LSB24)\n", nz, tot);
        long big = 0; for (int i = 0; i < 2 * d.max_out(); i++) if (std::abs(out[i]) > (1 << 9)) big++;
        printf("  campioni oltre +-2 LSB24: %ld (atteso 0)\n", big);
    }
    { // clip: seno full-scale a 1 kHz, e fs/4 con picco intersample
        DspParams p; p.drift = false; Dsp d; d.init(f, p, e); d.force_gain(1); out.resize(2 * d.max_out());
        std::vector<int16_t> in(2 * Dsp::B_MAX); long n = 0;
        for (int b = 0; b < 400; b++) { for (int i = 0; i < Dsp::B_MAX; i++, n++) { int ph = (int)(n % 4); int16_t v = (ph < 2) ? 32767 : -32768; in[2 * i] = in[2 * i + 1] = v; } d.process(in.data(), Dsp::B_MAX, out.data()); }
        printf("onda quadra fs/4 a fondo scala, gain %.1f dB: clip %llu, picco %.3f FS (atteso clip 0, picco < 1)\n", d.gain_db_effective(), (unsigned long long)d.clips(), d.take_peak());
    }
    for (const char* eqn : {"amir"}) {
        DspParams p; p.eq = eqn; Dsp d; d.init(f, p, e);
        printf("EQ '%s': boost massimo %+.2f dB -> gain automatico %.2f dB; risposta:", eqn, d.eq_boost_db(), d.gain_db_effective());
        for (double hz : {20.0, 30.0, 65.0, 1000.0, 2800.0, 12000.0, 20000.0}) { double g = 1; for (auto& b : d.eq().bq) g *= b.mag(2 * PI * hz / f.fs_in); printf(" %.0f=%+.2f", hz, 20 * std::log10(g)); }
        printf(" dB\n");
    }
    return 0;
}


// proc <filtro> <in.raw S16 stereo> <out.raw S32> <drift 0|1> <ratio> <eq> <gain_db> <chan 0=L 1=R 2=entrambi> [bits]
static int cmd_proc(int argc, char** argv) {
    if (argc < 10) return 2;
    Filter f; if (!load(argv[2], f)) return 1;
    DspParams p; p.drift = atoi(argv[5]) != 0; p.eq = argv[7]; p.gain_db = atof(argv[8]); p.seed = 5; if (argc > 10) p.bits = atoi(argv[10]);
    if (argc > 11) p.eq_auto_headroom = atoi(argv[11]) != 0;
    int chan = atoi(argv[9]); Dsp d; std::string e; if (!d.init(f, p, e)) { fprintf(stderr, "%s\n", e.c_str()); return 1; }
    d.set_ratio(atof(argv[6])); d.force_gain(1.0);
    FILE* fi = fopen(argv[3], "rb"); FILE* fo = fopen(argv[4], "wb"); if (!fi || !fo) return 1;
    std::vector<int16_t> in(2 * Dsp::B_MAX); std::vector<int32_t> out(2 * d.max_out()), one(d.max_out());
    for (;;) {
        size_t n = fread(in.data(), 4, Dsp::B_MAX, fi); if (n == 0) break;
        if (n < (size_t)Dsp::B_MAX) std::fill(in.begin() + 2 * n, in.end(), 0);
        int m = d.process(in.data(), (int)n, out.data());
        if (chan == 2) fwrite(out.data(), 8, m, fo);
        else { for (int i = 0; i < m; i++) one[i] = out[2 * i + chan]; fwrite(one.data(), 4, m, fo); }
    }
    fclose(fi); fclose(fo); fprintf(stderr, "clip=%llu\n", (unsigned long long)d.clips()); return 0;
}

// eqmag f1 f2 ...: risposta analitica (dB) del preset amir ai frequenze date (fs_in=44100)
static int cmd_eqmag(int argc, char** argv) {
    EqChain e; e.preset("amir", 44100.0);
    for (int i = 2; i < argc; i++) { double g = 1; for (auto& b : e.bq) g *= b.mag(2 * PI * atof(argv[i]) / 44100.0); printf("%.6f\n", 20 * std::log10(g)); }
    return 0;
}


// live <out.raw>: tono 1 kHz continuo; durante lo scorrimento chiedo gain, EQ on/off e scambio filtro (x8 1024 -> x8 4096); scrive il canale sinistro
static int cmd_live(int argc, char** argv) {
    if (argc < 3) return 2;
    Filter f1, f2; if (!load("filters/x8_lin_1024.caf", f1) || !load("filters/x8_lin_4096.caf", f2)) return 1;
    DspParams p; p.drift = false; p.seed = 3; p.gain_db = -6; Dsp d; std::string e; d.init(f1, p, e); d.force_gain(1.0);
    FILE* fo = fopen(argv[2], "wb"); std::vector<int16_t> in(2 * Dsp::B_MAX); std::vector<int32_t> out(2 * d.max_out());
    struct Ev { int block; const char* what; uint64_t serial; };
    std::vector<Ev> ev = {{600, "gain -3", 0}, {1200, "eq on", 0}, {1800, "filtro 4096", 0}, {2400, "eq off", 0}, {3000, "gain -9", 0}};
    long n = 0; int nb = 3600;
    for (int b = 0; b < nb; b++) {
        for (auto& x : ev) if (x.block == b) {
            Pending q;
            if (!strcmp(x.what, "gain -3")) { q.has_gain = true; q.gain_db = -3; }
            if (!strcmp(x.what, "gain -9")) { q.has_gain = true; q.gain_db = -9; }
            if (!strcmp(x.what, "eq on")) { q.has_eq = true; q.eq_on = true; }
            if (!strcmp(x.what, "eq off")) { q.has_eq = true; q.eq_on = false; }
            if (!strcmp(x.what, "filtro 4096")) { if (!d.can_swap(f2)) return 3; q.filt = Dsp::prepare(f2); }
            x.serial = d.request(q);
            fprintf(stderr, "blocco %d: richiesto '%s' (serial %llu)\n", b, x.what, (unsigned long long)x.serial);
        }
        for (int i = 0; i < Dsp::B_MAX; i++, n++) { int16_t v = (int16_t)std::lrint(0.5 * 32768.0 * std::sin(2 * PI * 1000.0 * n / 44100.0)); in[2 * i] = in[2 * i + 1] = v; }
        int m = d.process(in.data(), Dsp::B_MAX, out.data());
        for (int j = 0; j < m; j++) fwrite(&out[2 * j], 4, 1, fo);
        for (auto& x : ev) if (x.serial && x.serial <= d.applied_serial() && x.block >= 0) { fprintf(stderr, "  applicato '%s' (serial %llu) entro il blocco %d (+%d)\n", x.what, (unsigned long long)x.serial, b, b - x.block); x.block = -1; }
    }
    fprintf(stderr, "stato finale: filtro %s, eq %d, gain manuale %.1f effettivo %.2f dB, clip %llu\n", d.filter_name().c_str(), (int)d.eq_on(), d.gain_manual_db(), d.gain_db_effective(), (unsigned long long)d.clips());
    fclose(fo); return 0;
}

static int cmd_bench(int argc, char** argv) {
    if (argc < 3) return 2;
    Filter f; if (!load(argv[2], f)) return 1;
    for (int drift = 0; drift <= 1; drift++) {
        DspParams p; p.drift = drift; Dsp d; std::string e; d.init(f, p, e); d.force_gain(1);
        std::vector<int16_t> in(2 * Dsp::B_MAX); std::vector<int32_t> out(2 * d.max_out()); std::mt19937 r(1);
        for (auto& v : in) v = (int16_t)(r() & 0x3fff);
        int blocks = (int)(44100.0 * 4 / Dsp::B_MAX);
        auto t0 = std::chrono::steady_clock::now(); long fr = 0;
        for (int b = 0; b < blocks; b++) { d.process(in.data(), Dsp::B_MAX, out.data()); fr += Dsp::B_MAX; }
        double s = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
        printf("L=%d T=%d drift=%d: %.0f ns/frame in -> %.1fx tempo reale (budget %.0f ns)\n", f.L, f.T, drift, s / fr * 1e9, (fr / (double)f.fs_in) / s, 1e9 / f.fs_in);
    }
    return 0;
}

int main(int argc, char** argv) {
    if (argc < 2) { fprintf(stderr, "uso: test_dsp tone|asrc|loop|misc|bench ...\n"); return 2; }
    std::string c = argv[1];
    if (c == "tone") return cmd_tone(argc, argv);
    if (c == "asrc") return cmd_asrc(argc, argv);
    if (c == "loop") return cmd_loop(argc, argv);
    if (c == "misc") return cmd_misc(argc, argv);
    if (c == "bench") return cmd_bench(argc, argv);
    if (c == "proc") return cmd_proc(argc, argv);
    if (c == "live") return cmd_live(argc, argv);
    if (c == "eqmag") return cmd_eqmag(argc, argv);
    return 2;
}
