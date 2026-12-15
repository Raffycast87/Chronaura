#include "../src/dsp.hpp"
#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <pthread.h>
#include <sched.h>
#include <time.h>
#include <vector>

using namespace ca;
static constexpr double kFs=44100.0, kPi=3.14159265358979323846;
static constexpr std::size_t kFrames=44100U*30U;
static constexpr unsigned kTrials=3;
struct Result { double wall_ns=0,cpu_ns=0; std::uint64_t digest=0; };
static double secs(const timespec& t){return (double)t.tv_sec+(double)t.tv_nsec*1e-9;}
static double median(std::array<double,kTrials> x){std::sort(x.begin(),x.end());return x[kTrials/2];}
static void pin_one_cpu(){
    cpu_set_t allowed;CPU_ZERO(&allowed);if(pthread_getaffinity_np(pthread_self(),sizeof(allowed),&allowed)!=0)return;
    for(int i=0;i<CPU_SETSIZE;++i)if(CPU_ISSET(i,&allowed)){cpu_set_t one;CPU_ZERO(&one);CPU_SET(i,&one);(void)pthread_setaffinity_np(pthread_self(),sizeof(one),&one);return;}
}
static bool run_case(const char* name,bool eq,bool asrc,Result& out){
    Filter f;f.L=1;f.T=1;f.fs_in=44100;f.phase=1;f.c={1.0};f.name="Direct Path";
    DspParams p;p.direct=true;p.gain_db=0;p.bits=32;p.drift=asrc;p.eq=eq?"amir":"off";
    constexpr int B=Dsp::B_MAX;
    std::array<int16_t,2*B> in{};std::array<int16_t,2*(B+64)> output{};
    for(int i=0;i<B;++i){const double t=(double)i/kFs;const double v=.42*std::sin(2*kPi*997*t)+.08*std::sin(2*kPi*19001*t);in[2*i]=in[2*i+1]=(int16_t)std::lrint(v*32768.0);}
    std::array<double,kTrials> wall{},cpu{};std::uint64_t expected=0;
    const std::size_t blocks=kFrames/B;
    for(unsigned trial=0;trial<kTrials;++trial){
        Dsp dsp;std::string err;if(!dsp.init(f,p,err)){std::fprintf(stderr,"%s init: %s\n",name,err.c_str());return false;}
        if(asrc)dsp.set_ratio(1.0005);
        std::uint64_t digest=1469598103934665603ULL;
        timespec c0{},c1{};clock_gettime(CLOCK_PROCESS_CPUTIME_ID,&c0);auto w0=std::chrono::steady_clock::now();
        for(std::size_t b=0;b<blocks;++b){
            // Offset phase between blocks to avoid a single static buffer pattern.
            const int offset=(int)((b*B)%44100U);
            for(int i=0;i<B;++i){const double t=(double)(offset+i)/kFs;const double v=.42*std::sin(2*kPi*997*t)+.08*std::sin(2*kPi*19001*t);in[2*i]=in[2*i+1]=(int16_t)std::lrint(v*32768.0);}
            const int m=dsp.process_s16(in.data(),B,output.data());if(m<=0||m>B+64){std::fprintf(stderr,"%s invalid output block %d\n",name,m);return false;}
            for(int i=0;i<2*m;++i){digest^=(std::uint16_t)output[i];digest*=1099511628211ULL;}
        }
        auto w1=std::chrono::steady_clock::now();clock_gettime(CLOCK_PROCESS_CPUTIME_ID,&c1);
        wall[trial]=std::chrono::duration<double>(w1-w0).count()*1e9/(double)kFrames;
        cpu[trial]=(secs(c1)-secs(c0))*1e9/(double)kFrames;
        if(trial&&digest!=expected){std::fprintf(stderr,"%s non-deterministic output digest\n",name);return false;}expected=digest;
    }
    out.wall_ns=median(wall);out.cpu_ns=median(cpu);out.digest=expected;return true;
}
int main(){
    pin_one_cpu();std::printf("ChronAura Direct Path benchmark | %zu input frames/trial | trials=%u | target ISA policy SSE2/SSE4.2, AVX/FMA off\n",kFrames,kTrials);
    struct C{const char*name;bool eq,asrc;};const C cases[]={{"direct-copy",false,false},{"direct-eq",true,false},{"direct-asrc",false,true},{"direct-eq+asrc",true,true}};
    for(const auto& c:cases){Result r;if(!run_case(c.name,c.eq,c.asrc,r))return 1;const double pct=r.cpu_ns*kFs/1e7;
        std::printf("%-18s wall=%8.2f ns/frame cpu=%8.2f ns/frame one-core@44.1k=%6.3f%% digest=%016llx\n",c.name,r.wall_ns,r.cpu_ns,pct,(unsigned long long)r.digest);}
    return 0;
}
