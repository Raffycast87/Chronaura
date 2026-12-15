// ChronAura v2 - ingresso ottico (ALSA capture) -> upsampling -> DAC (ALSA playback).
// Un solo processo: nessun arecord, nessuna pipe, nessuno script di shell nel percorso audio.
//   thread cattura : legge la scheda di acquisizione e riempie un ring buffer
//   thread DSP     : (main) e' il master del clock, scritto a passo del DAC; assorbe la deriva con l'ASRC

#if defined(_WIN32)
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#include <avrt.h>
#include <process.h>
#include "audio_backend_wasapi.hpp"
#else
#include <dirent.h>
#include <pthread.h>
#include <sched.h>
#include <signal.h>
#include <sys/mman.h>
#include <unistd.h>
#endif

#include <chrono>
#include <array>
#include <cstdarg>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <cerrno>
#include <fstream>
#include <filesystem>
#include <cmath>
#include <limits>
#include <map>
#include <sstream>
#include <thread>
#include <vector>
#include <atomic>
#include <mutex>
#if !defined(_WIN32)
#include <fcntl.h>
#include <sys/stat.h>
#endif

#include "audio_backend.hpp"
#include "cpu_scheduler.hpp"
#include "dsp.hpp"
#include "dsd_stream.hpp"
#include "scope_tap.hpp"
#include "clock_domain_guard.hpp"
#include "runtime_interlock.hpp"
#include "runtime_profile_verifier.hpp"

using namespace ca;
using ca::audio::AudioBackend;
using ca::audio::Direction;
using ca::audio::OpenRequest;
using ca::audio::PcmStream;
using ca::audio::SampleFormat;
using Clock = std::chrono::steady_clock;
static const char* VERSION = "chronaura 2.3.0-rc3 (DSP source lineage Revision L)";

// ------------------------------------------------------------------ log
static void logmsg(const char* lvl, const char* fmt, ...) {
    char b[512]; va_list ap; va_start(ap, fmt); vsnprintf(b, sizeof b, fmt, ap); va_end(ap);
    fprintf(stderr, "[%s] %s\n", lvl, b); fflush(stderr);
}

// Bounded SPSC log handoff: capture and DSP threads only format into fixed slots;
// stderr I/O is performed by the non-realtime Control thread.
struct RtLogSlot { char level[8]{}; char message[480]{}; };
template <std::size_t Slots>
class RtLogQueue {
    static_assert(Slots >= 2, "RT log queue requires at least two slots");
public:
    void push(const char* level, const char* fmt, va_list args) noexcept {
        const std::uint64_t w=write_index_, r=read_published_.load(std::memory_order_acquire);
        if (w-r>=Slots) { dropped_.fetch_add(1,std::memory_order_relaxed); return; }
        auto& slot=slots_[w%Slots];
        std::snprintf(slot.level,sizeof(slot.level),"%.7s",level?level:"INFO");
        std::vsnprintf(slot.message,sizeof(slot.message),fmt,args);
        write_index_=w+1; write_published_.store(write_index_,std::memory_order_release);
    }
    const RtLogSlot* consumer_acquire() const noexcept {
        const auto r=read_index_; if(r==write_published_.load(std::memory_order_acquire))return nullptr;
        return &slots_[r%Slots];
    }
    void consumer_release() noexcept { ++read_index_; read_published_.store(read_index_,std::memory_order_release); }
    std::uint64_t dropped() const noexcept { return dropped_.load(std::memory_order_relaxed); }
private:
    std::array<RtLogSlot,Slots> slots_{};
    alignas(64) std::atomic<std::uint64_t> write_published_{0};
    alignas(64) std::atomic<std::uint64_t> read_published_{0};
    alignas(64) std::uint64_t write_index_=0;
    alignas(64) std::uint64_t read_index_=0;
    std::atomic<std::uint64_t> dropped_{0};
};
static RtLogQueue<64> DSP_LOG_QUEUE;
static RtLogQueue<32> CAPTURE_LOG_QUEUE;
static void rt_logmsg(RtLogQueue<64>& queue,const char* lvl,const char* fmt,...) noexcept {
    va_list ap;va_start(ap,fmt);queue.push(lvl,fmt,ap);va_end(ap);
}
static void rt_logmsg(RtLogQueue<32>& queue,const char* lvl,const char* fmt,...) noexcept {
    va_list ap;va_start(ap,fmt);queue.push(lvl,fmt,ap);va_end(ap);
}
static void drain_rt_logs() {
    while(const RtLogSlot* e=CAPTURE_LOG_QUEUE.consumer_acquire()){logmsg(e->level,"%s",e->message);CAPTURE_LOG_QUEUE.consumer_release();}
    while(const RtLogSlot* e=DSP_LOG_QUEUE.consumer_acquire()){logmsg(e->level,"%s",e->message);DSP_LOG_QUEUE.consumer_release();}
}
template <typename T,std::size_t Slots>
class SpscValueQueue {
    static_assert(Slots>=2,"SPSC value queue requires at least two slots");
public:
    T* producer_acquire() noexcept {
        const auto w=write_index_,r=read_published_.load(std::memory_order_acquire);
        if(w-r>=Slots){dropped_.fetch_add(1,std::memory_order_relaxed);return nullptr;}
        return &slots_[w%Slots];
    }
    void producer_publish() noexcept {++write_index_;write_published_.store(write_index_,std::memory_order_release);}
    const T* consumer_acquire() const noexcept {
        const auto r=read_index_;if(r==write_published_.load(std::memory_order_acquire))return nullptr;
        return &slots_[r%Slots];
    }
    void consumer_release() noexcept {++read_index_;read_published_.store(read_index_,std::memory_order_release);}
    std::uint64_t dropped() const noexcept{return dropped_.load(std::memory_order_relaxed);}
private:
    std::array<T,Slots> slots_{};
    alignas(64) std::atomic<std::uint64_t> write_published_{0},read_published_{0};
    alignas(64) std::uint64_t write_index_=0,read_index_=0;
    std::atomic<std::uint64_t> dropped_{0};
};
template <std::size_t N> static void copy_rt_text(char (&dst)[N],const char* src) noexcept {
    if(!src){dst[0]='\0';return;}const auto n=std::min<std::size_t>(std::strlen(src),N-1U);std::memcpy(dst,src,n);dst[n]='\0';
}
template <std::size_t N> static void copy_rt_text(char (&dst)[N],const std::string& src) noexcept {
    const auto n=std::min<std::size_t>(src.size(),N-1U);std::memcpy(dst,src.data(),n);dst[n]='\0';
}

// ------------------------------------------------------------------ configurazione
static std::string trim(std::string s) {
    size_t a = s.find_first_not_of(" \t\r\n"), b = s.find_last_not_of(" \t\r\n");
    return a == std::string::npos ? "" : s.substr(a, b - a + 1);
}
static std::string lower(std::string s) { for (auto& c : s) c = (char)tolower((unsigned char)c); return s; }
static std::string normkey(std::string k) { k = lower(trim(k)); for (auto& c : k) if (c == '-') c = '_'; return k; }

struct Config {
    std::map<std::string, std::string> kv;
    bool load(const std::string& path) {
        std::ifstream f(path); if (!f) return false;
        std::string line;
        while (std::getline(f, line)) {
            size_t h = line.find('#'); if (h != std::string::npos) line.resize(h);
            size_t e = line.find('='); if (e == std::string::npos) continue;
            std::string k = normkey(line.substr(0, e)), v = trim(line.substr(e + 1));
            if (!k.empty()) {
                if (kv.find(k) != kv.end()) { config_error = "chiave duplicata: " + k; return false; }
                kv[k] = v;
            }
        }
        return true;
    }
    std::string config_error;
    std::string str(const std::string& k, const std::string& d) const { auto i = kv.find(k); return i == kv.end() ? d : i->second; }
    long num(const std::string& k, long d) const {
        auto i = kv.find(k); if (i == kv.end()) return d;
        char* end = nullptr; errno = 0; long v = std::strtol(i->second.c_str(), &end, 10);
        return (errno == 0 && end != i->second.c_str() && *end == '\0') ? v : d;
    }
    int cpu_id(const std::string& k) const {
        auto i = kv.find(k);
        if (i == kv.end() || lower(trim(i->second)) == "auto") return ca::scheduler::kAutoCpu;
        return static_cast<int>(std::strtol(i->second.c_str(), nullptr, 10));
    }
    double dbl(const std::string& k, double d) const {
        auto i = kv.find(k); if (i == kv.end()) return d;
        char* end = nullptr; errno = 0; double v = std::strtod(i->second.c_str(), &end);
        return (errno == 0 && end != i->second.c_str() && *end == '\0' && std::isfinite(v)) ? v : d;
    }
    bool validate_numeric(std::string& why) const {
        const std::map<std::string, std::pair<double,double>> bounds = {
            {"capture_rate",{8000,192000}}, {"capture_period",{16,65536}}, {"capture_buffer",{64,1048576}},
            {"playback_period",{16,65536}}, {"playback_buffer",{64,1048576}}, {"prefill_ms",{20,5000}},
            {"drift_tau_s",{0.1,600}}, {"drift_max_ppm",{1,5000}}, {"fade_ms",{0,500}},
            {"gain_db",{-60,0}}, {"bits",{16,32}}, {"pcm_container_bits",{16,32}}, {"wait_devices_sec",{1,300}},
            {"rt_dsp",{0,99}}, {"rt_capture",{0,99}}, {"limiter_ceiling_dbfs",{-24,0}}, {"limiter_release_ms",{5,500}}
        };
        for (const auto& item : bounds) {
            auto it = kv.find(item.first); if (it == kv.end()) continue;
            char* end = nullptr; errno = 0; double v = std::strtod(it->second.c_str(), &end);
            if (errno || end == it->second.c_str() || *end != '\0' || !std::isfinite(v) ||
                v < item.second.first || v > item.second.second) {
                why = "valore numerico non valido o fuori limite per " + item.first; return false;
            }
        }
        for (const char* key : {"cpu_dsp", "cpu_capture", "cpu_control"}) {
            const auto it = kv.find(key);
            if (it == kv.end() || lower(trim(it->second)) == "auto") continue;
            char* end = nullptr;
            errno = 0;
            const long cpu = std::strtol(it->second.c_str(), &end, 10);
            if (errno || end == it->second.c_str() || *end != '\0' || cpu < -1 || cpu > 1023) {
                why = std::string("CPU affinity non valida per ") + key + " (usare auto oppure -1..1023)";
                return false;
            }
        }
        const auto wasapi_mode = lower(str("wasapi_mode", "shared"));
        if (wasapi_mode != "shared" && wasapi_mode != "exclusive") {
            why = "wasapi_mode deve essere shared oppure exclusive"; return false;
        }
        const char* bool_keys[] = {"drift", "dither", "eq_auto_headroom", "realtime_peak_limiter", "direct_asrc", "direct_clock_monitor"};
        for (const char* key : bool_keys) {
            auto it = kv.find(key); if (it == kv.end()) continue;
            const std::string v = lower(it->second);
            if (v!="on" && v!="off" && v!="true" && v!="false" && v!="1" && v!="0" && v!="yes" && v!="no") {
                why = std::string("booleano non valido per ") + key; return false;
            }
        }
        const auto dither_mode = lower(str("dither_mode", ""));
        PcmDitherMode parsed_dither_mode;
        if (!dither_mode.empty() && !parse_pcm_dither_mode(dither_mode, parsed_dither_mode)) {
            why = "dither_mode non riconosciuto"; return false;
        }
        return true;
    }
    bool flag(const std::string& k, bool d) const {
        auto i = kv.find(k); if (i == kv.end() || i->second.empty()) return d;
        std::string v = lower(i->second); return v == "on" || v == "1" || v == "true" || v == "yes" || v == "si";
    }
};

// ------------------------------------------------------------------ endpoint audio per nome (gli indici ALSA cambiano; ID WASAPI sono endpoint ID)
struct Card {
    int idx;
    std::string id, name;
#if defined(_WIN32)
    Direction direction = Direction::Playback;
#endif
};
static std::vector<Card> list_cards() {
    std::vector<Card> v;
#if defined(_WIN32)
    int index = 0;
    for (const auto direction : {Direction::Capture, Direction::Playback}) {
        std::vector<ca::audio::WasapiEndpointInfo> endpoints;
        std::string error;
        if (!ca::audio::enumerate_wasapi_endpoints(direction, endpoints, error)) {
            logmsg("AVVISO", "enumerazione endpoint WASAPI: %s", error.c_str());
            continue;
        }
        for (const auto& endpoint : endpoints)
            v.push_back({index++, endpoint.id, endpoint.name, direction});
    }
#else
    const char* cf = getenv("CHRONAURA_CARDS_FILE");
    std::ifstream f(cf ? cf : "/proc/asound/cards"); std::string line;
    while (std::getline(f, line)) {
        int idx; char id[64], rest[256];
        if (sscanf(line.c_str(), " %d [%63[^]]]: %255[^\n]", &idx, id, rest) == 3) v.push_back({idx, trim(id), trim(rest)});
        else if (!v.empty()) v.back().name += " " + trim(line);
    }
#endif
    return v;
}
// Confronto per PAROLE INTERE: "e30" non deve combaciare con un numero esadecimale.
static std::string words(const std::string& s) {
    std::string o = " "; bool sp = true;
    for (unsigned char c : s) { if (isalnum(c)) { o += (char)tolower(c); sp = false; } else if (!sp) { o += ' '; sp = true; } }
    if (!sp) o += ' ';
    return o;
}
static std::string resolve_device(const Config& c, const std::string& pfx, const std::string& dmatch, int ddev, std::string& why) {
    std::string ex = c.str(pfx + "_device", "");
    if (!ex.empty()) return ex;
    const std::string match_value = c.str(pfx + "_match", dmatch);
#if defined(_WIN32)
    // Studio stores the exact IMMDevice endpoint ID in *_match after native
    // endpoint enumeration. Exact ID wins over the human-friendly fallback.
    if (!match_value.empty()) {
        for (const auto& endpoint : list_cards())
            if (endpoint.direction == (pfx == "capture" ? Direction::Capture : Direction::Playback) && endpoint.id == match_value)
                return endpoint.id;
    }
#endif
    int dev = (int)c.num(pfx + "_dev", ddev);
    std::stringstream ss(match_value); std::string tok;
    auto cards = list_cards();
    while (std::getline(ss, tok, ',')) {
        tok = trim(tok); if (tok.empty()) continue;
        std::string t = words(tok); if (t.size() < 3) continue;
        for (auto& cd : cards) {
#if defined(_WIN32)
            const Direction required = pfx == "capture" ? Direction::Capture : Direction::Playback;
            if (cd.direction != required) continue;
            if (words(cd.id + " " + cd.name).find(t) != std::string::npos) return cd.id;
#else
            if (words(cd.id + " " + cd.name).find(t) != std::string::npos)
                return "hw:CARD=" + cd.id + ",DEV=" + std::to_string(dev);
#endif
        }
    }
    why = "nessuna periferica corrisponde a '" + c.str(pfx + "_match", dmatch) + "' (vedi: chronaura --list)";
    return "";
}
// Chi tiene occupato /dev/snd/* ? (la causa tipica di "Device or resource busy")
static void report_busy() {
#if defined(_WIN32)
    logmsg("AVVISO", "WASAPI Exclusive: verificare che nessun'altra applicazione stia usando l'endpoint; Shared consente la condivisione con il motore audio Windows");
#else
    DIR* d = opendir("/proc"); if (!d) return;
    while (dirent* e = readdir(d)) {
        int pid = atoi(e->d_name); if (pid <= 0 || pid == getpid()) continue;
        std::string fd = std::string("/proc/") + e->d_name + "/fd"; DIR* q = opendir(fd.c_str()); if (!q) continue;
        bool hit = false;
        while (dirent* x = readdir(q)) { char t[256]; ssize_t n = readlink((fd + "/" + x->d_name).c_str(), t, sizeof t - 1); if (n > 0) { t[n] = 0; if (!strncmp(t, "/dev/snd/", 9)) hit = true; } }
        closedir(q);
        if (hit) { std::ifstream f(std::string("/proc/") + e->d_name + "/comm"); std::string comm; std::getline(f, comm); logmsg("ERRORE", "  /dev/snd occupato dal processo %d (%s)", pid, comm.c_str()); }
    }
    closedir(d);
#endif
}

