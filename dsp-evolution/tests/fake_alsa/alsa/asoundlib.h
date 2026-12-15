// Scheda audio SIMULATA per provare chronaura senza hardware (NON e' ALSA).
// Cattura: genera un seno 16 bit alla frequenza FAKE_TONE_HZ col clock (1+FAKE_CAP_PPM) .
// Riproduzione: consuma al clock (1+FAKE_PLAY_PPM), segnala underrun come farebbe ALSA,
// scrive i campioni S32 in FAKE_OUT (se impostato) e stampa le statistiche all'uscita.
#pragma once
#include <cerrno>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <thread>
typedef unsigned long snd_pcm_uframes_t; typedef long snd_pcm_sframes_t;
typedef int snd_pcm_format_t; typedef int snd_pcm_stream_t; typedef int snd_pcm_state_t;
#define SND_PCM_STREAM_PLAYBACK 0
#define SND_PCM_STREAM_CAPTURE 1
#define SND_PCM_ACCESS_RW_INTERLEAVED 0
#define SND_PCM_FORMAT_S16_LE 2
#define SND_PCM_FORMAT_S24_3LE 32
#define SND_PCM_FORMAT_S32_LE 10
#define SND_PCM_FORMAT_DSD_U32_BE 42
struct snd_pcm_t { int stream = 0, fmt = 0; unsigned rate = 0; snd_pcm_uframes_t period = 0, buffer = 0; bool running = false; double t0 = 0, ppm = 0; unsigned long long n = 0, written = 0; };
struct snd_pcm_hw_params_t { unsigned rate = 0, channels = 0; int fmt = 0; snd_pcm_uframes_t period = 0, buffer = 0; }; struct snd_pcm_sw_params_t { int x; };
#define snd_pcm_hw_params_alloca(p) do { static snd_pcm_hw_params_t s_; *(p) = &s_; } while (0)
#define snd_pcm_sw_params_alloca(p) do { static snd_pcm_sw_params_t s_; *(p) = &s_; } while (0)
namespace fake {
struct Neg { unsigned rate = 0; int fmt = 0; };
inline Neg& g_neg() { static Neg n; return n; }
inline double now() { return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count(); }
inline double env(const char* k, double d) { const char* v = getenv(k); return v ? atof(v) : d; }
inline unsigned long long& under() { static unsigned long long u = 0; return u; }
inline unsigned long long& pframes() { static unsigned long long u = 0; return u; }
inline int& busy_left() { static int n = (int)env("FAKE_BUSY", 0); return n; }                // primi N open del DAC -> -EBUSY
inline double g0() { static double t = now(); return t; }                                        // inizio del processo
inline FILE*& fout() { static FILE* f = nullptr; return f; }
struct Report { ~Report() { fprintf(stderr, "FAKE-STATS playback_frames=%llu underruns=%llu\n", pframes(), under()); if (fout()) fclose(fout()); } };
inline void sleep_s(double s) { if (s > 0) std::this_thread::sleep_for(std::chrono::duration<double>(s)); }
}
static inline const char* snd_strerror(int e) { return strerror(-e); }
static inline int snd_pcm_open(snd_pcm_t** h, const char* name, snd_pcm_stream_t st, int) {
    static fake::Report r_; (void)r_;
    if (!strstr(name, "fake") && !strstr(name, "CARD=")) return -ENOENT;
    fake::g0(); if (st == SND_PCM_STREAM_PLAYBACK && fake::busy_left() > 0) { fake::busy_left()--; return -EBUSY; }
    *h = new snd_pcm_t(); (*h)->stream = st;
    (*h)->ppm = st == SND_PCM_STREAM_CAPTURE ? fake::env("FAKE_CAP_PPM", 0) : fake::env("FAKE_PLAY_PPM", 0);
    if (st == SND_PCM_STREAM_PLAYBACK && getenv("FAKE_OUT") && !fake::fout()) fake::fout() = fopen(getenv("FAKE_OUT"), "wb");
    return 0; }
