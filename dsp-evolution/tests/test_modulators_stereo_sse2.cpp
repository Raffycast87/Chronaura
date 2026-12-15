#include "../src/dsd_modulators_stereo_sse2.hpp"
#include "../src/advanced_candidates_v1.hpp"
#include "../src/dsd_multistage32.hpp"
#include "../src/dsd_stream.hpp"
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <limits>

static constexpr double PI=3.141592653589793238462643383279502884;
static std::uint64_t mix(std::uint64_t& s) noexcept { s ^= s>>12; s ^= s<<25; s ^= s>>27; return s*2685821657736338717ULL; }

static bool test_reference() {
    constexpr std::size_t n=500000;
    ca::DsdReferenceModulator l("ca.ref.05"), r("ca.ref.05");
    ca::DsdReferenceStereoModulator pair("ca.ref.05");
    std::uint64_t state=0x94d049bb133111ebULL;
    std::string err;
    for(std::size_t i=0;i<n;++i){
        const double t=static_cast<double>(i)/11289600.0;
        double x=0.29*std::sin(2*PI*997*t)+0.05*std::sin(2*PI*17311*t+0.21);
        double y=0.25*std::sin(2*PI*1301*t+0.17)-0.04*std::sin(2*PI*11003*t);
        x += (static_cast<double>(mix(state)>>11)*(1.0/9007199254740992.0)-0.5)*1.0e-5;
        y += (static_cast<double>(mix(state)>>11)*(1.0/9007199254740992.0)-0.5)*1.0e-5;
        std::uint8_t bl=0,br=0,sl=0,sr=0;
        if(!l.process_sample(x,sl,err)||!r.process_sample(y,sr,err)||!pair.process(x,y,bl,br,err)){
            std::printf("FAIL reference fault at %zu: %s\n",i,err.c_str());return false;
        }
        if(bl!=sl||br!=sr){std::printf("FAIL reference bit mismatch at %zu: %u/%u vs %u/%u\n",i,bl,br,sl,sr);return false;}
    }
    std::printf("PASS reference stereo SSE2 bit-identical (%zu stereo clocks)\n",n);return true;
}

static bool test_feedback() {
    constexpr std::size_t n=500000;
    chronaura::advanced::ErrorFeedback1Bit l,r;
    ca::stereo_sse2::ErrorFeedback1Bit pair;
    std::uint64_t state=0x9e3779b97f4a7c15ULL;
    for(std::size_t i=0;i<n;++i){
        const double t=static_cast<double>(i)/11289600.0;
        double x=0.31*std::sin(2*PI*997*t)+0.07*std::sin(2*PI*17311*t+0.21);
        double y=0.27*std::sin(2*PI*1301*t+0.17)-0.05*std::sin(2*PI*11003*t);
        if((i%65537U)<128U){x*=0.12;y*=0.15;}
        x += (static_cast<double>(mix(state)>>11)*(1.0/9007199254740992.0)-0.5)*1.0e-5;
        y += (static_cast<double>(mix(state)>>11)*(1.0/9007199254740992.0)-0.5)*1.0e-5;
        std::uint8_t bl=0,br=0,sl=0,sr=0;
        if(!l.process(x,sl)||!r.process(y,sr)||!pair.process(x,y,bl,br)){std::puts("FAIL feedback fault");return false;}
        if(bl!=sl||br!=sr){std::printf("FAIL feedback bit mismatch at %zu: %u/%u vs %u/%u\n",i,bl,br,sl,sr);return false;}
    }
    if(pair.max_abs_v()!=std::max(l.stats().max_abs_v,r.stats().max_abs_v)){std::puts("FAIL feedback diagnostics mismatch");return false;}
    std::printf("PASS feedback stereo SSE2 bit-identical (%zu stereo clocks)\n",n);return true;
}
static bool test_multistage() {
    constexpr std::size_t n=500000;
    ChronAuraMASH32DSD256R2 l,r;
    ca::stereo_sse2::Multistage32 pair;
    std::uint64_t state=0xd1b54a32d192ed03ULL;
    for(std::size_t i=0;i<n;++i){
        const double t=static_cast<double>(i)/11289600.0;
        double x=0.32*std::sin(2*PI*997*t)+0.06*std::sin(2*PI*17311*t+0.21);
        double y=0.28*std::sin(2*PI*1301*t+0.17)-0.05*std::sin(2*PI*11003*t);
        if((i%65537U)<128U){x*=0.12;y*=0.15;}
        x += (static_cast<double>(mix(state)>>11)*(1.0/9007199254740992.0)-0.5)*1.0e-5;
        y += (static_cast<double>(mix(state)>>11)*(1.0/9007199254740992.0)-0.5)*1.0e-5;
        std::uint8_t bl=0,br=0,sl=0,sr=0;
        if(!l.process(x,sl)||!r.process(y,sr)||!pair.process(x,y,bl,br)){std::printf("FAIL multistage fault at %zu\n",i);return false;}
        if(bl!=sl||br!=sr){std::printf("FAIL multistage bit mismatch at %zu: %u/%u vs %u/%u\n",i,bl,br,sl,sr);return false;}
    }
#if defined(CHRONAURA_MASH32_ENABLE_DIAGNOSTICS)
    const auto& pl=pair.diagnostics(); const auto& dl=l.diagnostics(); const auto& dr=r.diagnostics();
    if(pl.samples!=500000U || dl.samples!=500000U || dr.samples!=500000U || pl.faults!=0 ||
       pl.max_abs_final_v!=std::max(dl.max_abs_final_v,dr.max_abs_final_v)){
        std::printf("FAIL multistage diagnostics mismatch samples=%llu expected=500000 scalar=%llu/%llu faults=%llu max=%.17g scalar=%.17g\n",(unsigned long long)pl.samples,(unsigned long long)dl.samples,(unsigned long long)dr.samples,(unsigned long long)pl.faults,pl.max_abs_final_v,std::max(dl.max_abs_final_v,dr.max_abs_final_v));return false;
    }
#endif
    std::printf("PASS multistage stereo SSE2 bit-identical (%zu stereo clocks)\n",n);return true;
}
int main(){return (test_reference()&&test_feedback()&&test_multistage())?0:1;}
