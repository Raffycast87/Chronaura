#include "../src/advanced_candidates_v1.hpp"
#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstdint>
static constexpr size_t W=16934,N=10000000;static double run(bool bench,uint64_t& hash){chronaura::advanced::LookaheadPeakDelay<W> d;uint64_t x=0x9e3779b97f4a7c15ULL;double sink=0;auto t0=std::chrono::steady_clock::now();for(size_t i=0;i<N;i++){x^=x>>12;x^=x<<25;x^=x>>27;double v=(double(int64_t(x>>11)%1000000)/1000000.0)*0.49;double delayed=0,peak=0;bool produced=false;if(!d.push(v,delayed,peak,produced))return -1;if(produced){uint64_t a,b;__builtin_memcpy(&a,&delayed,8);__builtin_memcpy(&b,&peak,8);hash=(hash^a)*1099511628211ULL;hash=(hash^b)*1099511628211ULL;sink+=peak+delayed;}}auto t1=std::chrono::steady_clock::now();if(bench)std::printf("lookahead %.2f ns/push sink=%.9g hash=%016llx\n",std::chrono::duration<double,std::nano>(t1-t0).count()/N,sink,(unsigned long long)hash);return sink;}
int main(){uint64_t h=1469598103934665603ULL;run(true,h);}
