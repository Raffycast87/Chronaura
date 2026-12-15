#include "../src/dsd_stream.hpp"
#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <string>
#include <vector>
static constexpr double PI=3.141592653589793238462643383279502884;
static double median(std::array<double,5> a){std::sort(a.begin(),a.end());return a[2];}
int main(){const char* names[]={"ca.ref.05","ca.temporal.07","ca.dynamic.05","ca.multistage.32","ca.feedback.05"};constexpr size_t BLOCK=128, BLOCKS=1024, N=BLOCK*BLOCKS;for(unsigned rate:{352800U,705600U}){std::vector<double> in(N*2);for(size_t i=0;i<N;i++){double t=double(i)/rate;in[2*i]=.21*std::sin(2*PI*997*t)+.04*std::sin(2*PI*19001*t+.3);in[2*i+1]=.19*std::sin(2*PI*1301*t+.71)+.03*std::sin(2*PI*22003*t);}for(const char* name:names){std::array<double,5> rt{};uint64_t final_hash=0;for(unsigned trial=0;trial<5;trial++){ca::Dsd256DoPStreamEncoder enc(rate,name);std::vector<uint8_t> packed;packed.reserve(ca::Dsd256DoPStreamEncoder::MAX_CANDIDATE_CLOCKS/16U*8U+16U);std::string err;uint64_t h=1469598103934665603ULL;auto t0=std::chrono::steady_clock::now();for(size_t b=0;b<BLOCKS;b++){if(!enc.process_block(in.data()+2*b*BLOCK,BLOCK,packed,err)){std::printf("FAIL %s %u %s\n",name,rate,err.c_str());return 2;}for(uint8_t v:packed){h^=v;h*=1099511628211ULL;}}auto t1=std::chrono::steady_clock::now();double elapsed=std::chrono::duration<double>(t1-t0).count();double audio=double(N)/rate;rt[trial]=elapsed/audio;final_hash=h;}std::printf("rate=%u profile=%-20s RT=%.4fx one-core-RT-share=%6.2f%% digest=%016llx\n",rate,name,median(rt),median(rt)*100.0,(unsigned long long)final_hash);}}}
