#include "../src/dsd_modulators_stereo_sse2.hpp"
#include "../src/advanced_candidates_v1.hpp"
#include "../src/dsd_multistage32.hpp"
#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <limits>
#include <vector>

static constexpr double PI=3.141592653589793238462643383279502884;
static volatile std::uint64_t sink=0;
static double measure_feedback(const std::vector<double>& l,const std::vector<double>& r,bool simd){
    using C=std::chrono::steady_clock; auto t0=C::now(); std::uint64_t h=1469598103934665603ULL;
    if(simd){ca::stereo_sse2::ErrorFeedback1Bit p;for(std::size_t i=0;i<l.size();++i){std::uint8_t a=0,b=0;if(!p.process(l[i],r[i],a,b)) return std::numeric_limits<double>::quiet_NaN();h=(h^a)*1099511628211ULL;h=(h^b)*1099511628211ULL;}}
    else {chronaura::advanced::ErrorFeedback1Bit a,b;for(std::size_t i=0;i<l.size();++i){std::uint8_t x=0,y=0;if(!a.process(l[i],x)||!b.process(r[i],y)) return std::numeric_limits<double>::quiet_NaN();h=(h^x)*1099511628211ULL;h=(h^y)*1099511628211ULL;}}
    auto t1=C::now();sink^=h;return std::chrono::duration<double>(t1-t0).count();
}
static double measure_mash(const std::vector<double>& l,const std::vector<double>& r,bool simd){
    using C=std::chrono::steady_clock; auto t0=C::now(); std::uint64_t h=1469598103934665603ULL;
    if(simd){ca::stereo_sse2::Multistage32 p;for(std::size_t i=0;i<l.size();++i){std::uint8_t a=0,b=0;if(!p.process(l[i],r[i],a,b)) return std::numeric_limits<double>::quiet_NaN();h=(h^a)*1099511628211ULL;h=(h^b)*1099511628211ULL;}}
    else {ChronAuraMASH32DSD256R2 a,b;for(std::size_t i=0;i<l.size();++i){std::uint8_t x=0,y=0;if(!a.process(l[i],x)||!b.process(r[i],y)) return std::numeric_limits<double>::quiet_NaN();h=(h^x)*1099511628211ULL;h=(h^y)*1099511628211ULL;}}
    auto t1=C::now();sink^=h;return std::chrono::duration<double>(t1-t0).count();
}
static void report(const char* name,double scalar,double simd,std::size_t n){
    std::printf("%s scalar=%.6fs SSE2=%.6fs speedup=%.3fx scalar=%.2f ns/ch SSE2=%.2f ns/stereo-frame\n",name,scalar,simd,scalar/simd,scalar*1e9/(2.0*n),simd*1e9/n);
}
int main(){
    constexpr std::size_t n=250000;std::vector<double> l(n),r(n);
    for(std::size_t i=0;i<n;++i){double t=static_cast<double>(i)/11289600.0;l[i]=0.31*std::sin(2*PI*997*t)+0.07*std::sin(2*PI*17311*t+0.21);r[i]=0.27*std::sin(2*PI*1301*t+0.17)-0.05*std::sin(2*PI*11003*t);}
    for(int k=0;k<2;++k){(void)measure_feedback(l,r,false);(void)measure_feedback(l,r,true);(void)measure_mash(l,r,false);(void)measure_mash(l,r,true);}
    std::vector<double> sf, vf, sm, vm;for(int k=0;k<5;++k){sf.push_back(measure_feedback(l,r,false));vf.push_back(measure_feedback(l,r,true));sm.push_back(measure_mash(l,r,false));vm.push_back(measure_mash(l,r,true));}
    auto med=[](std::vector<double> v){std::sort(v.begin(),v.end());return v[v.size()/2];};
    report("ca.feedback.05",med(sf),med(vf),n);report("ca.multistage.32",med(sm),med(vm),n);std::printf("sink=%llu\n",(unsigned long long)sink);return 0;
}