// ------------------------------------------------------------------ PCM: handle astratto, backend ALSA in audio_backend_alsa.hpp
static void note_err(const char* where, int e) noexcept;   // definita piu' sotto (stato condiviso)
static void report_busy();                        // definita sopra
struct Pcm { std::unique_ptr<PcmStream> h; unsigned rate = 0; uint64_t period = 0, buffer = 0; std::string dev;
             unsigned valid_bits = 0, container_bits = 0;
             unsigned neg_rate = 0, neg_channels = 0; std::string neg_format; bool shared_mixer_bypassed = false; std::string clock_domain; };

static bool open_pcm(Pcm& p, AudioBackend& backend, const std::string& dev, Direction direction,
                     SampleFormat fmt, unsigned valid_bits, unsigned rate, uint64_t period, uint64_t buffer, std::string& err,
                     ca::audio::AccessMode access_mode = ca::audio::AccessMode::Shared) {
    OpenRequest request;
    request.device = dev; request.direction = direction; request.format = fmt; request.valid_bits = valid_bits; request.rate = rate;
    request.channels = 2; request.period_frames = period; request.buffer_frames = buffer;
    request.access_mode = access_mode;
    ca::audio::Negotiated negotiated; int error_code = 0;
    p.h = backend.open(request, negotiated, error_code, err);
    if (!p.h) { if (error_code < 0) { note_err("apertura", error_code); if (error_code == -EBUSY) report_busy(); } return false; }
    p.dev = dev; p.rate = negotiated.rate ? negotiated.rate : rate;
    p.period = negotiated.period_frames ? negotiated.period_frames : period;
    p.buffer = negotiated.buffer_frames ? negotiated.buffer_frames : buffer;
    p.valid_bits = valid_bits; p.container_bits = ca::audio::sample_format_container_bits(fmt);
    p.neg_rate = negotiated.rate; p.neg_channels = negotiated.channels; p.neg_format = negotiated.format;
    p.shared_mixer_bypassed = negotiated.shared_mixer_bypassed; p.clock_domain = negotiated.clock_domain;
    return true;
}

// ------------------------------------------------------------------ stato condiviso
struct Shared {
    std::atomic<bool> stop{false}, fatal{false};
    std::atomic<uint64_t> cap_xruns{0}, cap_epoch{0}, cap_timeouts{0}, overflows{0}, out_xruns{0}, underruns{0};
    std::atomic<int> in_peak[2], in_hold[2];                       // |campione| massimo (0..32768) sui PCM catturati: intervallo / dall'ultimo azzeramento
    std::atomic<uint64_t> cap_frames{0}, out_frames{0};            // frame letti dalla cattura / consegnati al DAC
    std::atomic<uint64_t> dsp_input_frames{0}, dsp_output_frames{0}, analyzer_sequence{0};
    std::atomic<int> analyzer_mode{0};                              // 0=OFF, 1=SCOPE; cambiato dal control plane
    std::atomic<int> cap_state{-1}, play_state{-1};                // stato restituito dal backend, letto dal thread proprietario dello stream
    std::atomic<long> play_delay{-1};                              // ritardo del DAC (frame in coda), -1 = n/d
    std::atomic<int64_t> last_signal_ms{0};                        // ultimo istante con un campione != 0 in ingresso
} G;
static ca::SpscScopeQueue<4> SCOPE_QUEUE;
static int64_t now_ms() { return std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::system_clock::now().time_since_epoch()).count(); }
struct ErrLog { std::atomic<const char*> where{""}; std::atomic<int> code{0}; std::atomic<int64_t> t_ms{0}; std::atomic<uint64_t> n{0}; } ERRLOG;
static const char* os_error_text(int e) { return std::strerror(e < 0 ? -e : e); }
static void note_err(const char* where, int e) noexcept {
    ERRLOG.code.store(e,std::memory_order_relaxed);
    ERRLOG.where.store(where?where:"",std::memory_order_relaxed);
    ERRLOG.t_ms.store(now_ms(),std::memory_order_relaxed);
    ERRLOG.n.fetch_add(1,std::memory_order_release);
}
static void peak_max(std::atomic<int>& a, int v) { int c = a.load(std::memory_order_relaxed); while (v > c && !a.compare_exchange_weak(c, v)) {} }
static void on_signal(int) { G.stop.store(true); }

static void set_current_thread_name(const char* name) {
#if defined(_WIN32)
    wchar_t wide[64]{};
    const int n = MultiByteToWideChar(CP_UTF8, 0, name, -1, wide, 64);
    if (n > 0) (void)SetThreadDescription(GetCurrentThread(), wide);
#else
    (void)pthread_setname_np(pthread_self(), name);
#endif
}
static long long current_process_id() {
#if defined(_WIN32)
    return static_cast<long long>(GetCurrentProcessId());
#else
    return static_cast<long long>(getpid());
#endif
}
static std::string default_app_data_dir() {
#if defined(_WIN32)
    const char* base = std::getenv("LOCALAPPDATA");
    std::filesystem::path path = base && *base ? std::filesystem::u8path(base) :
        std::filesystem::path(std::getenv("USERPROFILE") ? std::getenv("USERPROFILE") : ".") / "AppData" / "Local";
    path /= "ChronAura";
    std::error_code ec; std::filesystem::create_directories(path / "runtime", ec);
    std::filesystem::create_directories(path / "filters", ec);
    std::filesystem::create_directories(path / "security", ec);
    return path.u8string();
#else
    return "/var/lib/chronaura-2.3";
#endif
}
static bool log_thread_placement(const char* name, const ca::scheduler::ThreadStatus& status) {
    logmsg("INFO", "scheduler %s: CPU pianificata %d, affinity=%s, policy=%s/%s, priorita' %d/%d",
           name, status.planned_cpu, status.affinity_state.c_str(),
           status.requested_scheduler.c_str(), status.scheduler_state.c_str(),
           status.requested_priority, status.effective_priority);
    const bool ok = ca::scheduler::is_thread_placement_ok(status, true, status.requested_priority > 0);
    if (!status.error.empty() || !ok) {
        logmsg("ERRORE", "scheduler %s fail-closed diagnostic: %s",
               name, status.error.empty() ? "affinity or RT scheduler policy not verified" : status.error.c_str());
    }
    return ok;
}

// ------------------------------------------------------------------ thread di cattura
static void capture_loop(Pcm* cap, Ring* ring, ca::scheduler::RuntimeScheduler* scheduler, int prio) {
    set_current_thread_name("ChronAura Capture");
    log_thread_placement("cattura", scheduler->apply_current_thread(ca::scheduler::ThreadRole::Capture, prio));
    std::vector<int16_t> buf(cap->period * 2 + 16);
    cap->h->prepare(); cap->h->start();
    while (!G.stop.load()) {
        G.cap_state = cap->h->state();
        int w = cap->h->wait(200);
        if (w == 0) { G.cap_timeouts++; continue; }                       // nessun dato (S/PDIF non agganciato?)
        if (w < 0) {
            if (w == -EINTR) continue;
            G.cap_xruns++; note_err("cattura/wait", w);
            if (w != -EPIPE && w != -ESTRPIPE) { rt_logmsg(CAPTURE_LOG_QUEUE,"ERRORE", "cattura/wait: %s", os_error_text(w)); G.fatal = true; return; }
            if (cap->h->recover(w, 1) < 0 || cap->h->start() < 0) { rt_logmsg(CAPTURE_LOG_QUEUE,"ERRORE", "cattura: recupero/riavvio fallito"); G.fatal = true; return; }
            G.cap_epoch.fetch_add(1, std::memory_order_release); // segnala al DSP un buco temporale nella sorgente
            continue;
        }
        long n = cap->h->read_s16(buf.data(), cap->period);
        if (n < 0) {
            if (n == -EAGAIN) continue;
            note_err("cattura/readi", (int)n);
            if (n == -EINTR) continue;
            if (n == -EPIPE || n == -ESTRPIPE) {
                G.cap_xruns++;
                if (cap->h->recover((int)n, 1) < 0 || cap->h->start() < 0) { G.fatal = true; return; }
                G.cap_epoch.fetch_add(1, std::memory_order_release);
                continue;
            }
            rt_logmsg(CAPTURE_LOG_QUEUE,"ERRORE", "cattura: %s", os_error_text((int)n)); G.fatal = true; return;
        }
        int pl = 0, pr = 0;                                               // picco per canale sui campioni PCM appena acquisiti
        for (long i = 0; i < n; i++) {
            int a = std::abs((int)buf[2 * i]), b2 = std::abs((int)buf[2 * i + 1]);
            if (a > pl) pl = a;
            if (b2 > pr) pr = b2;
        }
        peak_max(G.in_peak[0], pl); peak_max(G.in_peak[1], pr); peak_max(G.in_hold[0], pl); peak_max(G.in_hold[1], pr);
        G.cap_frames += (uint64_t)n; if (pl | pr) G.last_signal_ms = now_ms();
        if (ring->write(buf.data(), (size_t)n) < (size_t)n) {
            G.overflows++;
            rt_logmsg(CAPTURE_LOG_QUEUE,"ERRORE", "ring buffer pieno: campioni catturati persi; arresto controllato per evitare una discontinuita' DSP non segnalata");
            G.fatal.store(true, std::memory_order_release);
            return;
        }
    }
}

static bool write_all_s16(PcmStream* h, const int16_t* p, long frames) {
    unsigned no_progress = 0;
    while (frames > 0 && !G.fatal.load()) {
        long r = h->write_frames(p, (uint64_t)frames);
        if (r > 0) { p += r * 2; frames -= r; G.out_frames += (uint64_t)r; no_progress = 0; continue; }
        if (r == 0 || r == -EAGAIN) {
            const int ready = h->wait(50);
            if (ready < 0 && ready != -EINTR) { note_err("uscita S16/wait", ready); G.fatal = true; return false; }
            if (++no_progress >= 100U) { rt_logmsg(DSP_LOG_QUEUE,"ERRORE", "uscita S16: nessun avanzamento per 5 secondi"); G.fatal = true; return false; }
            continue;
        }
        if (r == -EINTR) continue;
        if (r == -EPIPE || r == -ESTRPIPE) {
            G.out_xruns++; note_err("uscita S16/writei", (int)r);
            if (h->recover((int)r, 1) < 0) { rt_logmsg(DSP_LOG_QUEUE,"ERRORE", "uscita S16: recupero fallito"); G.fatal = true; return false; }
            return false; // il blocco puo' essere stato scritto parzialmente: non va ripetuto
        }
        note_err("uscita S16/writei", (int)r); rt_logmsg(DSP_LOG_QUEUE,"ERRORE", "uscita S16: %s", os_error_text((int)r)); G.fatal = true; return false;
    }
    return true;
}

static bool write_all_pcm(PcmStream* h, const uint8_t* p, long frames, size_t frame_bytes) {
    unsigned no_progress = 0;
    while (frames > 0 && !G.fatal.load()) {
        long r = h->write_frames(p, (uint64_t)frames);
        if (r > 0) { p += (size_t)r * frame_bytes; frames -= r; G.out_frames += (uint64_t)r; no_progress = 0; continue; }
        if (r == 0 || r == -EAGAIN) {
            const int ready = h->wait(50);
            if (ready < 0 && ready != -EINTR) { note_err("uscita PCM/wait", ready); G.fatal = true; return false; }
            if (++no_progress >= 100U) { rt_logmsg(DSP_LOG_QUEUE,"ERRORE", "uscita PCM: nessun avanzamento per 5 secondi"); G.fatal = true; return false; }
            continue;
        }
        if (r == -EINTR) continue;
        if (r == -EPIPE || r == -ESTRPIPE) {                              // underrun del DAC: scarta il blocco parziale
            G.out_xruns++; note_err("uscita PCM/writei", (int)r);
            if (h->recover((int)r, 1) < 0) { rt_logmsg(DSP_LOG_QUEUE,"ERRORE", "uscita: recupero fallito"); G.fatal = true; return false; }
            return false; // scartare il blocco parzialmente consegnato e ripartire da prebuffer
        }
        note_err("uscita PCM/writei", (int)r); rt_logmsg(DSP_LOG_QUEUE,"ERRORE", "uscita PCM: %s (DAC scollegato?)", os_error_text((int)r)); G.fatal = true; return false;   // exit 2: systemd lo rilancia
    }
    return true;
}

// DoP256 S32_LE: un frame ALSA e' composto da due parole a 32 bit, L poi R (8 byte).
static bool write_all_dop(PcmStream* h, const uint8_t* p, long frames) {
    unsigned no_progress = 0;
    while (frames > 0 && !G.fatal.load()) {
        long r = h->write_frames(p, (uint64_t)frames);
        if (r > 0) { p += (size_t)r * 8U; frames -= r; G.out_frames += (uint64_t)r; no_progress = 0; continue; }
        if (r == 0 || r == -EAGAIN) {
            const int ready = h->wait(50);
            if (ready < 0 && ready != -EINTR) { note_err("uscita DoP/wait", ready); G.fatal = true; return false; }
            if (++no_progress >= 100U) { rt_logmsg(DSP_LOG_QUEUE,"ERRORE", "uscita DoP: nessun avanzamento per 5 secondi"); G.fatal = true; return false; }
            continue;
        }
        if (r == -EINTR) continue;
        if (r == -EPIPE || r == -ESTRPIPE) {
            G.out_xruns++; note_err("uscita DoP/writei", (int)r);
            if (h->recover((int)r, 1) < 0) { rt_logmsg(DSP_LOG_QUEUE,"ERRORE", "uscita DoP: recupero xrun fallito"); G.fatal = true; return false; }
            return false; // scarta il blocco: dopo XRUN la fase marker del DAC non e' piu' certa
        }
        note_err("uscita DoP/writei", (int)r); rt_logmsg(DSP_LOG_QUEUE,"ERRORE", "uscita DoP: %s", os_error_text((int)r)); G.fatal = true; return false;
    }
    return true;
}

