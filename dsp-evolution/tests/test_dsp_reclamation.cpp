#include "../src/dsp.hpp"
#include "../src/dsd_stream.hpp"
#include <cassert>
#include <iostream>
#include <atomic>
#include <cstdlib>
#include <new>

static std::atomic<bool> g_track{false};
static std::atomic<unsigned> g_allocations{0}, g_deallocations{0};
#if defined(__GNUC__) || defined(__clang__)
#define CHRONAURA_NOINLINE __attribute__((noinline))
#elif defined(_MSC_VER)
#define CHRONAURA_NOINLINE __declspec(noinline)
#else
#define CHRONAURA_NOINLINE
#endif
CHRONAURA_NOINLINE void* operator new(std::size_t n) {
    if (g_track.load(std::memory_order_relaxed)) ++g_allocations;
    if (void* p = std::malloc(n)) return p;
    throw std::bad_alloc();
}
CHRONAURA_NOINLINE void* operator new[](std::size_t n) {
    if (g_track.load(std::memory_order_relaxed)) ++g_allocations;
    if (void* p = std::malloc(n)) return p;
    throw std::bad_alloc();
}
CHRONAURA_NOINLINE void operator delete(void* p) noexcept { if(g_track.load(std::memory_order_relaxed)) ++g_deallocations; std::free(p); }
CHRONAURA_NOINLINE void operator delete[](void* p) noexcept { if(g_track.load(std::memory_order_relaxed)) ++g_deallocations; std::free(p); }
CHRONAURA_NOINLINE void operator delete(void* p, std::size_t) noexcept { if(g_track.load(std::memory_order_relaxed)) ++g_deallocations; std::free(p); }
CHRONAURA_NOINLINE void operator delete[](void* p, std::size_t) noexcept { if(g_track.load(std::memory_order_relaxed)) ++g_deallocations; std::free(p); }

static ca::Filter make_filter(const char* name, double phase0, double phase1) {
    ca::Filter f; f.L=2; f.T=8; f.fs_in=44100; f.phase=0; f.name=name; f.path=name;
    f.c.assign(16,0.0); f.c[0]=phase0; f.c[8]=phase1; return f;
}

int main() {
    ca::Filter initial=make_filter("initial.caf",1.0,1.0);
    ca::DspParams params; params.eq="off"; params.bits=24; params.drift=false; params.seed=1;
    ca::Dsp dsp; std::string error;
    if(!dsp.init(initial,params,error)){std::cerr<<error<<"\n";return 1;}

    ca::Filter replacement=make_filter("replacement.caf",1.0,1.0);
    auto prepared=ca::Dsp::prepare(replacement);
    ca::Pending update; update.filt=prepared;
    const auto serial=dsp.request(update);
    if(serial==0){std::cerr<<"initial filter request rejected\n";return 2;}
    prepared.reset(); update.filt.reset(); // DSP pending slot is now the only owner.
    g_allocations=0; g_deallocations=0; g_track=true;
    dsp.service(true);                  // simulated audio/prebuffer thread
    g_track=false;
    if(g_allocations.load()!=0 || g_deallocations.load()!=0) {
        std::cerr<<"audio service allocated or freed memory during filter swap\n";return 6;
    }
    if(dsp.applied_serial()!=serial || dsp.filter_name()!="replacement.caf") {
        std::cerr<<"filter was not swapped at the silent boundary\n";return 3;
    }

    ca::Pending second; second.filt=ca::Dsp::prepare(replacement);
    if(dsp.request(second)!=0) {
        std::cerr<<"second swap must be back-pressured until non-RT reclamation\n";return 4;
    }
    g_track=true;
    dsp.reclaim_retired();              // simulated non-RT control thread
    g_track=false;
    if(g_deallocations.load()==0) {
        std::cerr<<"retired coefficient buffer was not freed by the control-thread reclaim\n";return 7;
    }
    if(dsp.request(second)==0) {
        std::cerr<<"swap should be accepted after retired storage is reclaimed\n";return 5;
    }

    // The steady-state FIR processing path must not allocate/free either.
    // All input/output storage is prepared before allocation tracking starts.
    int16_t pcm[256U * 2U]{};
    double pcm_out[256U * 2U * 2U]{};
    g_allocations=0; g_deallocations=0; g_track=true;
    for (int i=0;i<32;++i) {
        const int produced=dsp.process_double(pcm,256,pcm_out);
        if (produced<=0) { g_track=false; std::cerr<<"DSP process_double returned no frames\n";return 8; }
    }
    g_track=false;
    if(g_allocations.load()!=0 || g_deallocations.load()!=0) {
        std::cerr<<"steady-state DSP process_double allocated or freed memory\n";return 9;
    }

    // DSD256 DoP candidate path (non-reference modulator): its large workspaces
    // and output buffer must be preallocated before the realtime block call.
    ca::Dsd256DoPStreamEncoder dop(352800U,"ca.temporal.07");
    if(!dop.valid()) { std::cerr<<"DSD256 DoP test encoder is not valid\n";return 10; }
    double dsd_input[256U * 2U]{};
    std::vector<uint8_t> packed; packed.reserve(8192U);
    std::string dsd_error;
    g_allocations=0; g_deallocations=0; g_track=true;
    const bool dsd_ok=dop.process_block(dsd_input,256U,packed,dsd_error);
    g_track=false;
    if(!dsd_ok) { std::cerr<<"DSD256 DoP process failed: "<<dsd_error<<"\n";return 11; }
    if(g_allocations.load()!=0 || g_deallocations.load()!=0) {
        std::cerr<<"DSD256 DoP block allocated or freed memory\n";return 12;
    }
    std::cout<<"PASS RT allocation audit: filter hot-swap, steady-state PCM DSP and DSD256 DoP block perform zero allocations/deallocations; old filter storage is reclaimed by control thread\n";
    return 0;
}
