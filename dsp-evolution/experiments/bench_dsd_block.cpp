#include "../src/dsd_stream.hpp"

#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <string>
#include <vector>
#include <pthread.h>
#include <sched.h>
#include <time.h>

constexpr double kPi=3.141592653589793238462643383279502884;
constexpr unsigned kTrials=5;
struct Measure { double wall_ns=0.0,cpu_ns=0.0; std::uint64_t digest=0; };
static double sec(const timespec& t){return static_cast<double>(t.tv_sec)+static_cast<double>(t.tv_nsec)*1.0e-9;}
static double median(std::array<double,kTrials> x){std::sort(x.begin(),x.end());return x[kTrials/2];}

static void pin_caller_to_one_allowed_cpu(){
    cpu_set_t allowed; CPU_ZERO(&allowed);
    if(pthread_getaffinity_np(pthread_self(),sizeof(allowed),&allowed)!=0)return;
    int cpu=-1; for(int i=0;i<CPU_SETSIZE;++i)if(CPU_ISSET(i,&allowed))cpu=i;
    if(cpu>=0){cpu_set_t one;CPU_ZERO(&one);CPU_SET(cpu,&one);(void)pthread_setaffinity_np(pthread_self(),sizeof(one),&one);}
}

static bool process(ca::DsdModulatorSelector& mod,const std::vector<double>& l,
                    const std::vector<double>& r,std::vector<std::uint8_t>& bl,
                    std::vector<std::uint8_t>& br,unsigned blocks,Measure& out){
    std::string err;mod.reset();std::uint64_t digest=1469598103934665603ULL;
    timespec c0{},c1{};clock_gettime(CLOCK_PROCESS_CPUTIME_ID,&c0);
    const auto w0=std::chrono::steady_clock::now();
    for(unsigned b=0;b<blocks;++b){
        bool ok=true;
        if(mod.uses_reference()){
            for(std::size_t i=0;i<l.size();++i) if(!mod.process(l[i],r[i],bl[i],br[i],err)){ok=false;break;}
        } else ok=mod.process_block_sequential(l.data(),r.data(),l.size(),bl.data(),br.data(),err);
        if(!ok){std::fprintf(stderr,"process error: %s\n",err.c_str());return false;}
        for(std::size_t i=0;i<l.size();++i){digest^=static_cast<std::uint64_t>(bl[i])|(static_cast<std::uint64_t>(br[i])<<8U);digest*=1099511628211ULL;}
    }
    const auto w1=std::chrono::steady_clock::now();clock_gettime(CLOCK_PROCESS_CPUTIME_ID,&c1);
    const double samples=static_cast<double>(l.size())*blocks;
    out.wall_ns=std::chrono::duration<double>(w1-w0).count()*1.0e9/samples;
    out.cpu_ns=(sec(c1)-sec(c0))*1.0e9/samples;out.digest=digest;return true;
}

int main(int argc,char** argv){
    const std::size_t clocks=argc>1?static_cast<std::size_t>(std::strtoull(argv[1],nullptr,10)):4096U;
    const unsigned blocks=argc>2?static_cast<unsigned>(std::strtoul(argv[2],nullptr,10)):8U;
    if(clocks==0||clocks>65536U||blocks<2U){std::fprintf(stderr,"usage: %s [clocks/block] [blocks]\n",argv[0]);return 2;}
    const char* profiles[]={"ca.ref.05","ca.temporal.07","ca.dynamic.05","ca.multistage.32","ca.feedback.05"};
    const char* mode="single-thread sequential block (host-local timing)";
    std::printf("ChronAura DSD path benchmark | mode=%s block=%zu blocks=%u trials=%u\n",mode,clocks,blocks,kTrials);
    pin_caller_to_one_allowed_cpu();
    for(const char* name:profiles){
        ca::DsdModulatorSelector mod(name);if(!mod.valid())return 1;
        std::vector<double> l(clocks),r(clocks);std::vector<std::uint8_t> bl(clocks),br(clocks);
        for(std::size_t i=0;i<clocks;++i){double t=static_cast<double>(i)/11289600.0;l[i]=0.18*std::sin(2*kPi*997*t)+0.02*std::sin(2*kPi*7311*t);r[i]=0.16*std::sin(2*kPi*1301*t+0.2)-0.015*std::sin(2*kPi*9137*t);}
        std::array<double,kTrials> wall{},cpu{};std::uint64_t expected=0;
        for(unsigned trial=0;trial<kTrials;++trial){Measure m;if(!process(mod,l,r,bl,br,blocks,m))return 1;if(trial&&m.digest!=expected){std::fprintf(stderr,"FAIL digest %s\n",name);return 1;}expected=m.digest;wall[trial]=m.wall_ns;cpu[trial]=m.cpu_ns;}
        const double med_cpu=median(cpu);
        const double one_core_pct=med_cpu*11289600.0/1.0e7;
        std::printf("%-22s wall=%8.2f ns/clock process_cpu=%8.2f ns/clock DSD256-one-core=%6.2f%% digest=%s\n",name,median(wall),med_cpu,one_core_pct,"stable");
    }
    return 0;
}