// ------------------------------------------------------------------ diagnostica e controllo (thread NON real-time "ca-ctl")
// Il thread DSP pubblica ogni 250 ms uno Snap (try_lock: non si blocca mai). Questo thread lo legge, aggiunge le misure
// che puo' fare da solo (frame/s sul clock di sistema, picchi d'ingresso, stato PCM) e scrive status.json (schema 2).
// Legge anche il file di controllo scritto dal telecomando, valida, chiede la modifica al DSP e scrive la conferma (ack).
struct Snap {
    char state[16] = "starting";
    double fill_ms = 0, fill_avg_ms = 0, target_ms = 0, ratio_ppm = 0, cpu_pct = 0, max_gap_ms = 0;
    double block_budget_ms = 0, dsp_mean_ms = 0, dsd_encode_pack_mean_ms = 0, alsa_write_mean_ms = 0;
    double dsp_max_ms = 0, dsd_encode_pack_max_ms = 0, alsa_write_max_ms = 0;
    uint64_t timing_blocks = 0, compute_deadline_misses = 0;
    bool locked = false, learning = false, saturated = false;
    bool clock_monitor_enabled = false, clock_monitor_ready = false; double clock_error_ppm = 0.0;
    Peaks pk, hold; uint64_t clips = 0;
    char filter_name[128]{}; char filter_path[512]{}; int L = 0, T = 0, phase = 0; double filter_delay_ms = 0;
    bool eq_on = false, eq_auto = true, drift = true, dither = false; char dither_mode[16] = "off"; double eq_boost_db = 0, gain_manual_db = 0, gain_eff_db = 0, gain_lin = 1; int bits = 24;
};
struct Ack { uint64_t seq = 0; bool ok = false; std::string cmd, code, msg; int64_t t_ms = 0; };
struct CtlCtx {
    Dsp* dsp = nullptr; Ring* ring = nullptr; const Pcm* cap = nullptr; const Pcm* play = nullptr;
    std::string status_path, control_path, scope_path, filter_dir, eq_json, output_mode, dsd_modulator, path_mode; // percorsi control/status/analyzer
    std::string trusted_filter_root, component_public_key, component_target_fingerprint;
    ca::scheduler::RuntimeScheduler* scheduler = nullptr;
    int capture_rt_priority = 65, dsp_rt_priority = 70;
    double prefill_ms = 0; int fs_in = 0, fs_out = 0;
    std::string cfg_filter, cfg_eq, cfg_dither_mode = "tpdf"; double cfg_gain_db = 0; bool cfg_drift = true, cfg_dither = true, clock_monitor_enabled = false;   // valori CONFIGURATI all'avvio
    SpscValueQueue<Snap,4> snapshots; Clock::time_point t_start;
};

using KV = std::pair<std::string, std::string>;
static std::string jstr(const std::string& s) {
    std::string o = "\"";
    for (unsigned char c : s) { if (c == '"' || c == '\\') { o += '\\'; o += (char)c; } else if (c < 0x20) { char b[8]; snprintf(b, sizeof b, "\\u%04x", c); o += b; } else o += (char)c; }
    return o + "\"";
}
static std::string jstr(const char* s) { return jstr(std::string(s ? s : "")); }
static std::string jnum(double v, int prec = 1) { if (!std::isfinite(v)) return "null"; char b[64]; snprintf(b, sizeof b, "%.*f", prec, v); return b; }
static std::string jint(long long v) { return std::to_string(v); }
static std::string jbool(bool b) { return b ? "true" : "false"; }
static std::string obj(std::initializer_list<KV> l) { std::string o = "{"; bool f = true; for (auto& kv : l) { if (!f) o += ','; f = false; o += jstr(kv.first) + ":" + kv.second; } return o + "}"; }
static std::string jint_array(const std::vector<int>& values) {
    std::string out = "[";
    for (size_t i = 0; i < values.size(); ++i) {
        if (i) out += ',';
        out += jint(values[i]);
    }
    return out + "]";
}
static std::string pair_db(double a, double b) { return "[" + jnum(a) + "," + jnum(b) + "]"; }
static double db_of(double lin) { return lin > 1e-10 ? 20 * std::log10(lin) : -200.0; }          // -200 = silenzio digitale
static void write_file_atomic(const std::string& path, const std::string& data) {
    static std::atomic<std::uint64_t> sequence{0};
    const std::string suffix = ".tmp." + std::to_string(current_process_id()) + "." +
                               std::to_string(sequence.fetch_add(1, std::memory_order_relaxed));
#if defined(_WIN32)
    try {
        const std::filesystem::path destination = std::filesystem::u8path(path);
        const std::filesystem::path temporary = std::filesystem::u8path(path + suffix);
        HANDLE file = CreateFileW(temporary.c_str(), GENERIC_WRITE, 0, nullptr, CREATE_NEW,
                                  FILE_ATTRIBUTE_NORMAL, nullptr);
        if (file == INVALID_HANDLE_VALUE) return;
        bool ok = true;
        std::size_t offset = 0;
        while (offset < data.size()) {
            const DWORD chunk = static_cast<DWORD>(std::min<std::size_t>(
                data.size() - offset, static_cast<std::size_t>(std::numeric_limits<DWORD>::max())));
            DWORD written = 0;
            if (!WriteFile(file, data.data() + offset, chunk, &written, nullptr) || written != chunk) {
                ok = false; break;
            }
            offset += written;
        }
        if (ok && !FlushFileBuffers(file)) ok = false;
        CloseHandle(file);
        if (!ok || !MoveFileExW(temporary.c_str(), destination.c_str(),
                                MOVEFILE_REPLACE_EXISTING | MOVEFILE_WRITE_THROUGH)) {
            (void)DeleteFileW(temporary.c_str());
        }
    } catch (...) {
        return;
    }
#else
    const std::string temporary = path + suffix;
    // status.json/scope.json sono letti da Studio (utente diverso: es. volumio,
    // membro del gruppo della directory runtime) mentre l'Engine gira come root: 0600 li renderebbe
    // illeggibili e /api/v1/status resterebbe perennemente "not-connected" (TST-073).
    // 0644 esplicito con fchmod (immune dall'umask del processo); la directory /run
    // resta 2770, quindi nessun accesso pubblico esterno.
    const int fd = ::open(temporary.c_str(), O_WRONLY | O_CREAT | O_EXCL, 0644);
    if (fd < 0) return;
    (void)::fchmod(fd, 0644);
    bool ok = true;
    std::size_t offset = 0;
    while (offset < data.size()) {
        const ssize_t written = ::write(fd, data.data() + offset, data.size() - offset);
        if (written < 0 && errno == EINTR) continue;
        if (written <= 0) { ok = false; break; }
        offset += static_cast<std::size_t>(written);
    }
    if (ok && ::fsync(fd) != 0) ok = false;
    if (::close(fd) != 0) ok = false;
    if (!ok || ::rename(temporary.c_str(), path.c_str()) != 0) {
        (void)::unlink(temporary.c_str());
        return;
    }
    const std::filesystem::path parent = std::filesystem::path(path).parent_path();
    const int dirfd = ::open(parent.empty() ? "." : parent.c_str(), O_RDONLY | O_DIRECTORY);
    if (dirfd >= 0) { (void)::fsync(dirfd); (void)::close(dirfd); }
#endif
}

static std::string role_placement_json(
    const ca::scheduler::RolePlan& plan,
    const ca::scheduler::ThreadStatus& status) {
    const std::string requested_cpu = plan.requested_cpu == ca::scheduler::kAutoCpu
        ? jstr("auto")
        : jint(plan.requested_cpu);
    return obj({
        {"thread_id", status.thread_id > 0
            ? jint(static_cast<long long>(status.thread_id)) : "null"},
        {"requested_cpu", requested_cpu},
        {"planned_cpu", status.planned_cpu >= 0 ? jint(status.planned_cpu) : "null"},
        {"effective_cpu_ids", jint_array(status.effective_cpus)},
        {"processor_group", status.processor_group >= 0 ? jint(status.processor_group) : "null"},
        {"affinity_state", jstr(status.affinity_state)},
        {"requested_scheduler", jstr(status.requested_scheduler)},
        {"scheduler_state", jstr(status.scheduler_state)},
        {"effective_scheduler", jstr(status.effective_scheduler)},
        {"requested_priority", jint(status.requested_priority)},
        {"effective_priority", status.effective_priority >= 0 ? jint(status.effective_priority) : "null"},
        {"error", jstr(status.error)}
    });
}

static std::string scheduler_placement_json(const ca::scheduler::RuntimeSnapshot& snapshot) {
    const auto& capture = snapshot.threads[static_cast<std::size_t>(ca::scheduler::ThreadRole::Capture)];
    const auto& dsp = snapshot.threads[static_cast<std::size_t>(ca::scheduler::ThreadRole::Dsp)];
    const auto& control = snapshot.threads[static_cast<std::size_t>(ca::scheduler::ThreadRole::Control)];
    const auto role_started = [](const ca::scheduler::ThreadStatus& status) {
        return status.affinity_state != "not_started" && status.scheduler_state != "not_started";
    };
    const auto affinity_ok = [](const ca::scheduler::ThreadStatus& status) {
        const bool affinity_ok = status.affinity_state == "verified" || status.affinity_state == "not_requested";
        return affinity_ok;
    };
    const auto role_verified = [&](const ca::scheduler::ThreadStatus& status) {
        return affinity_ok(status) &&
            (status.scheduler_state == "verified" || status.scheduler_state == "observed");
    };
    const auto role_applied = [&](const ca::scheduler::ThreadStatus& status) {
        return affinity_ok(status) &&
            (status.scheduler_state == "verified" || status.scheduler_state == "observed" ||
             status.scheduler_state == "applied_not_readback");
    };
    const bool all_started = role_started(capture) && role_started(dsp) && role_started(control);
    const bool all_verified = all_started && role_verified(capture) && role_verified(dsp) && role_verified(control);
    const bool all_applied = all_started && role_applied(capture) && role_applied(dsp) && role_applied(control);
    const std::string state = !all_started ? "starting" :
        all_verified ? "applied_verified" : all_applied ? "applied_unverified" : "partial";

    std::string dsp_isolation = "unknown";
    std::string dsp_in_isolated_list = "null";
    if (snapshot.topology.kernel_isolation_state == "readable") {
        const bool listed = snapshot.plan.dsp.selected_cpu >= 0 &&
            std::find(snapshot.topology.kernel_isolated_cpus.begin(),
                      snapshot.topology.kernel_isolated_cpus.end(),
                      snapshot.plan.dsp.selected_cpu) != snapshot.topology.kernel_isolated_cpus.end();
        dsp_isolation = listed ? "cpu_list_contains_dsp_cpu" : "dsp_cpu_not_in_isolation_list";
        dsp_in_isolated_list = jbool(listed);
    } else if (snapshot.topology.kernel_isolation_state == "not_supported_or_unverified") {
        dsp_isolation = "not_supported_or_unverified";
    }

    const std::string topology = obj({
        {"online_logical_cpus", jint(snapshot.topology.online_logical_cpus)},
        {"allowed_logical_cpus", jint_array(snapshot.topology.allowed_cpus)},
        {"allowed_state", jstr(snapshot.topology.allowed_state)},
        {"allowed_physical_cores", snapshot.topology.allowed_physical_cores >= 0
            ? jint(snapshot.topology.allowed_physical_cores) : "null"},
        {"topology_state", jstr(snapshot.topology.topology_state)},
        {"processor_group", jint(snapshot.topology.processor_group)},
        {"processor_group_count", jint(snapshot.topology.processor_group_count)}
    });
    const std::string isolation = obj({
        {"kernel_cpu_list_state", jstr(snapshot.topology.kernel_isolation_state)},
        {"dsp_cpu_state", jstr(dsp_isolation)},
        {"dsp_cpu_in_isolated_list", dsp_in_isolated_list},
        {"irq_affinity_state", jstr("not_modified_not_verified")},
        {"system_services_state", jstr("not_managed_by_engine")},
        {"note", jstr("Affinity per thread, isolcpus/cgroup, IRQ affinity e scheduling del kernel sono meccanismi distinti.")}
    });

    return obj({
        {"state", jstr(state)},
        {"profile", jstr(snapshot.plan.profile)},
        {"topology", topology},
        {"isolation", isolation},
        {"pipeline_parallelism", jstr("single_stateful_dsp_thread")},
        {"stereo_parallelism", jstr("existing_simd_not_threaded")},
        {"unused_physical_cores", jint(snapshot.plan.unused_physical_cores)},
        {"capture", role_placement_json(snapshot.plan.capture, capture)},
        {"dsp", role_placement_json(snapshot.plan.dsp, dsp)},
        {"control", role_placement_json(snapshot.plan.control, control)},
        {"capture_cpu", jint(snapshot.plan.capture.selected_cpu)},
        {"capture_scheduler", jstr(capture.effective_scheduler)},
        {"capture_priority", jint(capture.requested_priority)},
        {"dsp_cpu", jint(snapshot.plan.dsp.selected_cpu)},
        {"dsp_scheduler", jstr(dsp.effective_scheduler)},
        {"dsp_priority", jint(dsp.requested_priority)},
        {"control_cpu", jint(snapshot.plan.control.selected_cpu)},
        {"control_scheduler", jstr(control.effective_scheduler)},
        {"note", jstr("Stato affinity/policy rilevato dal thread; non equivale a isolcpus, cgroup, interrupt IRQ o riserva CPU per sistema e Studio.")}
    });
}

static std::string scope_samples_json(const std::int32_t* samples, std::uint32_t frames) {
    std::string out = "[";
    const std::size_t n = (std::size_t)frames * 2U;
    for (std::size_t i = 0; i < n; ++i) { if (i) out += ','; out += jint(samples[i]); }
    out += ']'; return out;
}

static std::string scope_json(const ca::ScopeFrame& s, std::uint64_t dropped) {
    const char* ofmt = s.output_format == ca::SCOPE_FORMAT_S16_LE ? "S16_LE" :
                       s.output_format == ca::SCOPE_FORMAT_S24_3LE ? "S24_3LE" :
                       s.output_format == ca::SCOPE_FORMAT_S32_LE ? "S32_LE" :
                       s.output_format == ca::SCOPE_FORMAT_DOP256 ? "DoP256" : "unavailable";
    const std::string output_note = s.output_format == ca::SCOPE_FORMAT_DOP256
        ? "Uscita DoP256: trasporto non-PCM (samples null); la traccia arancione e' il PCM pre-modulatore, ultimo confine PCM prima della modulazione DSD"
        : "Campioni telemetrici in parole S32 allineate; formato e precisione descrivono l'uscita PCM richiesta.";
    std::string input = obj({{"source", jstr("ring_buffer_read / pre-DSP")}, {"format", jstr("S16_LE")},
        {"rate_hz", jint(s.input_rate)}, {"channels", jint(2)}, {"frames", jint(s.input_frames)},
        {"first_engine_frame", jint((long long)s.input_frame_index)}, {"samples_interleaved", scope_samples_json(s.input.data(), s.input_frames)}});
    const std::string modulator_input = s.output_format == ca::SCOPE_FORMAT_DOP256
        ? obj({{"rate_hz", jint(s.modulator_input_rate)}, {"frames", jint(s.modulator_input_frames)},
               {"first_engine_frame", jint((long long)s.modulator_input_frame_index)},
               {"format", jstr("S32_LE")}, {"valid_bits", jint(32)},
               {"samples_interleaved", s.modulator_input_copied_frames
                    ? scope_samples_json(s.output.data(), s.modulator_input_copied_frames) : "null"}})
        : "null";
    std::string output = obj({{"source", jstr(s.output_format == ca::SCOPE_FORMAT_DOP256 ? "DoP256 transport / pre-backend-write" : "post-DSP / pre-backend-write")}, {"format", jstr(ofmt)},
        {"valid_bits", jint(s.output_valid_bits)}, {"container_bits", jint(s.output_container_bits)},
        {"rate_hz", jint(s.output_rate)}, {"channels", jint(2)}, {"frames", jint(s.output_frames)},
        {"first_engine_frame", jint((long long)s.output_frame_index)}, {"modulator_input", modulator_input},
        {"note", jstr(output_note)}, {"samples_interleaved", s.output_frames ? scope_samples_json(s.output.data(), s.output_frames) : "null"}});
    std::string residual = obj({{"available", "false"}, {"reason", jstr("Sottrazione non calcolata: GUI allineata per istanti engine (first_engine_frame/rate), ma FIFO/prebuffer, write queue e latenza DAC non sono compensati in questo snapshot")}});
    return obj({{"schema", "1"}, {"mode", jstr("scope")}, {"sequence", jint((long long)s.sequence)},
        {"filter_delay_ms", jnum(s.filter_delay_ms, 3)},
        {"input", input}, {"output", output}, {"residual", residual},
        {"dropped_snapshots", jint((long long)dropped)},
        {"clock_note", jstr("Questi sono campioni PCM al confine interno dell'engine, non edge elettrici S/PDIF o timestamp del clock fisico DAC")}}) + "\n";
}