static inline int snd_pcm_close(snd_pcm_t* h) { delete h; return 0; }
static inline int snd_pcm_hw_params_any(snd_pcm_t*, snd_pcm_hw_params_t* p) { *p = {}; return 0; }
static inline int snd_pcm_hw_params_set_rate_resample(snd_pcm_t*, snd_pcm_hw_params_t*, unsigned) { return 0; }
static inline int snd_pcm_hw_params_set_access(snd_pcm_t*, snd_pcm_hw_params_t*, int) { return 0; }
static inline int snd_pcm_hw_params_set_format(snd_pcm_t* h, snd_pcm_hw_params_t* p, int f) { h->fmt = f; p->fmt = f; fake::g_neg().fmt = f; return 0; }
static inline int snd_pcm_hw_params_set_channels(snd_pcm_t*, snd_pcm_hw_params_t* p, unsigned c) { if (c != 2) return -EINVAL; p->channels = c; return 0; }
static inline int snd_pcm_hw_params_set_rate(snd_pcm_t* h, snd_pcm_hw_params_t* p, unsigned r, int) { if (h->stream == SND_PCM_STREAM_PLAYBACK && r > (unsigned)fake::env("FAKE_RATE_MAX", 1e9)) return -EINVAL; unsigned actual = r; if (h->stream == SND_PCM_STREAM_PLAYBACK) { const int delta = (int)fake::env("FAKE_PLAY_RATE_DELTA", 0); actual = (unsigned)((int)r + delta); } h->rate = actual; p->rate = actual; fake::g_neg().rate = actual; return 0; }
static inline int snd_pcm_hw_params_set_buffer_size_near(snd_pcm_t* h, snd_pcm_hw_params_t* p, snd_pcm_uframes_t* v) { h->buffer = *v; p->buffer = *v; return 0; }
static inline int snd_pcm_hw_params_set_period_size_near(snd_pcm_t* h, snd_pcm_hw_params_t* p, snd_pcm_uframes_t* v, int*) { h->period = *v; p->period = *v; return 0; }
static inline int snd_pcm_hw_params(snd_pcm_t*, snd_pcm_hw_params_t*) { return 0; }
static inline int snd_pcm_hw_params_get_buffer_size(const snd_pcm_hw_params_t* p, snd_pcm_uframes_t* v) { if ((int)fake::env("FAKE_GET_BUFFER_FAIL", 0)) return -EIO; *v = p->buffer; return 0; }
static inline int snd_pcm_hw_params_get_period_size(const snd_pcm_hw_params_t* p, snd_pcm_uframes_t* v, int* d) { if ((int)fake::env("FAKE_GET_PERIOD_FAIL", 0)) return -EIO; *v = p->period; *d = 0; return 0; }
static inline int snd_pcm_sw_params_current(snd_pcm_t*, snd_pcm_sw_params_t*) { return 0; }
static inline int snd_pcm_sw_params_set_start_threshold(snd_pcm_t*, snd_pcm_sw_params_t*, snd_pcm_uframes_t) { return 0; }
static inline int snd_pcm_sw_params_set_avail_min(snd_pcm_t*, snd_pcm_sw_params_t*, snd_pcm_uframes_t) { return 0; }
static inline int snd_pcm_sw_params(snd_pcm_t*, snd_pcm_sw_params_t*) { return 0; }
static inline int snd_pcm_prepare(snd_pcm_t* h) { h->running = false; h->written = 0; return 0; }
static inline int snd_pcm_start(snd_pcm_t* h) { if (!h->running) { h->running = true; h->t0 = fake::now(); h->n = 0; } return 0; }
static inline int snd_pcm_recover(snd_pcm_t* h, int err, int) { if (err == -EPIPE) { h->running = false; h->written = 0; return 0; } return err; }
static inline int snd_pcm_drain(snd_pcm_t*) { return 0; }
static inline bool fake_stalled(snd_pcm_t* h) {
    static const double T = fake::env("FAKE_CAP_STALL_AT", -1), D = fake::env("FAKE_CAP_STALL_DUR", 3); static bool done = false;
    if (h->stream != SND_PCM_STREAM_CAPTURE || T <= 0 || done) return false;
    double el = fake::now() - h->t0; if (el < T) return false;
    if (el >= T + D) { done = true; h->t0 += D; return false; }          // alla ripresa non arrivano i dati "persi"
    return true; }
static inline double fake_due(snd_pcm_t* h) { return (fake::now() - h->t0) * h->rate * (1.0 + h->ppm * 1e-6) - (double)h->n; }
static inline int snd_pcm_wait(snd_pcm_t* h, int timeout_ms) {
    if (!h->running) snd_pcm_start(h);
    double deadline = fake::now() + timeout_ms * 1e-3;
    while (fake_stalled(h) || fake_due(h) < (double)h->period) { if (fake::now() > deadline) return 0; fake::sleep_s(0.0005); }
    return 1; }
static inline snd_pcm_sframes_t snd_pcm_readi(snd_pcm_t* h, void* buf, snd_pcm_uframes_t n) {
    if (!h->running) snd_pcm_start(h);
    static const double XA = fake::env("FAKE_CAP_XRUN_AT", -1); static bool xdone = false;
    if (XA > 0 && !xdone && fake::now() - h->t0 > XA) { xdone = true; return -EPIPE; }          // overrun di cattura una tantum
    while (fake_stalled(h) || fake_due(h) < (double)n) fake::sleep_s(0.0005);
    if (fake_due(h) > (double)h->buffer) { h->n = (unsigned long long)((fake::now() - h->t0) * h->rate * (1.0 + h->ppm * 1e-6)); return -EPIPE; }
    static const double hz = fake::env("FAKE_TONE_HZ", 1000.0);
    int16_t* p = (int16_t*)buf;
    for (snd_pcm_uframes_t i = 0; i < n; i++, h->n++) { int16_t v = (int16_t)std::lrint(0.5 * 32768.0 * std::sin(2 * M_PI * hz * (double)h->n / h->rate)); p[2 * i] = p[2 * i + 1] = v; }
    return (snd_pcm_sframes_t)n; }
