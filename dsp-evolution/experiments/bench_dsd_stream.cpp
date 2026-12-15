#include "../src/dsd_stream.hpp"
#include <chrono>
#include <cmath>
#include <cstdio>
#include <vector>

int main(int argc,char**argv){
    const unsigned fs=352800U;
    const double seconds=argc>1?std::atof(argv[1]):0.05;
    const size_t n=static_cast<size_t>(seconds*fs);
    std::vector<double> in(2*n);
    constexpr double pi=3.1415926535897932384626433832795;
    for(size_t i=0;i<n;++i){double x=.12*std::sin(2*pi*997.0*i/fs);in[2*i]=x;in[2*i+1]=.9*x;}
    ca::Dsd256StreamEncoder e(fs,"ca.ref.05");
    if(!e.valid()){std::fprintf(stderr,"encoder invalid\n");return 1;}
    std::vector<uint8_t> packed;packed.reserve(256U*(fs==352800U?8U:4U)+16U);
    std::string err;
    auto t0=std::chrono::steady_clock::now();
    if(!e.process_block(in.data(),n,packed,err)||!e.finish(err)){std::fprintf(stderr,"%s\n",err.c_str());return 1;}
    auto t1=std::chrono::steady_clock::now();
    const double elapsed=std::chrono::duration<double>(t1-t0).count();
    std::printf("input=%.6fs output=%.6fs wall=%.6fs realtime_factor=%.3fx bytes=%zu max_state=%.6g max_v=%.6g\n",n/double(fs),n/double(fs),elapsed,(n/double(fs))/elapsed,packed.size(),e.max_state(),e.max_v());
}