static std::string pcm_json(const Pcm& p, int state, std::initializer_list<KV> measured, std::initializer_list<KV> errors) {
    return obj({{"device", jstr(p.dev)}, {"open", jbool(p.h != nullptr)}, {"pcm_state", state < 0 || !p.h ? "null" : jstr(p.h->state_name(state))},
                {"valid_bits", jint(p.valid_bits)}, {"container_bits", jint(p.container_bits)},
                {"negotiated", obj({{"rate", jint(p.neg_rate)}, {"format", jstr(p.neg_format)}, {"channels", jint(p.neg_channels)},
                                    {"period_frames", jint((long long)p.period)}, {"buffer_frames", jint((long long)p.buffer)},
                                    {"shared_mixer_bypassed", jbool(p.shared_mixer_bypassed)}, {"clock_domain", jstr(p.clock_domain)}})},
                {"measured", obj(measured)}, {"errors", obj(errors)}});
}

static std::string build_json(CtlCtx& c, const Snap& s, const Ack& ak, double cap_fps, double out_fps, double up_s) {
    int ipl = G.in_peak[0].exchange(0), ipr = G.in_peak[1].exchange(0);   // picchi d'ingresso dall'ultima scrittura (sui campioni PCM catturati)
    int hl = G.in_hold[0].load(), hr = G.in_hold[1].load(); int64_t tn = now_ms(), ls = G.last_signal_ms.load();
    double l_in = ls ? (tn - ls) / 1000.0 : -1;
    std::string cap = pcm_json(*c.cap, G.cap_state.load(),
        {{"fps_10s", jnum(cap_fps, 2)}, {"fps_since_start", jnum(up_s > 5 ? G.cap_frames.load() / up_s : -1.0, 2)}, {"frames", jint((long long)G.cap_frames.load())}, {"peak_dbfs", pair_db(db_of(ipl / 32768.0), db_of(ipr / 32768.0))},
         {"hold_dbfs", pair_db(db_of(hl / 32768.0), db_of(hr / 32768.0))}, {"last_signal_age_s", l_in < 0 ? "null" : jnum(l_in, 1)}, {"digital_silence", jbool(l_in < 0 || l_in > 1.0)}},
        {{"xruns", jint((long long)G.cap_xruns.load())}, {"timeouts", jint((long long)G.cap_timeouts.load())}, {"overflows", jint((long long)G.overflows.load())}});
    double dly = G.play_delay.load(); long long pd = (long long)dly;
    std::string play = pcm_json(*c.play, G.play_state.load(),
        {{"fps_10s", jnum(out_fps, 2)}, {"fps_since_start", jnum(up_s > 5 ? G.out_frames.load() / up_s : -1.0, 2)}, {"frames", jint((long long)G.out_frames.load())}, {"delay_frames", dly < 0 ? "null" : jint(pd)},
         {"delay_ms", dly < 0 ? "null" : jnum(1000.0 * pd / c.play->rate, 1)}, {"peak_dbfs", pair_db(db_of(s.pk.out[0]), db_of(s.pk.out[1]))}, {"hold_dbfs", pair_db(db_of(s.hold.out[0]), db_of(s.hold.out[1]))}},
        {{"xruns", jint((long long)G.out_xruns.load())}, {"input_underruns", jint((long long)G.underruns.load())}});
    double ring_ms = 1000.0 * c.ring->fill() / c.fs_in, dacq_ms = dly < 0 ? -1 : 1000.0 * pd / c.play->rate;
    const bool adaptive_dsd = c.output_mode == "dsd256" && (c.dsd_modulator == "ca.temporal.07" || c.dsd_modulator == "ca.dynamic.05");
    double lookahead_ms = adaptive_dsd ? 1000.0 * 16934.0 / 11289600.0 : 0.0;
    const double direct_asrc_ms = c.path_mode == "direct" ? 1000.0 * DirectPcmPath::RIGHT / c.fs_in : 0.0;
    const double direct_asrc_active_ms = s.drift ? direct_asrc_ms : 0.0;
    double tot = dacq_ms < 0 ? -1 : ring_ms + dacq_ms + s.filter_delay_ms + lookahead_ms + direct_asrc_active_ms;
    std::string eqpart = c.eq_json;
    std::string filt = obj({{"name", jstr(s.filter_name)}, {"path", jstr(s.filter_path)}, {"oversampling", jint(s.L)}, {"taps_per_phase", jint(s.T)}, {"total_taps", jint((long long)s.L * s.T)},
                            {"phase", jstr(c.path_mode == "direct" ? "n/a" : (s.phase ? "minima" : "lineare"))}, {"fs_in", jint(c.fs_in)}, {"fs_out", jint(c.fs_out)}, {"delay_ms", jnum(s.filter_delay_ms, 3)}});
    const std::string eq_position = c.path_mode == "direct" ? "Direct Path @ fs_in, senza FIR" : "prima del sovracampionamento (a fs_in)";
    const std::string eq_name = c.cfg_eq == "off" ? "off" : (c.cfg_eq == "amir" || c.cfg_eq == "q-acoustics-3020i-asr-amir" ? "q-acoustics-3020i-asr-amir" : std::filesystem::path(c.cfg_eq).stem().string());
    const std::string eq_label = eq_name == "q-acoustics-3020i-asr-amir" ? "Q Acoustics 3020i – ASR / Amir" : (eq_name == "off" ? "EQ disattivata" : eq_name);
    const std::string eq_source = eq_name == "q-acoustics-3020i-asr-amir" ? "Preset storico locale; provenienza misura da verificare" : (eq_name == "off" ? "nessun EQ" : "Componente CAEQ importato dal Virtual DAC Lab");
    std::string eq = "{\"profile\":" + jstr(eq_name) + ",\"label\":" + jstr(eq_label) + ",\"source\":" + jstr(eq_source) + ",\"loaded\":true,\"active\":" + jbool(s.eq_on) + ",\"auto_headroom\":" + jbool(s.eq_auto) + ",\"boost_db\":" + jnum(s.eq_boost_db, 2) +
                     ",\"position\":" + jstr(eq_position) + "," + eqpart + "}";
    std::string drift = obj({{"enabled", jbool(s.drift)}, {"ratio_ppm", jnum(s.ratio_ppm)},
                             {"clock_monitor_enabled", jbool(s.clock_monitor_enabled)},
                             {"estimated_ppm", s.clock_monitor_ready ? jnum(s.clock_error_ppm, 1) : "null"},
                             {"locked", jbool(s.locked)}, {"learning", jbool(s.learning)}, {"saturated", jbool(s.saturated)},
                             {"fill_ms", jnum(s.fill_ms)}, {"fill_avg_ms", jnum(s.fill_avg_ms)}, {"target_ms", jnum(s.target_ms)}});
    double pkmax = std::max(s.hold.out[0], s.hold.out[1]);
    std::string gain = obj({{"configured_db", jnum(c.cfg_gain_db, 2)}, {"manual_db", jnum(s.gain_manual_db, 2)}, {"effective_db", jnum(s.gain_eff_db, 2)}, {"linear", jnum(s.gain_lin, 5)},
                            {"eq_auto_db", jnum(s.eq_on && s.eq_auto ? -s.eq_boost_db : 0.0, 2)},
                            {"peak_pre_dbfs", pair_db(db_of(s.pk.pre[0]), db_of(s.pk.pre[1]))}, {"hold_pre_dbfs", pair_db(db_of(s.hold.pre[0]), db_of(s.hold.pre[1]))},
                            {"peak_out_dbfs", pair_db(db_of(s.pk.out[0]), db_of(s.pk.out[1]))}, {"hold_out_dbfs", pair_db(db_of(s.hold.out[0]), db_of(s.hold.out[1]))},
                            {"margin_db", pkmax > 0 ? jnum(-db_of(pkmax), 2) : "null"}, {"clips", jint((long long)s.clips)}});
    const bool direct_samples_untouched = c.path_mode == "direct" && !s.eq_on && !s.drift;
    const bool backend_exclusive = c.cap->shared_mixer_bypassed && c.play->shared_mixer_bypassed;
    const std::string direct_state = c.path_mode != "direct" ? "FIR ACTIVE" :
        (s.eq_on && s.drift ? "EQ + ASRC ACTIVE" : s.eq_on ? "EQ ACTIVE" : s.drift ? "ASRC ACTIVE" :
         "DIRECT SAMPLE-PRESERVING / CLOCK UNQUALIFIED");
    const std::string sample_integrity = c.path_mode != "direct" ? "processed" :
        !direct_samples_untouched ? "sample-changing" :
        backend_exclusive ? "sample-preserving-in-engine; backend bypass reported; clock unqualified" :
        "sample-preserving-in-engine; backend mixer/plug may process";
    const std::string clock_integrity = c.path_mode == "direct" && s.drift ? "adaptive-rate"
        : c.path_mode == "direct" && c.clock_monitor_enabled ? "monitor-only" : c.path_mode == "direct" ? "not-disciplined"
        : s.drift ? "adaptive-rate" : "pipeline-clock";
    const std::string timing = obj({
        {"window_blocks", jint((long long)s.timing_blocks)}, {"block_budget_ms", jnum(s.block_budget_ms, 3)},
        {"dsp_mean_ms", jnum(s.dsp_mean_ms, 3)}, {"dsd_encode_pack_mean_ms", jnum(s.dsd_encode_pack_mean_ms, 3)},
        {"audio_write_mean_ms", jnum(s.alsa_write_mean_ms, 3)}, {"audio_write_max_ms", jnum(s.alsa_write_max_ms, 3)},
        {"alsa_write_mean_ms", jnum(s.alsa_write_mean_ms, 3)},
        {"dsp_max_ms", jnum(s.dsp_max_ms, 3)}, {"dsd_encode_pack_max_ms", jnum(s.dsd_encode_pack_max_ms, 3)},
        {"alsa_write_max_ms", jnum(s.alsa_write_max_ms, 3)},
        {"compute_deadline_misses", jint((long long)s.compute_deadline_misses)},
        {"note", jstr("I tempi di scrittura backend sono separati. compute_deadline_misses conta solo DSP PCM + codifica DSD/DoP oltre il budget del blocco; DSD encode include modulazione e packing DoP.")}
    });
    std::string dsp = obj({{"path_mode", jstr(c.path_mode)}, {"direct_state", jstr(direct_state)}, {"sample_integrity", jstr(sample_integrity)}, {"clock_integrity", jstr(clock_integrity)}, {"filter", filt}, {"eq", eq}, {"drift", drift}, {"gain", gain}, {"bits", jint(s.bits)}, {"dither_enabled", jbool(s.dither)}, {"dither_mode", jstr(s.dither_mode)}, {"cpu_pct", jnum(s.cpu_pct)}, {"max_gap_ms", jnum(s.max_gap_ms)}, {"timing", timing}});
    std::string lat = obj({{"ring_ms", jnum(ring_ms)}, {"dac_queue_ms", dacq_ms < 0 ? "null" : jnum(dacq_ms)}, {"dac_buffer_ms", jnum(1000.0 * c.play->buffer / c.play->rate)},
                           {"filter_ms", jnum(s.filter_delay_ms, 3)}, {"direct_asrc_ms", jnum(direct_asrc_active_ms, 3)}, {"modulator_lookahead_ms", jnum(lookahead_ms, 3)}, {"total_ms", tot < 0 ? "null" : jnum(tot)}});
    const auto err_count=ERRLOG.n.load(std::memory_order_acquire);
    const auto err_where=ERRLOG.where.load(std::memory_order_relaxed);
    const auto err_code=ERRLOG.code.load(std::memory_order_relaxed);
    const auto err_time=ERRLOG.t_ms.load(std::memory_order_relaxed);
    std::string err = obj({{"count", jint((long long)err_count)}, {"where", jstr(err_where?err_where:"")},
        {"message", jstr(err_count?os_error_text(err_code):"")}, {"age_s", err_count ? jnum((tn - err_time) / 1000.0, 1) : "null"}});
    std::string ack = obj({{"seq", jint((long long)ak.seq)}, {"cmd", jstr(ak.cmd)}, {"ok", jbool(ak.ok)}, {"code", jstr(ak.code)}, {"message", jstr(ak.msg)}, {"age_s", ak.seq ? jnum((tn - ak.t_ms) / 1000.0, 1) : "null"}});
    const std::string thread_placement = c.scheduler
        ? scheduler_placement_json(c.scheduler->snapshot())
        : obj({{"state", jstr("unavailable")},
               {"note", jstr("Scheduler runtime non disponibile")}});
    std::string startup = obj({{"path_mode", jstr(c.path_mode)}, {"gain_db", jnum(c.cfg_gain_db, 2)}, {"eq", jstr(c.cfg_eq)}, {"filter", jstr(c.cfg_filter)}, {"drift", jbool(c.cfg_drift)}, {"dither", jbool(c.cfg_dither)}, {"dither_mode", jstr(c.cfg_dither_mode)}, {"prefill_ms", jnum(c.prefill_ms, 0)}, {"output_mode", jstr(c.output_mode)}, {"dsd_modulator", jstr(c.dsd_modulator)}, {"dsd_modulator_label", jstr(dsd_profile_display_name(c.dsd_modulator))}, {"thread_placement", thread_placement}});
    return obj({{"schema", "2"}, {"engine", obj({{"version", jstr(VERSION)}, {"pid", jint(current_process_id())}, {"uptime_s", jnum(up_s, 0)}, {"state", jstr(s.state)}, {"path_mode", jstr(c.path_mode)}, {"output_mode", jstr(c.output_mode)}, {"dsd_modulator", jstr(c.dsd_modulator)}, {"dsd_modulator_label", jstr(dsd_profile_display_name(c.dsd_modulator))}})},
                {"capture", cap}, {"dsp", dsp}, {"playback", play}, {"latency", lat}, {"alsa_last_error", err}, {"control", obj({{"last_ack", ack}})},
                {"analyzer", obj({{"mode", jstr(G.analyzer_mode.load(std::memory_order_relaxed) ? "scope" : "off")},
                                  {"pending_snapshots", jint(SCOPE_QUEUE.pending())}, {"dropped_snapshots", jint((long long)SCOPE_QUEUE.dropped())},
                                  {"tap_cost", jstr("one relaxed mode check per DSP block when OFF; sample copy only in SCOPE")}})},
                {"startup", startup}}) + "\n";
}

