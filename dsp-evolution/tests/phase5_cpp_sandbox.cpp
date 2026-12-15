#include "../src/dsp.hpp"
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <sstream>
#include <utility>
#include <string>
#include <vector>

namespace {
constexpr double PI=3.141592653589793238462643383279502884;
struct Stimulus { std::string name; std::vector<int16_t> samples; };
static std::uint64_t fnv_byte(std::uint64_t h,std::uint8_t b){return (h^b)*1099511628211ULL;}
static std::uint64_t fnv_i16(std::uint64_t h,std::int16_t v){const auto u=static_cast<std::uint16_t>(v);h=fnv_byte(h,std::uint8_t(u));return fnv_byte(h,std::uint8_t(u>>8));}
static std::uint64_t fnv_double(std::uint64_t h,double v){std::uint64_t u=0;std::memcpy(&u,&v,sizeof(u));for(unsigned i=0;i<8;++i)h=fnv_byte(h,std::uint8_t(u>>(8U*i)));return h;}
static std::vector<Stimulus> make_stimuli(std::size_t n) {
    std::vector<Stimulus> out;
    auto add=[&](const char* name,auto generator){Stimulus s;s.name=name;s.samples.resize(n*2);for(std::size_t i=0;i<n;++i){auto lr=generator(i);s.samples[2*i]=static_cast<int16_t>(std::lrint(std::max(-0.999,std::min(0.999,lr.first))*32767.0));s.samples[2*i+1]=static_cast<int16_t>(std::lrint(std::max(-0.999,std::min(0.999,lr.second))*32767.0));}out.push_back(std::move(s));};
    add("silence",[](std::size_t){return std::pair<double,double>{0,0};});
    add("impulse",[&](std::size_t i){return std::pair<double,double>{i==n/8?0.8:0.0,i==n/8?0.6:0.0};});
    add("sine_997",[](std::size_t i){double t=double(i)/44100.0;return std::pair<double,double>{0.2*std::sin(2*PI*997*t),0.15*std::sin(2*PI*431*t+0.2)};});
    add("triangle_440",[](std::size_t i){double x=std::sin(2*PI*440.0*double(i)/44100.0);return std::pair<double,double>{0.18*(2.0/PI)*std::asin(x),0.14*(2.0/PI)*std::asin(x)};});
    add("square_440",[](std::size_t i){double x=std::sin(2*PI*440.0*double(i)/44100.0)>=0?1.0:-1.0;return std::pair<double,double>{0.15*x,0.12*x};});
    std::uint64_t rng=0xC0FFEE123456789ULL;
    auto next=[&](){rng^=rng>>12;rng^=rng<<25;rng^=rng>>27;return (rng*2685821657736338717ULL>>11)*(1.0/9007199254740992.0)*2.0-1.0;};
    add("white_noise",[&](std::size_t){return std::pair<double,double>{0.08*next(),0.08*next()};});
    double pl=0,pr=0;
    add("pink_noise",[&](std::size_t){pl=0.94*pl+0.06*next();pr=0.94*pr+0.06*next();return std::pair<double,double>{0.12*pl,0.12*pr};});
    pl=pr=0;
    add("brown_noise",[&](std::size_t){pl=std::max(-1.0,std::min(1.0,pl+0.025*next()));pr=std::max(-1.0,std::min(1.0,pr+0.025*next()));return std::pair<double,double>{0.18*pl,0.18*pr};});
    return out;
}
}
int main(int argc,char**argv){
    if(argc<2){std::cerr<<"usage: phase5_cpp_sandbox output.json [filter.caf ...]\n";return 2;}
    const std::string output_path=argv[1];
    const std::size_t frames=1024;
    const auto stimuli=make_stimuli(frames);
    std::vector<std::string> rows;
    for(int f=2;f<argc;++f){
        ca::Filter filter;std::string error;
        if(!filter.load(argv[f],error)){std::cerr<<"CAF load failed: "<<argv[f]<<": "<<error<<"\n";return 1;}
        for(const auto& stimulus:stimuli) for(const char* eq:{"off","amir"}){
            ca::DspParams params;params.bits=24;params.drift=false;params.eq=eq;params.eq_auto_headroom=true;params.gain_db=-6.0;params.fade_ms=0.1;params.seed=0x123456789ABCDEF0ULL;
            ca::Dsp dsp;if(!dsp.init(filter,params,error)){std::cerr<<"DSP init failed: "<<error<<"\n";return 1;}dsp.set_target_gain(1.0);
            std::array<double,2*(ca::Dsp::B_MAX*16+64)> buffer{};
            std::uint64_t ih=1469598103934665603ULL,oh=1469598103934665603ULL;
            for(auto v:stimulus.samples)ih=fnv_i16(ih,v);
            double sum=0,sumsq=0,peak=0;std::size_t count=0,nonfinite=0,over_one=0;
            for(std::size_t off=0;off<frames;off+=ca::Dsp::B_MAX){
                const int n=static_cast<int>(std::min<std::size_t>(ca::Dsp::B_MAX,frames-off));
                const int m=dsp.process_double(stimulus.samples.data()+2*off,n,buffer.data());
                if(m<=0){std::cerr<<"C++ DSP returned empty output for "<<stimulus.name<<"\n";return 1;}
                for(int i=0;i<m*2;++i){const double v=buffer[static_cast<std::size_t>(i)];if(!std::isfinite(v)){++nonfinite;continue;}sum+=v;sumsq+=v*v;peak=std::max(peak,std::abs(v));if(std::abs(v)>1.0)++over_one;oh=fnv_double(oh,v);++count;}
            }
            const double rms=count?std::sqrt(sumsq/double(count)):0.0,mean=count?sum/double(count):0.0;
            const bool pass=nonfinite==0 && count==frames*static_cast<std::size_t>(filter.L)*2U && peak<8.0;
            std::ostringstream row;row<<std::setprecision(12)<<"{\"caf\":\""<<filter.name<<"\",\"stimulus\":\""<<stimulus.name<<"\",\"eq\":\""<<eq<<"\",\"frames_in\":"<<frames<<",\"frames_out\":"<<(count/2)<<",\"input_fnv1a64\":\""<<std::hex<<ih<<"\",\"output_fnv1a64\":\""<<oh<<std::dec<<"\",\"rms\":"<<rms<<",\"mean\":"<<mean<<",\"peak\":"<<peak<<",\"nonfinite\":"<<nonfinite<<",\"samples_over_1fs\":"<<over_one<<",\"pass\":"<<(pass?"true":"false")<<"}";
            rows.push_back(row.str());
            if(!pass){std::cerr<<"qualification failure: "<<stimulus.name<<" / "<<filter.name<<" / EQ "<<eq<<"\n";return 1;}
        }
    }
    // Quantizer + dither/noise-shaper qualification through the actual integer-output C++ path.
    const std::array<const char*,2> quant_cafs{{argc>2?argv[2]:"",argc>5?argv[5]:""}};
    const std::array<const char*,3> quant_stim_names{{"silence","sine_997","white_noise"}};
    const std::array<ca::PcmDitherMode,7> quant_modes{{ca::PcmDitherMode::Off,ca::PcmDitherMode::Tpdf,ca::PcmDitherMode::HpTpdf,ca::PcmDitherMode::TpdfNs1,ca::PcmDitherMode::TpdfNs2,ca::PcmDitherMode::HpTpdfNs1,ca::PcmDitherMode::HpTpdfNs2}};
    const auto qstimuli=make_stimuli(512);
    for(const char* qcaf:quant_cafs){
        ca::Filter filter;std::string error;
        if(!filter.load(qcaf,error)){std::cerr<<"quant CAF load failed: "<<error<<"\n";return 1;}
        for(const char* stim_name:quant_stim_names){
            const auto it=std::find_if(qstimuli.begin(),qstimuli.end(),[&](const Stimulus& x){return x.name==stim_name;});
            if(it==qstimuli.end())return 1;
            for(const int bits:{16,24,32}) for(const auto mode:quant_modes){
                ca::DspParams params;params.bits=bits;params.drift=false;params.eq="off";params.gain_db=0.0;params.fade_ms=0.1;params.seed=0xA55A1234ULL;params.dither_mode=mode;params.dither=mode!=ca::PcmDitherMode::Off;
                ca::Dsp first,replay;if(!first.init(filter,params,error)||!replay.init(filter,params,error)){std::cerr<<"quant DSP init: "<<error<<"\n";return 1;}first.force_gain(1.0);replay.force_gain(1.0);
                std::array<int32_t,2*(ca::Dsp::B_MAX*16+64)> qa{},qb{};std::uint64_t ih=1469598103934665603ULL,oh=1469598103934665603ULL;for(auto v:it->samples)ih=fnv_i16(ih,v);
                const int shift=32-bits;const std::int64_t divisor=std::int64_t{1}<<shift;const std::int64_t qlo=-(std::int64_t{1}<<(bits-1)),qhi=(std::int64_t{1}<<(bits-1))-1;
                std::size_t samples=0;std::uint64_t out_of_range=0;std::int64_t qmin=qhi,qmax=qlo;double sum=0,sumsq=0;bool deterministic=true;
                for(std::size_t off=0;off<it->samples.size()/2U;off+=ca::Dsp::B_MAX){const int n=static_cast<int>(std::min<std::size_t>(ca::Dsp::B_MAX,it->samples.size()/2U-off));const int na=first.process(it->samples.data()+2U*off,n,qa.data());const int nb=replay.process(it->samples.data()+2U*off,n,qb.data());if(na<=0||na!=nb){std::cerr<<"quantizer empty block\n";return 1;}for(int i=0;i<na*2;++i){if(qa[static_cast<std::size_t>(i)]!=qb[static_cast<std::size_t>(i)])deterministic=false;const std::int64_t q=static_cast<std::int64_t>(qa[static_cast<std::size_t>(i)])/divisor;qmin=std::min(qmin,q);qmax=std::max(qmax,q);if(q<qlo||q>qhi)++out_of_range;const double qd=static_cast<double>(q);sum+=qd;sumsq+=qd*qd;const auto u=static_cast<std::uint32_t>(qa[static_cast<std::size_t>(i)]);for(unsigned b=0;b<4;++b)oh=fnv_byte(oh,std::uint8_t(u>>(8U*b)));++samples;}}
                const double mean=samples?sum/double(samples):0.0,rms=samples?std::sqrt(sumsq/double(samples)):0.0;const std::string mode_name=ca::pcm_dither_mode_name(mode);
                bool pass=deterministic&&out_of_range==0&&first.clips()==0&&first.dither_mode()==mode;
                if(mode==ca::PcmDitherMode::Off&&std::string(stim_name)=="silence")pass=pass&&(rms==0.0);
                if(mode==ca::PcmDitherMode::Tpdf&&std::string(stim_name)=="silence")pass=pass&&(std::fabs(mean)<0.03&&rms>=0.40&&rms<=0.60);
                std::ostringstream row;row<<std::setprecision(12)<<"{\"type\":\"pcm_quantizer_dither\",\"caf\":\""<<filter.name<<"\",\"stimulus\":\""<<stim_name<<"\",\"bits\":"<<bits<<",\"dither_mode\":\""<<mode_name<<"\",\"samples\":"<<samples<<",\"input_fnv1a64\":\""<<std::hex<<ih<<"\",\"output_fnv1a64\":\""<<oh<<std::dec<<"\",\"mean_lsb\":"<<mean<<",\"rms_lsb\":"<<rms<<",\"min_q\":"<<qmin<<",\"max_q\":"<<qmax<<",\"out_of_range\":"<<out_of_range<<",\"deterministic_replay\":"<<(deterministic?"true":"false")<<",\"pass\":"<<(pass?"true":"false")<<"}";
                rows.push_back(row.str());if(!pass){std::cerr<<"quantizer/dither qualification failure "<<qcaf<<" "<<bits<<" "<<mode_name<<" "<<stim_name<<" rms="<<rms<<" mean="<<mean<<"\n";return 1;}
            }
        }
    }
    std::ofstream out(output_path,std::ios::binary);if(!out){std::cerr<<"cannot write "<<output_path<<"\n";return 1;}
    out<<"{\n\"schema\":\"chronaura-phase5-cpp-sandbox/1\",\n\"engine\":\"ca::Dsp::process_double and process; actual C++ runtime FIR/CAF, EQ, gain, PCM quantizer and dither\",\n\"sample_rate_in\":44100,\n\"frames_per_stimulus\":"<<frames<<",\n\"hash_algorithm\":\"FNV-1a-64 over canonical little-endian S16 input and IEEE754 double output bytes; provenance hashes added by wrapper\",\n\"rows\":[";
    for(std::size_t i=0;i<rows.size();++i){if(i)out<<',';out<<rows[i];}
    out<<"],\n\"pass\":true,\n\"limitations\":[\"quantizer/dither qualified by separate C++ regression suite\",\"no ALSA/WASAPI device, OS scheduling or physical DAC\",\"no formal worst-case input bound from these finite stimuli\",\"48 kHz CAF standby\"]\n}\n";
    if(!out){std::cerr<<"report write failed\n";return 1;}
    std::cout<<"PASS C++ Sandbox rows="<<rows.size()<<" report="<<output_path<<"\n";return 0;
}
