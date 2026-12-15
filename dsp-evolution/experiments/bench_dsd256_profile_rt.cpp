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
static double med(std::array<double,5> a){std::sort(a.begin(),a.end());return a[2];}
int main(){
 const char* names[]={"ca.ref.05","ca.temporal.07","ca.dynamic.05","ca.multistage.32","ca.feedback.05"};
 constexpr unsigned rate=705600; constexpr size_t block=128, blocks=1024, n=block*blocks;
 std::vector<double> input(n*2);
 for(size_t i=0;i<n;i++){double t=double(i)/rate;input[2*i]=.21*std::sin(2*PI*997*t)+.04*std::sin(2*PI*19001*t+.3);input[2*i+1]=.19*std::sin(2*PI*1301*t+.71)+.03*std::sin(2*PI*22003*t);}
 for(const char* name:names){std::array<double,5> rt{};uint64_t digest=0;
  for(unsigned trial=0;trial<5;trial++){ca::Dsd256DoPStreamEncoder enc(rate,name);std::vector<uint8_t> packed;packed.reserve(ca::Dsd256DoPStreamEncoder::MAX_CANDIDATE_CLOCKS/16U*8U+16U);std::string err;uint64_t h=1469598103934665603ULL;auto t0=std::chrono::steady_clock::now();
   for(size_t b=0;b<blocks;b++){if(!enc.process_block(input.data()+2*b*block,block,packed,err)){std::fprintf(stderr,"FAIL %s %s\n",name,err.c_str());return 2;}for(uint8_t x:packed){h^=x;h*=1099511628211ULL;}}
   auto t1=std::chrono::steady_clock::now();rt[trial]=std::chrono::duration<double>(t1-t0).count()/(double(n)/rate);digest=h;
  }
  std::printf("%-18s %.5fx %.2f%% %016llx\n",name,med(rt),med(rt)*100.0,(unsigned long long)digest);
 }
}
