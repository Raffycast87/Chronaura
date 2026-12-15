#include "../src/adaptive_stereo_sse2.hpp"
#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <vector>

using namespace chronaura::advanced;
constexpr std::size_t W = 16934;
constexpr std::size_t N = 1200000;
constexpr double FS = 11289600.0;
using Clock = std::chrono::steady_clock;

struct Result { double seconds; std::uint64_t hash; };
static std::uint64_t mix(std::uint64_t h, std::uint8_t a, std::uint8_t b) {
    h ^= a; h *= 1099511628211ULL; h ^= b; h *= 1099511628211ULL; return h;
}

template <std::size_t Order, class CfgFn>
Result run_scalar(const std::vector<double>& l, const std::vector<double>& r, CfgFn cfgfn) {
    const auto cfg = cfgfn();
    AdaptiveBlend1Bit<Order> ml(cfg, FS), mr(cfg, FS);
    LookaheadPeakDelay<W> dl, dr;
    for (std::size_t i=0;i<W;++i) { double x,p; bool q; dl.push(0,x,p,q); dr.push(0,x,p,q); }
    std::uint64_t h=1469598103934665603ULL;
    const auto t0=Clock::now();
    for (std::size_t i=0;i<l.size();++i) {
        double xl=0,pl=0,xr=0,pr=0; bool ol=false,orr=false;
        dl.push(l[i],xl,pl,ol); dr.push(r[i],xr,pr,orr);
        if (ol && orr) { std::uint8_t bl=0,br=0; if(!ml.process(xl,pl,bl)||!mr.process(xr,pr,br)) return {0,0}; h=mix(h,bl,br); }
    }
    const auto t1=Clock::now();
    return {std::chrono::duration<double>(t1-t0).count(),h};
}

template <std::size_t Order, class CfgFn>
Result run_simd(const std::vector<double>& l, const std::vector<double>& r, CfgFn cfgfn) {
    const auto cfg = cfgfn();
    AdaptiveBlend1BitStereoSse2<Order> mod(cfg, FS);
    LookaheadPeakDelay<W> dl, dr;
    for (std::size_t i=0;i<W;++i) { double x,p; bool q; dl.push(0,x,p,q); dr.push(0,x,p,q); }
    std::uint64_t h=1469598103934665603ULL;
    const auto t0=Clock::now();
    for (std::size_t i=0;i<l.size();++i) {
        double xl=0,pl=0,xr=0,pr=0; bool ol=false,orr=false;
        dl.push(l[i],xl,pl,ol); dr.push(r[i],xr,pr,orr);
        if (ol && orr) { std::uint8_t bl=0,br=0; if(!mod.process(xl,xr,pl,pr,bl,br)) return {0,0}; h=mix(h,bl,br); }
    }
    const auto t1=Clock::now();
    return {std::chrono::duration<double>(t1-t0).count(),h};
}

template <std::size_t Order, class CfgFn>
void measure(const char* label, CfgFn cfgfn, const std::vector<double>& l, const std::vector<double>& r) {
    std::array<double,5> scalar{}, simd{}; std::uint64_t hs=0,hv=0;
    for (unsigned k=0;k<5;++k) {
        const auto a=run_scalar<Order>(l,r,cfgfn); const auto b=run_simd<Order>(l,r,cfgfn);
        scalar[k]=a.seconds; simd[k]=b.seconds; hs=a.hash; hv=b.hash;
    }
    std::sort(scalar.begin(),scalar.end()); std::sort(simd.begin(),simd.end());
    std::printf("%-20s scalar=%.6fs SSE2=%.6fs speedup=%.3fx hash=%s\n",label,scalar[2],simd[2],scalar[2]/simd[2],hs==hv?"identical":"MISMATCH");
}

int main() {
    std::vector<double> l(N),r(N);
    for (std::size_t i=0;i<N;++i) {
        const double t=static_cast<double>(i)/FS;
        l[i]=0.21*std::sin(2.0*3.141592653589793*997.0*t)+0.08*std::sin(2.0*3.141592653589793*19001.0*t+0.3);
        r[i]=0.19*std::sin(2.0*3.141592653589793*1301.0*t+0.71)+0.07*std::sin(2.0*3.141592653589793*22003.0*t);
        if ((i%17321U)<8U) { l[i]*=1.7; r[i]*=1.65; }
        l[i]=std::max(-0.49,std::min(0.49,l[i])); r[i]=std::max(-0.49,std::min(0.49,r[i]));
    }
    measure<7>("temporal-order-7", []{return temporal_config();},l,r);
    measure<5>("dynamic-order-5", []{return dynamic_config();},l,r);
}
