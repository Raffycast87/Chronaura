#include "../src/dsp.hpp"
#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <string>
#include <vector>
using Clock=std::chrono::steady_clock;
static double pct(std::vector<double>v,double p){if(v.empty())return 0;std::sort(v.begin(),v.end());double x=p*(v.size()-1);auto i=size_t(x);double f=x-i;return v[i]*(1-f)+v[std::min(i+1,v.size()-1)]*f;}
static bool run(ca::Dsp&d,const std::vector<int16_t>&in,std::vector<double>&out){std::array<double,2*(ca::Dsp::B_MAX*16+64)>b{};size_t frames=in.size()/2,at=0;out.clear();out.reserve(frames*16*2);while(at<frames){int n=int(std::min<size_t>(ca::Dsp::B_MAX,frames-at));int m=d.process_double(in.data()+2*at,n,b.data());if(m<=0)return false;out.insert(out.end(),b.begin(),b.begin()+size_t(m)*2);at+=size_t(n);}return true;}
int main(int argc,char**argv){if(argc!=3){std::cerr<<"usage: bench_playback_eq_bypass filter.caf output.json\n";return 2;}ca::Filter f;std::string err;if(!f.load(argv[1],err)){std::cerr<<err<<"\n";return 1;}constexpr int RATE=44100,REPEATS=16,WARM=3;std::vector<int16_t>in(size_t(RATE)*2);uint64_t r=0x9e3779b97f4a7c15ULL;for(int i=0;i<RATE;++i){r^=r>>12;r^=r<<25;r^=r>>27;double a=0.35*std::sin(2*3.141592653589793*997*i/RATE)+0.05*(double(int32_t(r>>32))/2147483648.0);int16_t q=int16_t(std::lrint(std::max(-0.95,std::min(0.95,a))*32767));in[2*i]=q;in[2*i+1]=int16_t(q*0.91);}
 ca::DspParams p;p.bits=24;p.drift=false;p.eq="off";p.gain_db=-6;p.fade_ms=0.1;p.seed=7;p.dither=false;p.eq_warm_when_bypassed=true;ca::Dsp warm;if(!warm.init(f,p,err)){std::cerr<<err<<"\n";return 1;}warm.force_gain(1);std::vector<double>ref;if(!run(warm,in,ref))return 1;
 p.eq_warm_when_bypassed=false;ca::Dsp fast;if(!fast.init(f,p,err)){std::cerr<<err<<"\n";return 1;}fast.force_gain(1);std::vector<double>opt;if(!run(fast,in,opt)||ref!=opt){std::cerr<<"EQ bypass fast path is not bit-identical\n";return 3;}
 std::vector<double>tw,tf;for(int i=0;i<WARM;++i){if(!run(warm,in,opt)||!run(fast,in,opt))return 1;}for(int i=0;i<REPEATS;++i){auto a=Clock::now();if(!run(warm,in,opt))return 1;auto b=Clock::now();tw.push_back(std::chrono::duration<double,std::milli>(b-a).count());a=Clock::now();if(!run(fast,in,opt))return 1;b=Clock::now();tf.push_back(std::chrono::duration<double,std::milli>(b-a).count());}
 const double w50=pct(tw,.50),f50=pct(tf,.50),audio_ms=1000.0;std::ofstream o(argv[2]);if(!o)return 1;o<<std::setprecision(12)<<"{\"schema\":\"chronaura-playback-eq-bypass-benchmark/1\",\"sample_rate\":"<<RATE<<",\"audio_seconds_per_trial\":1,\"repeats\":"<<REPEATS<<",\"warmups\":"<<WARM<<",\"caf\":\""<<f.name<<"\",\"output_bit_identical\":true,\"legacy_warm_eq\":{\"p50_ms\":"<<w50<<",\"p95_ms\":"<<pct(tw,.95)<<",\"p99_ms\":"<<pct(tw,.99)<<",\"max_ms\":"<<*std::max_element(tw.begin(),tw.end())<<",\"throughput_x\":"<<audio_ms/w50<<"},\"static_eq_off_fastpath\":{\"p50_ms\":"<<f50<<",\"p95_ms\":"<<pct(tf,.95)<<",\"p99_ms\":"<<pct(tf,.99)<<",\"max_ms\":"<<*std::max_element(tf.begin(),tf.end())<<",\"throughput_x\":"<<audio_ms/f50<<"},\"p50_speedup_percent\":"<<((w50/f50)-1.0)*100.0<<",\"scope\":\"host-specific one-second C++ DSP playback render, EQ OFF; no device I/O; not VM42 qualification\"}\n";std::cout<<"PASS eq-off bit-exact; p50 speedup="<<((w50/f50)-1.0)*100.0<<"% report="<<argv[2]<<"\n";return 0;}
