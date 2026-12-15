#include "../src/dsp.hpp"
#include "../src/dsd_stream.hpp"
#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <ctime>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <numeric>
#include <sstream>
#include <string>
#include <vector>

using Clock = std::chrono::steady_clock;
static double percentile(std::vector<double> v, double p) {
    if (v.empty()) return 0.0;
    std::sort(v.begin(), v.end());
    const double idx = p * double(v.size() - 1);
    const auto lo = static_cast<std::size_t>(std::floor(idx));
    const auto hi = static_cast<std::size_t>(std::ceil(idx));
    const double f = idx - double(lo);
    return v[lo] * (1.0 - f) + v[hi] * f;
}
static std::string json_escape(const std::string& s) {
    std::string out; out.reserve(s.size()+8);
    for (unsigned char c : s) {
        if (c=='"' || c=='\\') { out.push_back('\\'); out.push_back(char(c)); }
        else if (c=='\n') out += "\\n";
        else if (c<0x20) out.push_back(' ');
        else out.push_back(char(c));
    }
    return out;
}
int main(int argc, char** argv) {
    int iterations=24, warmup=4;
    std::string output="phase5_resource_benchmark.json";
    for (int i=1;i<argc;++i) {
        const std::string a=argv[i];
        if (a=="--iterations" && i+1<argc) iterations=std::max(8,std::atoi(argv[++i]));
        else if (a=="--warmup" && i+1<argc) warmup=std::max(1,std::atoi(argv[++i]));
        else if (a=="--output" && i+1<argc) output=argv[++i];
        else { std::fprintf(stderr,"usage: %s [--iterations N] [--warmup N] [--output file]\n",argv[0]); return 2; }
    }
    const std::array<const char*,5> cafs{{"x8_lin_1024.caf","x8_min_1024.caf","x8_lin_4096.caf","x16_lin_2048.caf","x16_min_2048.caf"}};
    const std::array<const char*,5> profiles{{"ca.ref.05","ca.temporal.07","ca.dynamic.05","ca.multistage.32","ca.feedback.05"}};
    constexpr int frames=256;
    constexpr double pi=3.141592653589793238462643383279502884;
    std::array<int16_t,frames*2> in{};
    std::array<int32_t,frames*16*2+256> pcm_out{};
    std::array<double,frames*16*2+256> double_out{};
    std::vector<std::uint8_t> dop_out; dop_out.reserve(70000);
    std::vector<std::string> rows;
    auto make_input=[&](int block) {
        for(int i=0;i<frames;++i){const double t=double(block*frames+i)/44100.0;
            in[2*i]=static_cast<int16_t>(std::lrint(0.18*32767.0*std::sin(2*pi*997.0*t)));
            in[2*i+1]=static_cast<int16_t>(std::lrint(0.13*32767.0*std::sin(2*pi*431.0*t+0.27)));}
    };
    auto add_row=[&](const std::string& kind,const std::string& caf,const std::string& profile,const std::string& eq,
                     const std::vector<double>& dsp_ms,const std::vector<double>& dsd_ms,const std::vector<double>& total_ms,
                     const std::vector<double>& cpu_dsp_ms,const std::vector<double>& cpu_dsd_ms,const std::vector<double>& cpu_total_ms,double budget) {
        std::ostringstream o; o<<std::setprecision(10);
        o<<"{\"kind\":\""<<json_escape(kind)<<"\",\"caf\":\""<<json_escape(caf)<<"\",\"profile\":\""<<json_escape(profile)<<"\",\"eq\":\""<<json_escape(eq)<<"\"";
        o<<",\"iterations\":"<<total_ms.size()<<",\"block_budget_ms\":"<<budget<<",\"single_core_load_p99_pct\":"<<(percentile(total_ms,0.99)/budget*100.0)<<",\"single_core_load_max_pct\":"<<(*std::max_element(total_ms.begin(),total_ms.end())/budget*100.0)<<",\"single_core_cpu_p99_pct\":"<<(percentile(cpu_total_ms,0.99)/budget*100.0)<<',';
        o<<"\"dsp\":{"; o<<"\"p50_ms\":"<<percentile(dsp_ms,.50)<<",\"p95_ms\":"<<percentile(dsp_ms,.95)<<",\"p99_ms\":"<<percentile(dsp_ms,.99)<<",\"max_ms\":"<<(dsp_ms.empty()?0.0:*std::max_element(dsp_ms.begin(),dsp_ms.end()))<<"},";
        o<<"\"dsd\":{"; o<<"\"p50_ms\":"<<percentile(dsd_ms,.50)<<",\"p95_ms\":"<<percentile(dsd_ms,.95)<<",\"p99_ms\":"<<percentile(dsd_ms,.99)<<",\"max_ms\":"<<(dsd_ms.empty()?0.0:*std::max_element(dsd_ms.begin(),dsd_ms.end()))<<"},";
        o<<"\"total\":{"; o<<"\"p50_ms\":"<<percentile(total_ms,.50)<<",\"p95_ms\":"<<percentile(total_ms,.95)<<",\"p99_ms\":"<<percentile(total_ms,.99)<<",\"max_ms\":"<<*std::max_element(total_ms.begin(),total_ms.end())<<"},";
        o<<"\"cpu_dsp\":{";o<<"\"p50_ms\":"<<percentile(cpu_dsp_ms,.50)<<",\"p95_ms\":"<<percentile(cpu_dsp_ms,.95)<<",\"p99_ms\":"<<percentile(cpu_dsp_ms,.99)<<",\"max_ms\":"<<(cpu_dsp_ms.empty()?0.0:*std::max_element(cpu_dsp_ms.begin(),cpu_dsp_ms.end()))<<"},";
        o<<"\"cpu_dsd\":{";o<<"\"p50_ms\":"<<percentile(cpu_dsd_ms,.50)<<",\"p95_ms\":"<<percentile(cpu_dsd_ms,.95)<<",\"p99_ms\":"<<percentile(cpu_dsd_ms,.99)<<",\"max_ms\":"<<(cpu_dsd_ms.empty()?0.0:*std::max_element(cpu_dsd_ms.begin(),cpu_dsd_ms.end()))<<"},";
        o<<"\"cpu_total\":{";o<<"\"p50_ms\":"<<percentile(cpu_total_ms,.50)<<",\"p95_ms\":"<<percentile(cpu_total_ms,.95)<<",\"p99_ms\":"<<percentile(cpu_total_ms,.99)<<",\"max_ms\":"<<*std::max_element(cpu_total_ms.begin(),cpu_total_ms.end())<<"}}";
        rows.push_back(o.str());
    };
    for (const char* caf_name:cafs) {
        ca::Filter filter; std::string error;
        const std::string caf_path=std::string("dsp-evolution/filters/")+caf_name;
        if(!filter.load(caf_path,error)){std::cerr<<"CAF load failed "<<caf_path<<": "<<error<<"\n";return 1;}
        const double budget=1000.0*frames/44100.0;
        for (const char* eq_name:{"off","amir"}) {
            ca::DspParams params; params.bits=24;params.drift=false;params.eq=eq_name;params.gain_db=-6.0;params.fade_ms=1.0;params.seed=0xC0FFEE;
            params.dither_mode=ca::PcmDitherMode::Tpdf;
            ca::Dsp dsp; if(!dsp.init(filter,params,error)){std::cerr<<"DSP init: "<<error<<"\n";return 1;}
            dsp.set_target_gain(1.0);
            std::vector<double> d{},zero{}; std::vector<double> times,cpu_times;
            for(int b=0;b<warmup+iterations;++b){make_input(b);const auto c0=std::clock();auto t0=Clock::now();const int m=dsp.process(in.data(),frames,pcm_out.data());auto t1=Clock::now();const auto c1=std::clock();if(m<=0){std::cerr<<"PCM DSP returned empty block\n";return 1;}if(b>=warmup){times.push_back(std::chrono::duration<double,std::milli>(t1-t0).count());cpu_times.push_back(1000.0*double(c1-c0)/double(CLOCKS_PER_SEC));}}
            add_row("pcm_24_tpdf",caf_name,"none",eq_name,times,zero,times,cpu_times,zero,cpu_times,budget);
        }
        if (filter.L==8 || filter.L==16) {
            for (const char* profile:profiles) {
                ca::DspParams params;params.bits=24;params.drift=false;params.eq="off";params.gain_db=-6.0;params.fade_ms=1.0;params.seed=0xC0FFEE;
                ca::Dsp dsp;if(!dsp.init(filter,params,error)){std::cerr<<"DSP init: "<<error<<"\n";return 1;}dsp.set_target_gain(1.0);
                ca::Dsd256DoPStreamEncoder encoder(static_cast<unsigned>(filter.fs_in*filter.L),profile);
                if(!encoder.valid()){std::cerr<<"DSD encoder invalid "<<profile<<"\n";return 1;}
                std::vector<double> dsp_times,dsd_times,total_times,cpu_dsp_times,cpu_dsd_times,cpu_total_times;
                for(int b=0;b<warmup+iterations;++b){make_input(b);const auto c0=std::clock();auto t0=Clock::now();const int m=dsp.process_double(in.data(),frames,double_out.data());auto t1=Clock::now();const auto c1=std::clock();if(m<=0){std::cerr<<"DSP double returned empty block\n";return 1;}
                    if(!encoder.process_block(double_out.data(),static_cast<std::size_t>(m),dop_out,error)){std::cerr<<"DSD encoder "<<profile<<": "<<error<<"\n";return 1;}auto t2=Clock::now();const auto c2=std::clock();
                    if(dop_out.size()%8U){std::cerr<<"DoP frame alignment failure\n";return 1;}
                    if(b>=warmup){dsp_times.push_back(std::chrono::duration<double,std::milli>(t1-t0).count());dsd_times.push_back(std::chrono::duration<double,std::milli>(t2-t1).count());total_times.push_back(std::chrono::duration<double,std::milli>(t2-t0).count());cpu_dsp_times.push_back(1000.0*double(c1-c0)/double(CLOCKS_PER_SEC));cpu_dsd_times.push_back(1000.0*double(c2-c1)/double(CLOCKS_PER_SEC));cpu_total_times.push_back(1000.0*double(c2-c0)/double(CLOCKS_PER_SEC));}}
                add_row("pcm_to_dsd256_dop",caf_name,profile,"off",dsp_times,dsd_times,total_times,cpu_dsp_times,cpu_dsd_times,cpu_total_times,budget);
            }
        }
    }
    std::ofstream f(output,std::ios::binary);if(!f){std::cerr<<"cannot write report "<<output<<"\n";return 1;}
    f<<"{\n\"schema\":\"chronaura-phase5-resource-benchmark/2\",\n\"host\":\""<<""<<"\",\n\"iterations\":"<<iterations<<",\n\"warmup\":"<<warmup<<",\n\"method\":\"steady_clock wall-time plus std::clock process CPU-time; single-thread C++ DSP and DSD256 DoP blocks; p50/p95/p99/max; no native audio device\",\n\"rows\":[";
    for(std::size_t i=0;i<rows.size();++i){if(i)f<<',';f<<rows[i];}
    f<<"],\n\"limitations\":[\"host-specific Sandbox timing, not VM42 timing unless run on VM42\",\"no ALSA/WASAPI driver or physical DAC in loop\",\"wall-time deadline occupancy includes scheduler preemption; std::clock CPU-time separates process CPU cost\",\"NR excluded: offline prototype\",\"48 kHz CAF standby\"]\n}\n";
    if(!f){std::cerr<<"report write failed\n";return 1;}
    std::cout<<"PASS resource benchmark rows="<<rows.size()<<" iterations="<<iterations<<" report="<<output<<"\n";
    return 0;
}