// Validazione STRETTA: il motore non si fida del telecomando (che a sua volta valida). Ritorna l'esito, mai un'eccezione.
static Ack handle_cmd(CtlCtx* c, const Config& k) {
    Ack a; a.cmd = k.str("cmd", ""); std::string v = k.str("value", ""); a.t_ms = now_ms();
    auto fail = [&](const char* code, const std::string& msg) { a.ok = false; a.code = code; a.msg = msg; return a; };
    auto wait_applied = [&](uint64_t ser) { for (int i = 0; i < 150; i++) { if (c->dsp->applied_serial() >= ser) return true; std::this_thread::sleep_for(std::chrono::milliseconds(20)); } return false; };
    auto done = [&](uint64_t ser, const std::string& okmsg) { if (!wait_applied(ser)) return fail("timeout", "il DSP non ha confermato la modifica entro 3 s"); a.ok = true; a.code = "applied"; a.msg = okmsg; return a; };
    Pending q;
    if (a.cmd == "analyzer_mode") {
        if (v != "off" && v != "scope") return fail("invalid", "analyzer_mode deve essere off oppure scope");
        G.analyzer_mode.store(v == "scope" ? 1 : 0, std::memory_order_release);
        a.ok = true; a.code = "applied"; a.msg = v == "scope"
            ? "Signal Path Analyzer SCOPE attivo; tap PCM a blocchi, analisi fuori dal thread DSP"
            : "Signal Path Analyzer disattivato";
        return a;
    }
    if (a.cmd == "gain_db") {
        if (c->path_mode == "direct") return fail("not_supported", "Direct Path non applica gain o fade: usare una modalità DSP oppure riavviare con un'altra configurazione");
        char* end = nullptr; double g = strtod(v.c_str(), &end);
        if (v.empty() || end == v.c_str() || *end || !std::isfinite(g) || g < -24.0 || g > 0.0) return fail("invalid", "gain_db deve essere un numero in [-24, 0]");
        q.has_gain = true; q.gain_db = g; return done(c->dsp->request(q), "gain manuale " + jnum(g, 1) + " dB applicato con rampa di 30 ms");
    }
    if (a.cmd == "eq") {
        if (c->path_mode == "direct") return fail("restart_required", "in Direct Path l'EQ si configura prima dell'avvio per evitare commutazioni e discontinuità");
        if (v == "amir" || v == "q-acoustics-3020i-asr-amir") v = "on";
        if (v != "off" && v != "on") return fail("invalid", "EQ live accetta on/off; il profilo viene selezionato nella configurazione e richiede riavvio");
        q.has_eq = true; q.eq_on = (v == "on"); return done(c->dsp->request(q), std::string("EQ ") + (q.eq_on ? "attivato" : "disattivato") + " (coefficienti selezionati allo startup)");
    }
    if (a.cmd == "dither") {
        if (c->path_mode == "direct" || c->output_mode != "pcm") return fail("not_supported", "Dither PCM non si applica al Direct Path o alla codifica DSD");
        if (c->dsp->bits() != 16 && c->dsp->bits() != 24 && c->dsp->bits() != 32)
            return fail("not_supported", "Dither non disponibile per la precisione PCM attiva");
        if (v == "on") v = "tpdf"; // compatibilità con il vecchio comando live
        PcmDitherMode parsed;
        if (!parse_pcm_dither_mode(v, parsed)) return fail("invalid", "dither_mode non riconosciuto");
        q.has_dither_mode = true;
        q.dither_mode = parsed;
        const std::string label = v == "off" ? "OFF" : v;
        return done(c->dsp->request(q), "Dither PCM impostato: " + label + " al confine del blocco audio");
    }
    if (a.cmd == "eq_auto") {
        if (c->path_mode == "direct") return fail("not_supported", "eq_auto_headroom non si applica al Direct Path S16");
        if (v != "on" && v != "off") return fail("invalid", "eq_auto deve essere on oppure off");
        q.has_eq_auto = true; q.eq_auto = (v == "on"); return done(c->dsp->request(q), std::string("compensazione automatica del boost EQ ") + (q.eq_auto ? "attiva" : "disattivata"));
    }
    if (a.cmd == "hold_reset") {
        q.hold_reset = true; G.in_hold[0] = 0; G.in_hold[1] = 0; return done(c->dsp->request(q), "picchi massimi azzerati");
    }
    if (a.cmd == "filter") {
        if (c->path_mode == "direct") return fail("not_supported", "Direct Path esclude i filtri FIR");
        bool okn = !v.empty() && v.size() <= 64 && v.size() > 4 && v.compare(v.size() - 4, 4, ".caf") == 0 && v.find("..") == std::string::npos;
        for (unsigned char ch : v) if (!(isalnum(ch) || ch == '_' || ch == '-' || ch == '.')) okn = false;
        if (!okn) return fail("invalid", "nome filtro non valido (solo lettere, cifre, _ - . e suffisso .caf)");
        Filter nf; std::string err;
        const std::string candidate_path=c->filter_dir + "/" + v;
        std::vector<unsigned char> verified_bytes;
        if (!ca::security::verify_filter_path(candidate_path,c->trusted_filter_root,c->component_public_key,
                                              c->component_target_fingerprint,err,verified_bytes))
            return fail("profile_not_trusted",err);
        if (!nf.load_bytes(verified_bytes, candidate_path, err)) return fail("load_failed", err);
        if (!c->dsp->can_swap(nf)) return fail("restart_required", "il filtro " + v + " ha sovracampionamento " + std::to_string(nf.L) + "x (uscita " + std::to_string(nf.L * nf.fs_in) +
                                                " Hz) diverso da quello in uso (" + std::to_string(c->fs_out) + " Hz): serve riaprire il DAC, cioe' riavviare il DSP");
        q.filt = Dsp::prepare(nf);
        const uint64_t serial = c->dsp->request(q);
        if (!serial) return fail("busy", "scambio filtro temporaneamente occupato: reclamazione del buffer precedente in corso");
        return done(serial, "filtro " + v + " caricato e scambiato a caldo (dissolvenza a silenzio)");
    }
    return fail("unknown", "comando sconosciuto: '" + a.cmd + "'");
}

static void ctl_loop(CtlCtx* c) {
    set_current_thread_name("ChronAura Control");
    log_thread_placement("controllo/analyzer",
        c->scheduler->apply_current_thread(ca::scheduler::ThreadRole::Control, 0));
    ca::ScopeFrame latest_scope{};
    Snap latest_snap{}; bool have_snap=false;
    bool have_scope = false;
    auto last_scope_write = Clock::now() - std::chrono::seconds(1);
    bool scope_file_present = false;
    uint64_t last_seq = 0; { Config k0; if (!c->control_path.empty() && k0.load(c->control_path)) last_seq = (uint64_t)k0.num("seq", 0); }   // ignora comandi vecchi
    Ack ack; auto t_w = Clock::now(); uint64_t f0 = G.cap_frames, o0 = G.out_frames; double cap_fps = -1, out_fps = -1; int tick = 0; bool force = true;
    while (!G.stop.load()) {
        c->dsp->reclaim_retired(); // move old CAF deallocation off the audio processing thread
        drain_rt_logs();
        std::this_thread::sleep_for(std::chrono::milliseconds(100));
        if (c->status_path.empty()) continue;
        // Drain tap snapshots on the non-RT control core. If several accumulated,
        // retain only the newest; scope telemetry is intentionally lossy, audio is not.
        bool got_snap=false;
        while(const Snap* frame=c->snapshots.consumer_acquire()){latest_snap=*frame;c->snapshots.consumer_release();got_snap=true;}
        if(got_snap)have_snap=true;
        bool got_scope = false;
        while (const ca::ScopeFrame* frame = SCOPE_QUEUE.consumer_acquire()) {
            std::memcpy(&latest_scope, frame, sizeof(latest_scope));
            SCOPE_QUEUE.consumer_release();
            got_scope = true;
        }
        if (got_scope) have_scope = true;
        if (G.analyzer_mode.load(std::memory_order_acquire) == 1 && have_scope &&
            std::chrono::duration<double>(Clock::now() - last_scope_write).count() >= 0.18) {
            write_file_atomic(c->scope_path, scope_json(latest_scope, SCOPE_QUEUE.dropped()));
            last_scope_write = Clock::now(); scope_file_present = true;
        } else if (G.analyzer_mode.load(std::memory_order_relaxed) == 0 && scope_file_present) {
            std::remove(c->scope_path.c_str()); scope_file_present = false; have_scope = false;
        }
        if (!c->control_path.empty()) { Config k; if (k.load(c->control_path)) { uint64_t sq = (uint64_t)k.num("seq", 0); if (sq > last_seq) { last_seq = sq; ack = handle_cmd(c, k); ack.seq = sq; force = true; } } }
        if (!force && ++tick % 3 != 0) continue;
        force = false;
        auto now = Clock::now(); double dt = std::chrono::duration<double>(now - t_w).count();
        if (dt >= 10.0) { uint64_t f1 = G.cap_frames, o1 = G.out_frames; cap_fps = (double)(f1 - f0) / dt; out_fps = (double)(o1 - o0) / dt; f0 = f1; o0 = o1; t_w = now; }   // frame/s sul clock di sistema, finestra di 10 s (a raffiche da 1 periodo: finestre corte sono imprecise)
        Snap s=have_snap?latest_snap:Snap{};
        write_file_atomic(c->status_path, build_json(*c, s, ack, cap_fps, out_fps, std::chrono::duration<double>(now - c->t_start).count()));
    }
}

// ------------------------------------------------------------------ main
static void usage() {
    puts("uso: chronaura [--config FILE]... [--chiave valore]...\n"
         "     chronaura --list      elenca le schede audio e mostra come vengono risolte\n"
         "Le chiavi sono quelle di chronaura.conf (es. --eq q-acoustics-3020i-asr-amir --drift off --prefill_ms 300).");
}