static inline snd_pcm_sframes_t snd_pcm_writei(snd_pcm_t* h, const void* buf, snd_pcm_uframes_t n) {
    static const double UP = fake::env("FAKE_UNPLUG_AT", -1); static const unsigned SW = (unsigned)fake::env("FAKE_SHORT_WRITE", 0);
    static const unsigned XR_AFTER = (unsigned)fake::env("FAKE_PLAY_XRUN_AFTER_WRITES", 0); static unsigned writes = 0; static bool xdone = false;
    if (h->stream == SND_PCM_STREAM_PLAYBACK && XR_AFTER && !xdone && writes >= XR_AFTER) { xdone = true; return -EPIPE; }
    if (UP > 0 && fake::now() - fake::g0() > UP) return -ENODEV;                                 // E30 scollegato
    if (SW && n > SW) n = SW;                                                                    // il driver scrive meno di quanto richiesto
    if (!h->running) { h->running = true; h->t0 = fake::now(); h->written = 0; }
    double cons = (fake::now() - h->t0) * h->rate * (1.0 + h->ppm * 1e-6);
    static const double stall_at = fake::env("FAKE_STALL_AT", -1); static bool stalled = false;   // simula uno stallo del sistema
    if (stall_at > 0 && !stalled && h->running && fake::now() - h->t0 > stall_at) { stalled = true; fake::sleep_s(0.15); cons = (fake::now() - h->t0) * h->rate * (1.0 + h->ppm * 1e-6); }
    if (cons > (double)h->written + 1.0) { fake::under()++; h->running = false; return -EPIPE; }   // buffer a secco
    double freeb = (double)h->buffer - ((double)h->written - cons);
    while (freeb < (double)n) { fake::sleep_s(((double)n - freeb) / h->rate); cons = (fake::now() - h->t0) * h->rate * (1.0 + h->ppm * 1e-6); freeb = (double)h->buffer - ((double)h->written - cons); }
    if (fake::fout()) {
        const size_t frame_bytes = h->fmt == SND_PCM_FORMAT_S16_LE ? 4U :
            h->fmt == SND_PCM_FORMAT_S24_3LE ? 6U : 8U;
        fwrite(buf, frame_bytes, n, fake::fout());
    }
    h->written += n; fake::pframes() += n; if (h->stream == SND_PCM_STREAM_PLAYBACK) ++writes; return (snd_pcm_sframes_t)n; }

static inline int snd_pcm_hw_params_get_rate(const snd_pcm_hw_params_t* p, unsigned* r, int* d) { if ((int)fake::env("FAKE_GET_RATE_FAIL", 0)) return -EIO; *r = p->rate; *d = 0; return 0; }
static inline int snd_pcm_hw_params_get_format(const snd_pcm_hw_params_t* p, snd_pcm_format_t* f) { if ((int)fake::env("FAKE_NEG_FORMAT", 0)) *f = p->fmt == SND_PCM_FORMAT_S16_LE ? SND_PCM_FORMAT_S32_LE : SND_PCM_FORMAT_S16_LE; else *f = p->fmt; return 0; }
static inline int snd_pcm_hw_params_get_channels(const snd_pcm_hw_params_t* p, unsigned* c) { if ((int)fake::env("FAKE_NEG_CHANNELS", 0)) *c = p->channels + 1; else *c = p->channels; return 0; }
static inline snd_pcm_format_t snd_pcm_format_value(const char* n) { return n && strcmp(n, "DSD_U32_BE") == 0 ? SND_PCM_FORMAT_DSD_U32_BE : -1; }
static inline const char* snd_pcm_format_name(snd_pcm_format_t f) { return f == SND_PCM_FORMAT_S16_LE ? "S16_LE" : f == SND_PCM_FORMAT_S24_3LE ? "S24_3LE" : f == SND_PCM_FORMAT_S32_LE ? "S32_LE" : f == SND_PCM_FORMAT_DSD_U32_BE ? "DSD_U32_BE" : "?"; }
static inline snd_pcm_state_t snd_pcm_state(snd_pcm_t* h) { return h->running ? 3 : 2; }          // 3 = RUNNING, 2 = PREPARED (come ALSA)
static inline const char* snd_pcm_state_name(snd_pcm_state_t s) { static const char* n[] = {"OPEN", "SETUP", "PREPARED", "RUNNING", "XRUN", "DRAINING", "PAUSED", "SUSPENDED", "DISCONNECTED"}; return (s >= 0 && s < 9) ? n[s] : "?"; }
static inline int snd_pcm_delay(snd_pcm_t* h, snd_pcm_sframes_t* d) {
    if (h->stream != SND_PCM_STREAM_PLAYBACK || !h->running) { *d = 0; return 0; }
    double cons = (fake::now() - h->t0) * h->rate * (1.0 + h->ppm * 1e-6); *d = (snd_pcm_sframes_t)((double)h->written - cons); if (*d < 0) *d = 0; return 0; }
