#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <map>
#include <numeric>
#include <string>
#include <vector>
#include <cstring>
#include <emmintrin.h>

static std::map<std::string,std::string> read_cfg(const char* path){
 std::ifstream f(path); std::map<std::string,std::string> m; std::string s;
 while(std::getline(f,s)){auto p=s.find('#'); if(p!=std::string::npos)s.resize(p); p=s.find('='); if(p==std::string::npos)continue;
 auto trim=[](std::string x){auto a=x.find_first_not_of(" \t\r"); auto b=x.find_last_not_of(" \t\r"); return a==std::string::npos?std::string{}:x.substr(a,b-a+1);};
 m[trim(s.substr(0,p))]=trim(s.substr(p+1)); } return m;
}
static uint32_t u32(const unsigned char*p){return uint32_t(p[0])|(uint32_t(p[1])<<8)|(uint32_t(p[2])<<16)|(uint32_t(p[3])<<24);}
int main(int argc,char**argv){
 if(argc!=4){std::cerr<<"usage: chronaura-cpu-bench CONFIG RATE RUNS\n";return 2;}
 auto cfg=read_cfg(argv[1]); unsigned rate=unsigned(std::stoul(argv[2])); unsigned runs=unsigned(std::stoul(argv[3]));
 unsigned block=1024, factor=8, taps=128;
 try{if(cfg.count("dsp_block_frames"))block=unsigned(std::stoul(cfg["dsp_block_frames"])); else if(cfg.count("capture_period"))block=unsigned(std::stoul(cfg["capture_period"]));}catch(...){}
 std::string filter=cfg.count("filter")?cfg["filter"]:"";
 if(!filter.empty()){std::ifstream f(filter,std::ios::binary); unsigned char h[28]{}; if(f.read((char*)h,28)&&std::memcmp(h,"CAF1",4)==0){auto L=u32(h+8),T=u32(h+12),fs=u32(h+16);if(L>=2&&L<=32&&T>=8&&T<=8192&&fs==rate){factor=L;taps=T/L;if(!taps)taps=1;}}}
 if(cfg.count("oversampling")){try{factor=unsigned(std::stoul(cfg["oversampling"]));}catch(...){}}
 if(cfg.count("path_mode")&&cfg["path_mode"]=="direct"){factor=1;taps=1;}
 const std::string mode=cfg.count("output_mode")?cfg["output_mode"]:"pcm";
 if(block<64||block>4096||runs<1||runs>10000||rate<8000||rate>192000||factor<1||factor>32||taps>8192)return 3;
 // Deterministic stereo FIR workload, SSE2 vectorized across tap pairs. This is
 // a CPU screening kernel, not the complete engine and not an ALSA/XRUN test.
 std::vector<float>x(block+taps+8), h(taps); for(size_t i=0;i<x.size();++i)x[i]=float(std::sin(double(i)*.017));
 for(size_t i=0;i<h.size();++i)h[i]=float(std::cos(double(i)*.031)/double(taps));
 volatile double sink=0.0; std::vector<double> ms; ms.reserve(runs);
 for(unsigned r=0;r<runs;++r){auto t0=std::chrono::steady_clock::now(); double acc=0;
  for(unsigned ch=0;ch<2;++ch)for(unsigned phase=0;phase<factor;++phase)for(unsigned n=0;n<block;++n){
   __m128 sum=_mm_setzero_ps(); unsigned k=0;
   for(;k+4<=taps;k+=4){__m128 xv=_mm_loadu_ps(x.data()+n+k+phase);__m128 hv=_mm_loadu_ps(h.data()+k);sum=_mm_add_ps(sum,_mm_mul_ps(xv,hv));}
   alignas(16) float lane[4];_mm_store_ps(lane,sum);float v=lane[0]+lane[1]+lane[2]+lane[3];
   for(;k<taps;++k) v+=x[n+k+phase]*h[k];
   acc+=v;
  }
  sink+=acc; auto t1=std::chrono::steady_clock::now(); ms.push_back(std::chrono::duration<double,std::milli>(t1-t0).count());
 }
 std::sort(ms.begin(),ms.end()); const double p99=ms[std::min(ms.size()-1,(ms.size()*99)/100)];
 const double total=std::accumulate(ms.begin(),ms.end(),0.0);
 std::cout<<std::fixed<<std::setprecision(6)
 <<"{\"state\":\"complete\",\"benchmark_kind\":\"dsp_microbench\",\"sample_rate\":"<<rate
 <<",\"block_frames\":"<<block<<",\"oversampling\":"<<factor<<",\"output_mode\":\""<<mode
 <<"\",\"runs\":"<<runs<<",\"p99_block_ms\":"<<p99<<",\"median_block_ms\":"<<ms[ms.size()/2]
 <<",\"duration_s\":"<<total/1000.0<<",\"simd_path\":\"SSE2 FIR screening kernel\",\"cycle_counter\":\"steady_clock\",\"sink\":"<<sink<<"}\n";
 return 0;
}