int main(int argc, char** argv) {
    Config cfg; std::vector<std::pair<std::string, std::string>> cli; bool list = false;
    for (int i = 1; i < argc; i++) {
        std::string a = argv[i];
        if (a == "--help" || a == "-h") { usage(); return 0; }
        if (a == "--version") { puts(VERSION); return 0; }
        if (a == "--list") { list = true; continue; }
        if (a.rfind("--", 0) == 0 && i + 1 < argc) {
            std::string k = a.substr(2), v = argv[++i];
            if (normkey(k) == "config") { if (!cfg.load(v)) { logmsg("ERRORE", "configurazione non leggibile: %s", v.c_str()); return 1; } }
            else cli.push_back({normkey(k), v});
        } else { usage(); return 1; }
    }
    for (auto& kv : cli) cfg.kv[kv.first] = kv.second;
    std::string config_validation_error;
    if (!cfg.validate_numeric(config_validation_error)) {
        logmsg("ERRORE", "configurazione rifiutata: %s", config_validation_error.c_str()); return 64;
    }

    if (list) {
#if defined(_WIN32)
        puts("Endpoint audio WASAPI attivi (enumerazione read-only):");
        for (auto& c : list_cards()) printf("  endpoint %d  direction=%-8s id=%s\n    %s\n", c.idx,
            c.direction == Direction::Capture ? "capture" : "playback", c.id.c_str(), c.name.c_str());
#else
        puts("Schede audio (/proc/asound/cards):");
        for (auto& c : list_cards()) printf("  card %d  id=%-12s %s\n", c.idx, c.id.c_str(), c.name.c_str());
#endif
        std::string why;
        std::string c = resolve_device(cfg, "capture", "", 1, why); printf("cattura  -> %s %s\n", c.empty() ? "(non trovata)" : c.c_str(), c.empty() ? why.c_str() : "");
        why.clear(); std::string p = resolve_device(cfg, "playback", "", 0, why); printf("uscita   -> %s %s\n", p.empty() ? "(non trovata)" : p.c_str(), p.empty() ? why.c_str() : "");
        return 0;
    }

    // Hold a process-wide OS lock for the complete realtime Engine lifetime.
    // The offline Virtual DAC Lab worker obtains the same flock exclusively.
    const char* lock_env = std::getenv("CHRONAURA_ENGINE_LAB_LOCK");
#if defined(_WIN32)
    const std::string app_data = default_app_data_dir();
    const std::string lock_path = (lock_env && *lock_env) ? lock_env : (std::filesystem::path(app_data) / "runtime" / "engine-lab.lock").string();
#else
    const std::string app_data = default_app_data_dir();
    const std::string lock_path = (lock_env && *lock_env) ? lock_env : "/run/chronaura-2.3/engine-lab.lock";
#endif
    ca::RuntimeInterlock runtime_interlock;
    std::string interlock_error;
    if (!runtime_interlock.acquire(lock_path, interlock_error)) {
        logmsg("BLOCCO", "avvio Engine rifiutato dal gate Engine/Lab: %s", interlock_error.c_str());
        return 75; // systemd RestartPreventExitStatus prevents a restart loop while a Lab job owns the lease.
    }

    // --- path di elaborazione: FIR storico oppure Direct PCM sample-preserving
    const std::string path_mode = lower(cfg.str("path_mode", "fir"));
    if (path_mode != "fir" && path_mode != "direct") { logmsg("ERRORE", "path_mode deve essere fir oppure direct"); return 1; }
    Filter flt; std::string err;
    std::vector<unsigned char> verified_filter_bytes;
#if defined(_WIN32)
    const std::string default_filter = (std::filesystem::path(app_data) / "filters" / "x8_lin_1024.caf").string();
    const std::string default_filter_root = (std::filesystem::path(app_data) / "filters").string();
    const std::string default_public_key = (std::filesystem::path(app_data) / "security" / "chronaura-official-public.pem").string();
#else
    const std::string default_filter = "/usr/local/share/chronaura/filters/x8_lin_1024.caf";
    const std::string default_filter_root = "/usr/local/share/chronaura/filters";
    const std::string default_public_key = "/etc/chronaura-2.3/chronaura-official-public.pem";
#endif
    std::string fpath = cfg.str("filter", default_filter);
    const std::string trusted_filter_root=cfg.str("trusted_filter_root",default_filter_root);
    const std::string component_public_key=cfg.str("component_public_key",default_public_key);
    const std::string component_target_fingerprint=cfg.str("component_target_fingerprint","");
    if (path_mode == "direct") {
        const long rate = cfg.num("capture_rate", 44100);
        if (rate < 8000 || rate > 192000) { logmsg("ERRORE", "capture_rate Direct Path fuori range (8000..192000 Hz)"); return 1; }
        flt.L = 1; flt.T = 1; flt.fs_in = (int)rate; flt.phase = 1; flt.c = {1.0};
        flt.name = "Direct Path"; flt.path = "(nessun filtro FIR)"; fpath = flt.path;
    } else if (!ca::security::verify_filter_path(fpath,trusted_filter_root,component_public_key,component_target_fingerprint,err,verified_filter_bytes)) {
        logmsg("BLOCCO", "profilo FIR non attendibile: %s", err.c_str()); return 1;
    } else if (!flt.load_bytes(verified_filter_bytes,fpath,err)) { logmsg("ERRORE", "%s", err.c_str()); return 1; }
    const std::string output_mode = lower(cfg.str("output_mode", "pcm"));
    DspParams dp;
    dp.direct = path_mode == "direct";
    const bool direct_clock_monitor = dp.direct && cfg.flag("direct_clock_monitor", true);
    dp.gain_db = dp.direct ? 0.0 : cfg.dbl("gain_db", -6.0);
    dp.bits = dp.direct ? 32 : (int)cfg.num("bits", 24);
    const std::string configured_dither_mode = lower(cfg.str("dither_mode", cfg.flag("dither", true) ? "tpdf" : "off"));
    if (!parse_pcm_dither_mode(configured_dither_mode, dp.dither_mode)) {
        logmsg("ERRORE", "dither_mode non valido"); return 1;
    }
    dp.dither = !dp.direct && output_mode == "pcm"; // dither_mode decide lo stato effettivo
    const std::string requested_direct_eq = lower(cfg.str("direct_eq", "off"));
    const bool requested_direct_asrc = cfg.flag("direct_asrc", false);
    // TST-110: Direct ASRC is an explicit opt-in for the Direct PCM path only
    // (never Direct->DSD256, which stays 1:1 without ASRC). When enabled, the
    // DriftCtl ratio drives the DirectPcmPath kernel and samples are resampled
    // (state reported as ASRC ACTIVE, never sample-preserving). When disabled,
    // Direct PCM stays strict memcpy and the clock-domain gate below applies.
    dp.direct_asrc = dp.direct && output_mode != "dsd256" && requested_direct_asrc;
    dp.drift = dp.direct ? dp.direct_asrc : cfg.flag("drift", true);
    dp.eq = dp.direct ? "off" : lower(cfg.str("eq", "off")); if (dp.eq == "on") dp.eq = "q-acoustics-3020i-asr-amir";
    if (dp.eq == "amir") dp.eq = "q-acoustics-3020i-asr-amir";
    if (dp.direct && ((requested_direct_asrc && !dp.direct_asrc) || (requested_direct_eq != "off" && requested_direct_eq != "false" && requested_direct_eq != "0"))) {
        logmsg("AVVISO", "Direct Bypass: direct_eq configurato ignorato; direct_asrc conta solo per Direct PCM (mai per Direct->DSD256)");
    }
    if (dp.direct_asrc) logmsg("AVVISO", "Direct PCM con ASRC opt-in attivo: i campioni vengono ricampionati dalla DirectPcmPath (ratio DriftCtl); NON bit-identici, stato ASRC ACTIVE");
    dp.eq_auto_headroom = dp.direct ? false : cfg.flag("eq_auto_headroom", true);
    dp.realtime_peak_limiter = dp.direct ? false : (output_mode == "dsd256" && cfg.flag("realtime_peak_limiter", true));
    dp.limiter_ceiling_dbfs = cfg.dbl("limiter_ceiling_dbfs", -1.0);
    dp.limiter_release_ms = cfg.dbl("limiter_release_ms", 80.0);
    dp.fade_ms = cfg.dbl("fade_ms", 40.0);
    Dsp dsp;
    if (!dsp.init(flt, dp, err)) { logmsg("ERRORE", "%s", err.c_str()); return 1; }
    const int L = flt.L, B = Dsp::B_MAX; const unsigned fs_in = (unsigned)flt.fs_in, fs_out = fs_in * (unsigned)L;
    const std::string dsd_modulator = lower(cfg.str("dsd_modulator", "ca.ref.05"));
    const std::string analyzer_mode = lower(cfg.str("analyzer_mode", "off"));
    if (analyzer_mode != "off" && analyzer_mode != "scope") { logmsg("ERRORE", "analyzer_mode deve essere off oppure scope"); return 1; }
    G.analyzer_mode.store(analyzer_mode == "scope" ? 1 : 0, std::memory_order_relaxed);
    if (output_mode != "pcm" && output_mode != "dsd256") { logmsg("ERRORE", "output_mode deve essere pcm oppure dsd256"); return 1; }
    // Direct 1:1 -> DSD256: native-rate PCM enters the modulator cascade
    // directly (no FIR/EQ/ASRC/gain/dither/limiter). Only the family rates
    // that reach the 11.2896 MHz DSD256 clock by power-of-two half-bands.
    const bool direct_dsd = path_mode == "direct" && output_mode == "dsd256";
    if (direct_dsd && fs_in != 44100U && fs_in != 88200U && fs_in != 176400U) {
        logmsg("ERRORE", "Direct+DSD256 richiede capture_rate 44100, 88200 o 176400 Hz (clock DSD256 11289600 Hz); ricevuto %u Hz", fs_in); return 1;
    }
    std::unique_ptr<Dsd256DoPStreamEncoder> dsd_encoder;
    const unsigned pcm_container_bits = static_cast<unsigned>(cfg.num("pcm_container_bits", 32));
    const SampleFormat pcm_output_format = pcm_container_bits == 16U ? SampleFormat::S16_LE :
        pcm_container_bits == 24U ? SampleFormat::S24_3LE : SampleFormat::S32_LE;
    if (!dp.direct && output_mode == "pcm" &&
        (ca::audio::sample_format_container_bits(pcm_output_format) != pcm_container_bits ||
         !ca::audio::valid_pcm_precision(static_cast<unsigned>(dp.bits), pcm_output_format))) {
        logmsg("ERRORE", "formato PCM non valido: %d bit validi nel contenitore %u bit", dp.bits, pcm_container_bits);
        return 1;
    }
    // TST-110: Direct PCM playback is S32_LE with 16 valid bits (samples
    // left-aligned <<16). Many USB DACs (e.g. miniDSP E30) accept only
    // S32_LE/DSD_U32_BE; asking S16_LE there made the open fail and systemd
    // loop. The DSP core still works on exact S16 words (process_s16).
    SampleFormat play_format = dp.direct ? SampleFormat::S32_LE :
        output_mode == "dsd256" ? SampleFormat::S32_LE : pcm_output_format;
    const unsigned play_valid_bits = output_mode == "dsd256" ? 32U :
        dp.direct ? 16U : static_cast<unsigned>(dp.bits);
    unsigned play_rate = dp.direct ? fs_in : fs_out;
    if (output_mode == "dsd256") {
        if (!direct_dsd && fs_out != 352800U && fs_out != 705600U) { logmsg("ERRORE", "DoP256 richiede un filtro CAF x8 (352800 Hz) o x16 (705600 Hz)"); return 1; }
        // DoP256 viene trasportato come S32_LE PCM a 705.6 kHz: è il formato
        // USB più compatibile con l'E30; il DAC riconosce i marker 0x05/0xFA.
        // Non dipende dal supporto kernel per il formato raw DSD_U32_BE.
        play_format = SampleFormat::S32_LE; play_rate = 705600U;
        dsd_encoder.reset(new Dsd256DoPStreamEncoder(direct_dsd ? fs_in : fs_out, dsd_modulator));
        if (!dsd_encoder->valid()) { logmsg("ERRORE", "configurazione DSD256/modulatore non valida: %s", dsd_modulator.c_str()); return 1; }
    }
    const double prefill_ms = std::max(60.0, cfg.dbl("prefill_ms", 200.0));
    const size_t target = (size_t)(prefill_ms * fs_in / 1000.0);
    size_t ring_cap = 65536; while (ring_cap < target * 4) ring_cap <<= 1;
    Ring ring(ring_cap); DriftCtl ctl(cfg.dbl("drift_tau_s", 30.0), cfg.dbl("drift_max_ppm", 1000.0));
    ClockDriftMonitor clock_monitor; Clock::time_point clock_monitor_last = Clock::now();
#if defined(_WIN32)
    const std::string status_path = cfg.str("status_file", (std::filesystem::path(app_data) / "runtime" / "status.json").string());
#else
    const std::string status_path = cfg.str("status_file", "/run/chronaura-2.3/status.json");
#endif
    if (analyzer_mode == "scope" && status_path.empty()) { logmsg("ERRORE", "analyzer_mode=scope richiede status_file attivo per pubblicare gli snapshot"); return 1; }
    // canale di controllo del telecomando: file key=value scritto in modo atomico accanto allo stato (disattivato se status_file e' vuoto)
#if defined(_WIN32)
    const std::string control_path = cfg.str("control_file", (std::filesystem::path(app_data) / "runtime" / "control").string());
#else
    const std::string control_path = cfg.str("control_file", "/var/lib/chronaura-studio/control");
#endif
    const std::string filter_dir = cfg.str("filter_dir", fpath.find('/') == std::string::npos ? "." : fpath.substr(0, fpath.find_last_of('/')));

    if (dp.direct && !direct_dsd) logmsg("INFO", "%s | DIRECT PCM: nessun FIR, nessun modulatore, S16_LE %u Hz -> %s %u Hz (16 bit validi)%s", VERSION, fs_in, ca::audio::sample_format_name(play_format), fs_out, dp.direct_asrc ? " + ASRC opt-in" : "");
    else if (direct_dsd) logmsg("INFO", "%s | DIRECT 1:1 -> DSD256/DoP: nessun FIR/EQ/ASRC/gain, S16_LE %u Hz -> S32_LE DoP %u Hz", VERSION, fs_in, play_rate);
    else logmsg("INFO", "%s | filtro %s: %dx, %d tap/fase (%d totali), fase %s", VERSION, fpath.c_str(), L, flt.T, L * flt.T, flt.phase ? "minima" : "lineare");
    logmsg("INFO", "ingresso %u Hz -> DSP %u Hz -> uscita %s %u Hz | gain %.2f dB%s | drift %s | EQ %s",
           fs_in, fs_out, output_mode.c_str(), play_rate, dsp.gain_db_effective(),
           dsp.eq_boost_db() > 0 ? " (incl. compensazione EQ)" : "", dp.drift ? "ASRC" : "OFF", dp.eq.c_str());
    if (dp.direct && dp.eq == "off" && !dp.drift) logmsg("INFO", "Direct Path: campioni S16_LE copiati senza conversione DSP; il bit-perfect fisico dipende da backend, clock e dispositivo (clock monitor %s)", direct_clock_monitor ? "passivo" : "OFF");
    logmsg("INFO", "Analyzer %s | tap input pre-DSP / output post-DSP | snapshot ogni 32 blocchi, Control placement adattivo", analyzer_mode.c_str());
    if (dsd_encoder) logmsg("INFO", "DSD256 via DoP: USB PCM S32_LE a 705600 frame/s, marker 0x05/0xFA, profilo %s (%s), ordine %u",
                            dsd_profile_display_name(dsd_modulator).c_str(), dsd_encoder->filter_name(), dsd_encoder->filter_order());

#if defined(_WIN32)
    SetConsoleCtrlHandler([](DWORD type) -> BOOL {
        if (type == CTRL_C_EVENT || type == CTRL_BREAK_EVENT || type == CTRL_CLOSE_EVENT || type == CTRL_SHUTDOWN_EVENT) {
            G.stop.store(true, std::memory_order_release); return TRUE;
        }
        return FALSE;
    }, TRUE);
#else
    struct sigaction sa{}; sa.sa_handler = on_signal; sigaction(SIGTERM, &sa, nullptr); sigaction(SIGINT, &sa, nullptr); signal(SIGPIPE, SIG_IGN);
#endif

    // --- apertura dispositivi (attende che compaiano: boot, USB)
    std::unique_ptr<AudioBackend> audio_backend;
#if defined(_WIN32)
    const std::string backend_name = lower(cfg.str("audio_backend", "wasapi"));
    const std::string wasapi_mode = lower(cfg.str("wasapi_mode", "shared"));
#else
    const std::string backend_name = lower(cfg.str("audio_backend", "alsa"));
    const std::string wasapi_mode = lower(cfg.str("wasapi_mode", "shared"));
#endif
    const ca::audio::AccessMode access_mode = wasapi_mode == "exclusive"
        ? ca::audio::AccessMode::Exclusive : ca::audio::AccessMode::Shared;
    std::string backend_error;
    audio_backend = ca::audio::make_audio_backend(backend_name, backend_error);
    if (!audio_backend) { logmsg("ERRORE", "%s", backend_error.c_str()); return 1; }
    logmsg("INFO", "backend audio: %s", audio_backend->name());
    Pcm cap, play; long wait_s = cfg.num("wait_devices_sec", 30); auto t_end = Clock::now() + std::chrono::seconds(wait_s); int tries = 0;
    for (;;) {
        std::string why, e1, e2;
        std::string cdev = resolve_device(cfg, "capture", "", 1, why);
        std::string pdev = cdev.empty() ? "" : resolve_device(cfg, "playback", "", 0, why);
        bool ok = !cdev.empty() && !pdev.empty();
        if (ok) {
            uint64_t playback_buffer_frames = (uint64_t)cfg.num("playback_buffer", 32768);
            // I modulatori candidati usano due canali paralleli e look-ahead
            // opzionale; un buffer USB DoP minimo da 131072 frame (186 ms)
            // assorbe jitter di scheduling senza ridurre la qualita' del segnale.
            if (output_mode == "dsd256") playback_buffer_frames = std::max<uint64_t>(playback_buffer_frames, 131072U);
            ok = open_pcm(play, *audio_backend, pdev, Direction::Playback, play_format, play_valid_bits, play_rate, (uint64_t)cfg.num("playback_period", 4096), playback_buffer_frames, e1, access_mode);
            if (ok) { ok = open_pcm(cap, *audio_backend, cdev, Direction::Capture, SampleFormat::S16_LE, 16U, fs_in, (uint64_t)cfg.num("capture_period", 1024), (uint64_t)cfg.num("capture_buffer", 16384), e2, access_mode); if (!ok) play.h.reset(); }
            if (!ok) why = e1.empty() ? e2 : e1;
        }
        if (ok) break;
        if (tries++ % 5 == 0) logmsg("AVVISO", "dispositivi non pronti: %s", why.c_str());
        if (G.stop.load() || Clock::now() >= t_end) { logmsg("ERRORE", "impossibile aprire i dispositivi audio"); return 2; }
        std::this_thread::sleep_for(std::chrono::seconds(1));
    }
    if (output_mode == "dsd256" && play.buffer < 131072U) {
        logmsg("ERRORE", "DSD256 richiede almeno 131072 frame di buffer USB (186 ms); backend audio ha negoziato %lu: avvio rifiutato", play.buffer);
        cap.h.reset(); play.h.reset(); return 2;
    }
    // The current ALSA adapter exposes negotiated rates but no trusted shared-clock
    // evidence. Equal nominal rates are NOT proof of a common oscillator.
    if (dp.direct && !direct_dsd && !dp.drift) {
        ca::ClockDomainEvidence evidence; // unknown is the mandatory safe default
        const auto decision = ca::authorize_direct_strict(evidence);
        if (!decision.allowed) {
            logmsg("BLOCCO", "Direct Bit-Perfect Strict non avviato: %s", decision.reason.c_str());
            // TST-110: exit 75 is covered by RestartPreventExitStatus in the
            // engine unit: a configuration gate must fail closed WITHOUT the
            // systemd restart loop (previously exit 78 looped until failed).
            cap.h.reset(); play.h.reset(); return 75;
        }
    }
    if (dp.direct && !direct_dsd) {
        const bool exact_capture = cap.neg_format == "S16_LE" && cap.neg_channels == 2 && cap.neg_rate == fs_in;
        // TST-110: playback may now be S32_LE with 16 valid bits (left-aligned
        // S16 words) on S32-only DACs; S16_LE transport remains accepted.
        const bool playback_words_ok = (play.neg_format == "S16_LE" && play.valid_bits == 16U) ||
                                       (play.neg_format == "S32_LE" && play.valid_bits == 16U);
        const bool exact_playback = playback_words_ok && play.neg_channels == 2 && play.neg_rate == fs_in;
        if (!exact_capture || !exact_playback) {
            logmsg("ERRORE", "Direct PCM rifiutato: negoziazione non identica (capture=%s/%uHz/%uch, playback=%s/%uHz/%uch, validi=%u)",
                   cap.neg_format.c_str(), cap.neg_rate, cap.neg_channels,
                   play.neg_format.c_str(), play.neg_rate, play.neg_channels, play.valid_bits);
            cap.h.reset(); play.h.reset(); return 2;
        }
    }
    logmsg("INFO", "cattura  %s: periodo %lu, buffer %lu frame", cap.dev.c_str(), cap.period, cap.buffer);
    logmsg("INFO", "uscita   %s: periodo %lu, buffer %lu frame (%.0f ms)", play.dev.c_str(), play.period, play.buffer, 1000.0 * play.buffer / play.rate);
    logmsg("INFO", "capacita' buffer uscita %.1f ms (non equivale alla latenza effettiva; la coda DAC viene letta separatamente)",
           1000.0 * play.buffer / play.rate);

    const ca::scheduler::SystemTopology topology = ca::scheduler::detect_system_topology();
    const ca::scheduler::PlacementPlan placement = ca::scheduler::make_placement_plan(
        topology, cfg.cpu_id("cpu_capture"), cfg.cpu_id("cpu_dsp"), cfg.cpu_id("cpu_control"));
    ca::scheduler::RuntimeScheduler scheduler(topology, placement);
    logmsg("INFO", "CPU scheduler: profilo %s, logiche online %d, core fisici consentiti %d, topologia %s",
           placement.profile.c_str(), topology.online_logical_cpus,
           topology.allowed_physical_cores, topology.topology_state.c_str());

    CtlCtx cx; cx.dsp = &dsp; cx.ring = &ring; cx.cap = &cap; cx.play = &play; cx.scheduler = &scheduler;
    cx.status_path = status_path; cx.control_path = control_path;
    cx.scope_path = status_path.empty() ? std::string() : status_path + ".scope.json";
    cx.capture_rt_priority = (int)cfg.num("rt_capture", 65);
    cx.dsp_rt_priority = (int)cfg.num("rt_dsp", 70);
    cx.filter_dir = filter_dir; cx.output_mode = output_mode; cx.dsd_modulator = dsd_modulator; cx.path_mode = path_mode;
    cx.trusted_filter_root=trusted_filter_root; cx.component_public_key=component_public_key; cx.component_target_fingerprint=component_target_fingerprint;
    cx.prefill_ms = prefill_ms; cx.fs_in = (int)fs_in; cx.fs_out = (int)fs_out; cx.cfg_filter = flt.name; cx.cfg_eq = dp.eq; cx.cfg_gain_db = dp.gain_db; cx.cfg_drift = dp.drift; cx.cfg_dither = dp.dither && dp.dither_mode != PcmDitherMode::Off; cx.cfg_dither_mode = dp.direct || output_mode != "pcm" ? "off" : pcm_dither_mode_name(dp.dither_mode); cx.clock_monitor_enabled = direct_clock_monitor; cx.t_start = Clock::now();
    {   // curva dell'EQ CALCOLATA dai coefficienti realmente caricati (non e' una misura), 96 punti log fra 20 Hz e 20 kHz
        std::vector<double> fr; for (int i = 0; i < 96; i++) fr.push_back(20.0 * std::pow(1000.0, i / 95.0));
        std::vector<double> db = dsp.eq().curve_db(fr, fs_in); std::string fs_, ds_, bd_;
        for (size_t i = 0; i < fr.size(); i++) { if (i) { fs_ += ','; ds_ += ','; } fs_ += jnum(fr[i], 1); ds_ += jnum(db[i], 3); }
        for (size_t i = 0; i < dsp.eq().bands.size(); i++) { auto& bd = dsp.eq().bands[i]; auto& bq = dsp.eq().bq[i];
            if (i) bd_ += ',';
            bd_ += obj({{"type", jstr(bd.type)}, {"f_hz", jnum(bd.f, 1)}, {"gain_db", jnum(bd.gain_db, 2)}, {"q_or_s", jnum(bd.q, 3)},
                                           {"b0", jnum(bq.b0, 9)}, {"b1", jnum(bq.b1, 9)}, {"b2", jnum(bq.b2, 9)}, {"a1", jnum(bq.a1, 9)}, {"a2", jnum(bq.a2, 9)}}); }
        cx.eq_json = "\"bands\":[" + bd_ + "],\"curve\":{\"f_hz\":[" + fs_ + "],\"db\":[" + ds_ + "],\"source\":\"calcolata dai coefficienti dei biquad caricati, non misurata\"}";
    }
    std::thread tcap(capture_loop, &cap, &ring, &scheduler, (int)cfg.num("rt_capture", 65));
    // Il thread di diagnostica/controllo esiste solo quando e' configurato un file di stato.
    // Evita un thread inutile nei test/headless e riduce le risorse fisse del player.
    std::thread tctl;
    tctl = std::thread(ctl_loop, &cx);
    // Blocca memoria dopo la creazione dei thread: MCL_FUTURE prima di std::thread
    // puo' impedire la mappatura degli stack quando RLIMIT_MEMLOCK e' basso.
#if defined(_WIN32)
    logmsg("INFO", "Windows: memory locking POSIX non applicabile; scheduling audio tramite MMCSS Pro Audio");
#else
    if (mlockall(MCL_CURRENT | MCL_FUTURE) != 0) logmsg("AVVISO", "mlockall non riuscito (non critico)");
#endif
    set_current_thread_name("ChronAura DSP");
    log_thread_placement("dsp", scheduler.apply_current_thread(
        ca::scheduler::ThreadRole::Dsp, (int)cfg.num("rt_dsp", 70)));

    // --- ciclo principale: scrive a passo del DAC (silenzio finche' il buffer non e' pieno al livello obiettivo)
    std::vector<int16_t> in(2 * (size_t)B);
    std::vector<int32_t> out_pcm(2 * (size_t)dsp.max_out());
    const size_t pcm_frame_bytes = 2U * ca::audio::sample_format_bytes(play_format);
    std::vector<uint8_t> out_pcm_bytes(2U * (size_t)dsp.max_out() * ca::audio::sample_format_bytes(play_format));
    std::vector<uint8_t> silence_pcm_bytes((size_t)B * L * pcm_frame_bytes, 0U);
    std::vector<int16_t> out_direct(2 * (size_t)dsp.max_out()), silence_direct(2 * (size_t)B, 0);
    std::vector<double> out_double(2 * (size_t)dsp.max_out());
    std::vector<uint8_t> out_dsd;
    if (dsd_encoder) {
        // Reserve for the worst block before entering the real-time loop.
        // Bytes = clocks/2 (16 clocks per DoP frame, 8 bytes/frame). Direct
        // 44100 Hz emits 256 clocks/input frame; legacy FIR paths emit
        // 32 (x8) or 16 (x16) clocks/post-FIR frame. max_out() over-reserves
        // safely in every case.
        const size_t bytes_per_frame = direct_dsd ? (size_t)(11289600U / fs_in) / 2U : 16U;
        out_dsd.reserve((size_t)dsp.max_out() * bytes_per_frame);
    }
    std::string dsd_error; dsd_error.reserve(256); // failure text capacity is preallocated off the audio thread
    const long silence_dop_frames = direct_dsd ? (long)B * (long)(11289600U / fs_in) / 16L : (long)B * 16L; // DoP256: 16 bit DSD per frame a 705.6 kframe/s
    std::vector<uint8_t> silence_dop((size_t)silence_dop_frames * 8U);
    for (long f = 0; f < silence_dop_frames; ++f) {
        const uint8_t marker = (f & 1L) ? 0xFAU : 0x05U;
        const uint8_t frame[8] = {0x00U, 0xAAU, 0xAAU, marker, 0x00U, 0xAAU, 0xAAU, marker};
        std::memcpy(silence_dop.data() + (size_t)f * 8U, frame, sizeof frame);
    }
    const long silence_frames = dsd_encoder ? silence_dop_frames : (dp.direct ? (long)B : (long)B * L);
    auto write_silence = [&]() {
        if (dsd_encoder) return write_all_dop(play.h.get(), silence_dop.data(), silence_dop_frames);
        // TST-110: Direct PCM transport is S32_LE/16-valid: silence goes through
        // the generic PCM writer (silence_pcm_bytes is all-zero, L==1 in Direct).
        if (dp.direct) return write_all_pcm(play.h.get(), silence_pcm_bytes.data(), (long)B, pcm_frame_bytes);
        return write_all_pcm(play.h.get(), silence_pcm_bytes.data(), (long)B * L, pcm_frame_bytes);
    };
    // Scrive un blocco gia' elaborato/codificato: non deve mai avanzare due volte
    // lo stato del modulatore DSD, soprattutto durante il fade-out.
    auto write_encoded_block = [&](int pcm_frames) {
        if (!dsd_encoder && dp.direct) {
            // TST-110: pack the exact S16 words left-aligned into the negotiated
            // container (S32_LE/16-valid on S32-only DACs; S16_LE unchanged).
            for (int i = 0; i < pcm_frames * 2; ++i) out_pcm[(size_t)i] = (std::int32_t)((std::int32_t)out_direct[(size_t)i] << 16);
            if (!ca::audio::pack_s32_samples_le(out_pcm.data(), (size_t)pcm_frames * 2U,
                    16U, play_format, out_pcm_bytes.data(), out_pcm_bytes.size())) {
                rt_logmsg(DSP_LOG_QUEUE,"ERRORE", "packing Direct PCM 16-validi in %s non riuscito", ca::audio::sample_format_name(play_format));
                G.fatal = true;
                return false;
            }
            return write_all_pcm(play.h.get(), out_pcm_bytes.data(), pcm_frames, pcm_frame_bytes);
        }
        if (!dsd_encoder) {
            if (!ca::audio::pack_s32_samples_le(out_pcm.data(), (size_t)pcm_frames * 2U,
                    static_cast<unsigned>(dp.bits), play_format, out_pcm_bytes.data(), out_pcm_bytes.size())) {
                rt_logmsg(DSP_LOG_QUEUE,"ERRORE", "packing PCM %u-validi in %s non riuscito", static_cast<unsigned>(dp.bits),
                       ca::audio::sample_format_name(play_format));
                G.fatal = true;
                return false;
            }
            return write_all_pcm(play.h.get(), out_pcm_bytes.data(), pcm_frames, pcm_frame_bytes);
        }
        if (out_dsd.size() % 8U) { rt_logmsg(DSP_LOG_QUEUE,"ERRORE", "packing DoP256 non allineato a frame stereo S32_LE"); G.fatal = true; return false; }
        return write_all_dop(play.h.get(), out_dsd.data(), (long)(out_dsd.size() / 8U));
    };
    double d_proc = 0, d_dsp = 0, d_encode = 0, d_write = 0;
    double sum_dsp = 0, sum_encode = 0, sum_write = 0, max_dsp = 0, max_encode = 0, max_write = 0;
    uint64_t timing_blocks = 0, compute_deadline_misses = 0;
    const double block_budget_ms = 1000.0 * (double)B / (double)fs_in;
    uint64_t last_xr = 0, seen_cap_epoch = G.cap_epoch.load(std::memory_order_acquire); long silent_frames = 0; enum { PRE, RUN } state = PRE;
    double acc = 0, busy_s = 0, max_gap = 0; Peaks accpk; auto t_prev = Clock::now(), t_pub = t_prev, t_warn = t_prev - std::chrono::seconds(10);
    auto publish = [&](bool force) {                                        // nessun lock o I/O: pubblica uno Snap POD su coda SPSC
        auto now = Clock::now(); double dt = std::chrono::duration<double>(now - t_pub).count();
        if (!force && dt < 0.25) return;
        G.play_state = play.h->state(); long dl = -1; G.play_delay = play.h->delay(dl) == 0 ? dl : -1;
        double fill = (double)ring.fill(), avg_ms = ctl.filtered() < 0 ? 1000.0 * fill / fs_in : 1000.0 * ctl.filtered() / fs_in;
        Snap sn; copy_rt_text(sn.state,state==RUN?"running":"prebuffer"); sn.fill_ms = 1000.0 * fill / fs_in; sn.fill_avg_ms = avg_ms; sn.target_ms = prefill_ms; sn.ratio_ppm = (ctl.ratio() - 1) * 1e6;
        sn.clock_monitor_enabled = direct_clock_monitor; sn.clock_monitor_ready = direct_clock_monitor && clock_monitor.ready(); sn.clock_error_ppm = clock_monitor.ppm();
        sn.learning = ctl.learning(); sn.saturated = ctl.saturated();
        sn.locked = state == RUN && dsp.drift_enabled() && !sn.saturated && !sn.learning && std::fabs(avg_ms - 1000.0 * ctl.target() / fs_in) < 3.0;
        sn.cpu_pct = 100.0 * busy_s / std::max(dt, 1e-3); sn.max_gap_ms = 1000.0 * max_gap; sn.pk = accpk; sn.hold = dsp.hold(); sn.clips = dsp.clips();
        sn.block_budget_ms = block_budget_ms; sn.timing_blocks = timing_blocks; sn.compute_deadline_misses = compute_deadline_misses;
        if (timing_blocks) {
            const double denom = (double)timing_blocks;
            sn.dsp_mean_ms = 1000.0 * sum_dsp / denom; sn.dsd_encode_pack_mean_ms = 1000.0 * sum_encode / denom; sn.alsa_write_mean_ms = 1000.0 * sum_write / denom;
        }
        sn.dsp_max_ms = 1000.0 * max_dsp; sn.dsd_encode_pack_max_ms = 1000.0 * max_encode; sn.alsa_write_max_ms = 1000.0 * max_write;
        copy_rt_text(sn.filter_name,dsp.filter_name()); copy_rt_text(sn.filter_path,dsp.filter_path()); sn.L = dsp.L(); sn.T = dsp.T(); sn.phase = dsp.filter_phase(); sn.filter_delay_ms = dsp.filter_delay_ms();
        sn.eq_on = dsp.eq_on(); sn.eq_auto = dsp.eq_auto(); sn.drift = dsp.drift_enabled(); sn.eq_boost_db = dsp.eq_boost_db();
        sn.gain_manual_db = dsp.gain_manual_db(); sn.gain_eff_db = dsp.gain_db_effective(); sn.gain_lin = dsp.gain_linear(); sn.bits = dsp.bits(); sn.dither = dsp.dither_enabled(); copy_rt_text(sn.dither_mode,dsp.dither_mode_label());
        if(auto* slot=cx.snapshots.producer_acquire()){*slot=sn;cx.snapshots.producer_publish();}
        if (dsp.clips() && std::chrono::duration<double>(now - t_warn).count() > 10) { rt_logmsg(DSP_LOG_QUEUE,"AVVISO", "clipping in uscita (%llu campioni): abbassa gain_db", (unsigned long long)dsp.clips()); t_warn = now; }
        busy_s = 0; max_gap = 0; accpk = Peaks();
        sum_dsp = sum_encode = sum_write = max_dsp = max_encode = max_write = 0.0; timing_blocks = 0; compute_deadline_misses = 0;
        t_pub = now;
    };
    while (!G.stop.load() && !G.fatal.load()) {
        { auto tn = Clock::now(); double g = std::chrono::duration<double>(tn - t_prev).count(); max_gap = std::max(max_gap, g); t_prev = tn;
          if (state == RUN && g > 0.040) rt_logmsg(DSP_LOG_QUEUE,"AVVISO", "stallo ciclo audio: %.0f ms (DSP %.1f, DSD/DoP %.1f, audio backend write %.1f ms)", g * 1e3, d_dsp * 1e3, d_encode * 1e3, d_write * 1e3); }
        const uint64_t cap_epoch = G.cap_epoch.load(std::memory_order_acquire);
        if (cap_epoch != seen_cap_epoch) {
            seen_cap_epoch = cap_epoch;
            const size_t discarded = ring.discard_all();
            state = PRE; silent_frames = 0; ctl.start((double)target, 0);
            dsp.reset_stream(); if (dsd_encoder) dsd_encoder->reset(); dsp.force_gain(0.0); dsp.set_target_gain(1.0); dsp.set_ratio(1.0);
            rt_logmsg(DSP_LOG_QUEUE,"AVVISO", "discontinuita' cattura rilevata: scartati %zu frame, reset FIR/EQ/ASRC/modulatore e nuovo prebuffer", discarded);
        }
        size_t fill = ring.fill();
        if (state == PRE) {
            dsp.service(true);                                               // in prebuffer l'uscita e' silenzio: le modifiche si applicano subito
            if (fill >= target && silent_frames >= (long)play.buffer) {
                size_t drop = fill > target ? fill - target : 0;                 // il DAC suona silenzio: scartare l'eccesso e' inudibile
                while (drop > 0) { size_t k = std::min<size_t>(drop, B); ring.read(in.data(), k); drop -= k; }
                state = RUN; if (dsd_encoder) dsd_encoder->reset(); if (dp.direct) dsp.reset_stream(); else { dsp.force_gain(0.0); dsp.set_target_gain(1.0); } dsp.set_ratio(1.0); ctl.start((double)target, cfg.dbl("drift_learn_s", 4.0));
                clock_monitor.start((double)ring.fill()); clock_monitor_last = Clock::now(); acc = 0;
                const char* start_msg = !dp.direct
        ? "buffer a %.0f ms, DAC pieno di silenzio: avvio dell'audio con fade-in"
        : (dp.eq == "off" && !dp.drift
            ? "buffer a %.0f ms, avvio Direct Bit-Perfect (nessun fade sample-domain)"
            : "buffer a %.0f ms, avvio Direct PCM con EQ/ASRC attivi: i campioni vengono elaborati (nessun fade sample-domain)");
    rt_logmsg(DSP_LOG_QUEUE,"INFO", start_msg, prefill_ms);
                fill = ring.fill();
            } else {
                const uint64_t xr_before_silence = G.out_xruns.load(std::memory_order_relaxed);
                if (!write_silence()) {
                    if (G.fatal.load()) break;
                    const uint64_t xr_after_silence = G.out_xruns.load(std::memory_order_acquire);
                    if (xr_after_silence != xr_before_silence) {
                        last_xr = xr_after_silence; state = PRE; silent_frames = 0;
                        dsp.reset_stream(); if (dsd_encoder) dsd_encoder->reset(); ctl.start((double)target, 0);
                        rt_logmsg(DSP_LOG_QUEUE,"AVVISO", "XRUN durante prebuffer silenzioso: reset stato stream e ripetizione del prebuffer");
                        continue;
                    }
                    break;
                }
                silent_frames += silence_frames; publish(false); continue;
            }
        }
        if (fill < (size_t)B) {                                              // ingresso a secco: silenzio e nuovo prefill
            G.underruns++; state = PRE; silent_frames = 0; ctl.start((double)target, 0); if (dsd_encoder) dsd_encoder->reset(); if (dp.direct) dsp.reset_stream();
            rt_logmsg(DSP_LOG_QUEUE,"AVVISO", "ingresso a secco (underrun #%llu): silenzio fino al riempimento", (unsigned long long)G.underruns.load()); continue;
        }
        ring.read(in.data(), B);
        const bool analyzer_enabled = G.analyzer_mode.load(std::memory_order_relaxed) == 1;
        const std::uint64_t input_frame_start = analyzer_enabled
            ? G.dsp_input_frames.fetch_add((std::uint64_t)B, std::memory_order_relaxed) : 0U;
        static std::uint32_t analyzer_divider = 0;
        ca::ScopeFrame* scope_frame = nullptr;
        if (analyzer_enabled && (++analyzer_divider % 32U) == 0U) {
            scope_frame = SCOPE_QUEUE.producer_acquire();
            if (scope_frame) {
                scope_frame->sequence = G.analyzer_sequence.fetch_add(1, std::memory_order_relaxed) + 1;
                scope_frame->input_frame_index = input_frame_start;
                scope_frame->input_rate = fs_in;
                scope_frame->input_frames = (std::uint32_t)B;
                scope_frame->oversampling = (std::uint32_t)L;
                for (int i = 0; i < B * 2; ++i) scope_frame->input[(std::size_t)i] = (std::int32_t)in[(std::size_t)i];
            }
        }
        const uint64_t asrc_overflows_before = dsp.asrc_push_overflows();
        auto t_dsp_start = Clock::now();
        int m;
        if (direct_dsd) {
            // 1:1 conversion only: no FIR/EQ/ASRC/gain/dither/limiter on this
            // path (process_double is forbidden in direct mode). The encoder
            // cascade performs all interpolation to 11.2896 MHz.
            for (int i = 0; i < B * 2; ++i) out_double[(size_t)i] = (double)in[(size_t)i] * (1.0 / 32768.0);
            m = B;
        } else if (dp.direct) m = dsp.process_s16(in.data(), B, out_direct.data());
        else m = dsd_encoder ? dsp.process_double(in.data(), B, out_double.data()) : dsp.process(in.data(), B, out_pcm.data());
        auto t_compute_end = Clock::now();
        if (dsp.asrc_push_overflows() != asrc_overflows_before) {
            rt_logmsg(DSP_LOG_QUEUE,"ERRORE", "ASRC: capacità preallocata esaurita; blocco rifiutato senza allocazioni realtime");
            G.fatal = true;
            break;
        }
        d_dsp = std::chrono::duration<double>(t_compute_end - t_dsp_start).count();
        d_encode = 0.0;
        if (dsd_encoder) {
            const auto t_encode_start = Clock::now();
            dsd_error.clear();
            if (!dsd_encoder->process_block(out_double.data(), (size_t)m, out_dsd, dsd_error)) {
                rt_logmsg(DSP_LOG_QUEUE,"ERRORE", "codifica DoP256: %s", dsd_error.c_str()); G.fatal = true; break;
            }
            if (out_dsd.size() % 8U) { rt_logmsg(DSP_LOG_QUEUE,"ERRORE", "packing DoP256 non allineato a frame stereo S32_LE"); G.fatal = true; break; }
            d_encode = std::chrono::duration<double>(Clock::now() - t_encode_start).count();
        }
        d_proc = d_dsp + d_encode; busy_s += d_proc;
        sum_dsp += d_dsp; sum_encode += d_encode; max_dsp = std::max(max_dsp, d_dsp); max_encode = std::max(max_encode, d_encode);
        ++timing_blocks;
        if ((d_dsp + d_encode) * 1000.0 > block_budget_ms) ++compute_deadline_misses;
        const std::uint64_t output_frame_start = analyzer_enabled
            ? G.dsp_output_frames.fetch_add((std::uint64_t)std::max(0, m), std::memory_order_relaxed) : 0U;
        if (scope_frame && m > 0) {
            scope_frame->output_frame_index = output_frame_start;
            scope_frame->output_rate = play_rate;
            if (dsd_encoder) {
                scope_frame->output_format = ca::SCOPE_FORMAT_DOP256;
                scope_frame->output_container_bits = 32U;
                scope_frame->output_frames = 0; // DoP non e' PCM: non disegnare una falsa waveform
                scope_frame->output_frame_index = G.out_frames.load(std::memory_order_relaxed); // frame DoP gia' inviati al backend audio
                scope_frame->modulator_input_frame_index = output_frame_start;
                scope_frame->modulator_input_rate = fs_out;
                scope_frame->modulator_input_frames = (std::uint32_t)m;
                // TST-100: copia il PCM pre-modulatore (out_double, [-1,1)) nelle
                // parole S32 dello slot output inutilizzato, solo per questo
                // snapshot gia' acquisito a tap attivo: a tap OFF nessun costo.
                scope_frame->modulator_input_copied_frames =
                    (std::uint32_t)std::min<int>(m, (int)ca::SCOPE_OUTPUT_MAX_FRAMES);
                for (std::size_t i = 0; i < (std::size_t)scope_frame->modulator_input_copied_frames * 2U; ++i) {
                    double v = out_double[i];
                    // Scala 2147483647 (non 2^31): v=+1.0 resta in range int32;
                    // la traccia e' solo di presentazione (scope offline).
                    if (!(v >= -1.0)) v = -1.0; else if (v > 1.0) v = 1.0;
                    scope_frame->output[i] = (std::int32_t)(v * 2147483647.0);
                }
                scope_frame->filter_delay_ms = dsp.filter_delay_ms();
            } else if (dp.direct) {
                // TST-110: scope publishes the transport container (S32_LE,
                // 16 valid bits left-aligned) mirroring play_format.
                scope_frame->output_format = play_format == SampleFormat::S16_LE ? ca::SCOPE_FORMAT_S16_LE : ca::SCOPE_FORMAT_S32_LE;
                scope_frame->output_valid_bits = 16U;
                scope_frame->output_container_bits = play_format == SampleFormat::S16_LE ? 16U : 32U;
                scope_frame->output_frames = (std::uint32_t)std::min<int>(m, (int)ca::SCOPE_OUTPUT_MAX_FRAMES);
                for (std::size_t i = 0; i < (std::size_t)scope_frame->output_frames * 2U; ++i) scope_frame->output[i] = (std::int32_t)((std::int32_t)out_direct[i] << 16);
            } else {
                scope_frame->output_format = play_format == SampleFormat::S16_LE ? ca::SCOPE_FORMAT_S16_LE :
                    play_format == SampleFormat::S24_3LE ? ca::SCOPE_FORMAT_S24_3LE : ca::SCOPE_FORMAT_S32_LE;
                scope_frame->output_valid_bits = static_cast<std::uint32_t>(dp.bits);
                scope_frame->output_container_bits = pcm_container_bits;
                scope_frame->output_frames = (std::uint32_t)std::min<int>(m, (int)ca::SCOPE_OUTPUT_MAX_FRAMES);
                for (std::size_t i = 0; i < (std::size_t)scope_frame->output_frames * 2U; ++i) scope_frame->output[i] = out_pcm[i];
            }
            SCOPE_QUEUE.producer_publish();
        }
        { Peaks pk = dsp.take_peaks(); for (int ch = 0; ch < 2; ch++) { accpk.pre[ch] = std::max(accpk.pre[ch], pk.pre[ch]); accpk.out[ch] = std::max(accpk.out[ch], pk.out[ch]); } }
        if (dp.drift) {
            ctl.observe((double)fill, (double)m / fs_out); acc += (double)m / fs_out;
            if (acc >= 0.1) { dsp.set_ratio(ctl.update(fs_in, acc)); acc = 0; }
        }
        if (G.cap_epoch.load(std::memory_order_acquire) != seen_cap_epoch) {
            // Il blocco DSP e' stato calcolato mentre la cattura segnalava una discontinuita': non inviarlo.
            continue;
        }
        auto tw = Clock::now();
        const uint64_t xr_before_write = G.out_xruns.load(std::memory_order_relaxed);
        bool wrote = write_encoded_block(m);
        if (!wrote) {
            if (G.fatal.load()) break;
            const uint64_t xr_after_write = G.out_xruns.load(std::memory_order_acquire);
            if (xr_after_write != xr_before_write) {
                last_xr = xr_after_write; state = PRE; silent_frames = 0;
                ctl.start((double)target, 0); dsp.reset_stream(); if (dsd_encoder) dsd_encoder->reset();
                if (!dp.direct) { dsp.force_gain(0.0); dsp.set_target_gain(1.0); }
                dsp.set_ratio(1.0);
                rt_logmsg(DSP_LOG_QUEUE,"AVVISO", "XRUN playback: blocco parziale scartato, stato DSP/ASRC/DSD azzerato e marker DoP riacquisiti dal prebuffer silenzioso");
                continue;
            }
            break;
        }
        d_write = std::chrono::duration<double>(Clock::now() - tw).count();
        sum_write += d_write; max_write = std::max(max_write, d_write);
        if (direct_clock_monitor) {
            const auto cm_now = Clock::now();
            const double cm_dt = std::chrono::duration<double>(cm_now - clock_monitor_last).count();
            clock_monitor.observe((double)ring.fill(), cm_dt, fs_in);
            clock_monitor_last = cm_now;
        }
        uint64_t xr = G.out_xruns.load();
        if (xr != last_xr) {                                                 // glitch del DAC: il suo buffer e' vuoto -> ripartenza controllata
            last_xr = xr; state = PRE; silent_frames = 0; ctl.start((double)target, 0); dsp.reset_stream(); if (dsd_encoder) dsd_encoder->reset();
            rt_logmsg(DSP_LOG_QUEUE,"AVVISO", dp.direct ? "xrun del DAC (#%llu): riparto dopo prebuffer, senza fade sample-domain" : "xrun del DAC (#%llu): riparto con silenzio e fade-in", (unsigned long long)xr);
        }
        publish(false);
    }

    // --- spegnimento pulito: fade-out, drain, nessun click
    bool crashed = G.fatal.load();
    if (!crashed) {
        if (dp.direct && !direct_dsd) {
            // Strict Direct Path cannot fade samples without ceasing to be sample-preserving.
            play.h->drain();
        } else {
        dsp.set_target_gain(0.0); int blocks = (int)(dp.fade_ms * 1e-3 * fs_in / B) + 3;
        for (int i = 0; i < blocks; i++) {
            if (state == RUN && ring.fill() >= (size_t)B) {
                ring.read(in.data(), B);
                int m;
                if (direct_dsd) { for (int i2 = 0; i2 < B * 2; ++i2) out_double[(size_t)i2] = (double)in[(size_t)i2] * (1.0 / 32768.0); m = B; }
                else m = dsd_encoder ? dsp.process_double(in.data(), B, out_double.data()) : dsp.process(in.data(), B, out_pcm.data());
                if (dsd_encoder) {
                    dsd_error.clear();
                    if (!dsd_encoder->process_block(out_double.data(), (size_t)m, out_dsd, dsd_error) || out_dsd.size()%8U) { rt_logmsg(DSP_LOG_QUEUE,"ERRORE", "fade-out DoP256: %s", dsd_error.c_str()); break; }
                }
                if (!write_encoded_block(m)) break;
            } else if (!write_silence()) break;
        }
        play.h->drain();
        }
    }
    G.stop = true; tcap.join(); if (tctl.joinable()) tctl.join(); cap.h.reset(); play.h.reset();
    if (!status_path.empty()) { remove(status_path.c_str()); remove((status_path + ".scope.json").c_str()); }
    logmsg("INFO", "arresto %s (underrun ingresso %llu, xrun uscita %llu, xrun cattura %llu, overflow %llu, clip %llu)", crashed ? "ANOMALO" : "pulito",
           (unsigned long long)G.underruns.load(), (unsigned long long)G.out_xruns.load(), (unsigned long long)G.cap_xruns.load(),
           (unsigned long long)G.overflows.load(), (unsigned long long)dsp.clips());
    return crashed ? 2 : 0;
}
