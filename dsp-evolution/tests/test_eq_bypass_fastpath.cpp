#include "../src/dsp.hpp"
#include <array>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <string>
int main(int argc,char**argv){if(argc!=2)return 2;ca::Filter f;std::string e;if(!f.load(argv[1],e)){std::fprintf(stderr,"%s\n",e.c_str());return 3;}
 ca::DspParams a;a.bits=24;a.drift=false;a.eq="off";a.gain_db=-6;a.fade_ms=0.1;a.seed=1234;a.dither=false;a.eq_warm_when_bypassed=true;
 ca::DspParams b=a;b.eq_warm_when_bypassed=false;ca::Dsp ref,opt;if(!ref.init(f,a,e)||!opt.init(f,b,e)){std::fprintf(stderr,"%s\n",e.c_str());return 4;}if(!ref.eq_history_enabled()||opt.eq_history_enabled()){std::puts("FAIL EQ history policy");return 5;}ref.force_gain(1);opt.force_gain(1);
 std::array<int16_t,ca::Dsp::B_MAX*2> in{};std::array<double,ca::Dsp::B_MAX*16*2+64>x{},y{};uint64_t seed=0x123456789abcdefULL;
 for(int block=0;block<32;++block){for(auto&v:in){seed^=seed>>12;seed^=seed<<25;seed^=seed>>27;v=static_cast<int16_t>((seed*2685821657736338717ULL)>>48);}int n=ca::Dsp::B_MAX;int nx=ref.process_double(in.data(),n,x.data()),ny=opt.process_double(in.data(),n,y.data());if(nx!=ny||nx<=0)return 6;for(int i=0;i<nx*2;++i)if(x[size_t(i)]!=y[size_t(i)]){std::puts("FAIL bypass fast path changed output");return 7;}}
 ca::Pending q;q.has_eq=true;q.eq_on=true;if(opt.request(q)!=0){std::puts("FAIL static bypass accepted hot EQ enable without history");return 8;}std::puts("PASS EQ bypass fast path bit-identical; redundant biquad/history work omitted; unsafe hot-enable rejected");return 0;}
