#include "../src/dsp.hpp"
#include "../src/dsd_stream.hpp"
#include <array>
#include <atomic>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <new>
#include <string>
#include <vector>

static std::atomic<bool> track_alloc{false};
static std::atomic<unsigned> alloc_count{0}, free_count{0};
void* operator new(std::size_t n) { if(track_alloc.load(std::memory_order_relaxed)) ++alloc_count; if(void* p=std::malloc(n)) return p; throw std::bad_alloc(); }
void* operator new[](std::size_t n) { if(track_alloc.load(std::memory_order_relaxed)) ++alloc_count; if(void* p=std::malloc(n)) return p; throw std::bad_alloc(); }
void operator delete(void* p) noexcept { if(track_alloc.load(std::memory_order_relaxed)) ++free_count; std::free(p); }
void operator delete[](void* p) noexcept { if(track_alloc.load(std::memory_order_relaxed)) ++free_count; std::free(p); }
void operator delete(void* p, std::size_t) noexcept { if(track_alloc.load(std::memory_order_relaxed)) ++free_count; std::free(p); }
void operator delete[](void* p, std::size_t) noexcept { if(track_alloc.load(std::memory_order_relaxed)) ++free_count; std::free(p); }

int main(int argc,char**argv) {
    constexpr std::array<const char*,5> profiles{{"ca.ref.05","ca.temporal.07","ca.dynamic.05","ca.multistage.32","ca.feedback.05"}};
    constexpr std::size_t frames = 256;
    std::array<double,frames*2> input{};
    for (unsigned rate : {352800U,705600U}) {
        for (const char* profile : profiles) {
            ca::Dsd256DoPStreamEncoder encoder(rate, profile);
            if (!encoder.valid()) { std::fprintf(stderr,"invalid encoder %s at %u\n",profile,rate); return 1; }
            std::vector<std::uint8_t> packed;
            packed.reserve(ca::Dsd256DoPStreamEncoder::MAX_CANDIDATE_CLOCKS / 16U * 8U + 16U);
            std::string error;
            for (unsigned block=0; block<8; ++block) {
                for (std::size_t i=0;i<frames;++i) {
                    const double t=double(block*frames+i)/double(rate);
                    input[2*i]=0.22*std::sin(2.0*3.14159265358979323846*997.0*t);
                    input[2*i+1]=0.17*std::sin(2.0*3.14159265358979323846*431.0*t+0.23);
                }
                alloc_count=0; free_count=0; track_alloc=true;
                const bool ok=encoder.process_block(input.data(),frames,packed,error);
                track_alloc=false;
                if (!ok) { std::fprintf(stderr,"%s/%u block %u failed: %s\n",profile,rate,block,error.c_str()); return 2; }
                if (alloc_count.load()!=0 || free_count.load()!=0) {
                    std::fprintf(stderr,"%s/%u block %u allocated=%u freed=%u\n",profile,rate,block,alloc_count.load(),free_count.load()); return 3;
                }
                if (packed.size()%8U) { std::fprintf(stderr,"DoP alignment failure %s/%u\n",profile,rate); return 4; }
            }
            const double state=encoder.max_state(), v=encoder.max_v();
            if (!std::isfinite(state) || !std::isfinite(v) || !(state>0.0) || !(v>0.0)) {
                std::fprintf(stderr,"invalid diagnostics %s/%u state=%.9g v=%.9g\n",profile,rate,state,v); return 5;
            }
            std::printf("PASS profile=%s rate=%u state_max=%.9g v_max=%.9g blocks=8 rt_alloc=0 rt_free=0\n",profile,rate,state,v);
        }
    }
    // Insufficient output capacity must fail closed without trying to grow a vector.
    {
        const double one[2]={0.1,-0.1};std::vector<std::uint8_t> too_small;std::string error;error.reserve(256U);
        ca::Dsd256DoPStreamEncoder enc(352800U,"ca.ref.05");alloc_count=0;free_count=0;track_alloc=true;
        const bool ok=enc.process_block(one,1U,too_small,error);track_alloc=false;
        if(ok||alloc_count.load()!=0||free_count.load()!=0||error.find("non preallocato")==std::string::npos){std::fprintf(stderr,"DoP capacity fail-closed contract failed\n");return 16;}
        ca::Dsd256StreamEncoder legacy(352800U,"ca.ref.05");std::vector<std::uint8_t> too_small_legacy;error.clear();
        alloc_count=0;free_count=0;track_alloc=true;const bool legacy_ok=legacy.process_block(one,1U,too_small_legacy,error);track_alloc=false;
        if(legacy_ok||alloc_count.load()!=0||free_count.load()!=0||error.find("non preallocato")==std::string::npos){std::fprintf(stderr,"legacy DSD capacity fail-closed contract failed\n");return 17;}
        std::puts("PASS DSD output capacity guard: undersized buffers rejected without allocation");
    }
    if(argc!=3){std::fprintf(stderr,"usage: test_dsd_rt_profiles x8_filter.caf x16_filter.caf\n");return 6;}
    // Integrated real C++ PCM->CAF/EQ/gain->DSD256 DoP path: allocation counters
    // are enabled only while the processing blocks execute.
    const char* caf_paths[2]={argv[1],argv[2]};
    for(unsigned mult_index=0;mult_index<2;++mult_index){
        ca::Filter filter;std::string load_error;
        if(!filter.load(caf_paths[mult_index],load_error)){std::fprintf(stderr,"CAF load failed: %s\n",load_error.c_str());return 7;}
        const unsigned rate=44100U*filter.L;
        for(const char* profile:profiles){
            ca::DspParams params;params.bits=24;params.drift=false;params.eq="off";params.gain_db=-6.0;params.fade_ms=0.1;params.seed=0x12345678ULL;
            ca::Dsp dsp;if(!dsp.init(filter,params,load_error)){std::fprintf(stderr,"DSP init failed: %s\n",load_error.c_str());return 8;}dsp.set_target_gain(1.0);
            ca::Dsd256DoPStreamEncoder encoder(rate,profile);if(!encoder.valid())return 9;
            std::array<int16_t,frames*2> pcm{};std::array<double,frames*16*2+256> upsampled{};
            std::vector<std::uint8_t> dop;dop.reserve(70000U);std::string error;error.reserve(256U);
            for(unsigned block=0;block<8;++block){
                for(std::size_t i=0;i<frames;++i){const double t=double(block*frames+i)/44100.0;pcm[2*i]=static_cast<int16_t>(std::lrint(4500.0*std::sin(2.0*3.14159265358979323846*997.0*t)));pcm[2*i+1]=static_cast<int16_t>(std::lrint(3500.0*std::sin(2.0*3.14159265358979323846*431.0*t+0.2)));}
                alloc_count=0;free_count=0;track_alloc=true;
                const int m=dsp.process_double(pcm.data(),static_cast<int>(frames),upsampled.data());
                const bool ok=m>0&&encoder.process_block(upsampled.data(),static_cast<std::size_t>(m),dop,error);
                track_alloc=false;
                if(!ok||dop.size()%8U){std::fprintf(stderr,"integrated C++ chain failed %s/%u: %s\n",profile,rate,error.c_str());return 10;}
                if(alloc_count.load()!=0||free_count.load()!=0){std::fprintf(stderr,"integrated C++ chain RT allocation %s/%u alloc=%u free=%u\n",profile,rate,alloc_count.load(),free_count.load());return 11;}
            }
            if(!std::isfinite(encoder.max_state())||!std::isfinite(encoder.max_v()))return 12;
            std::printf("PASS integrated_pcm_to_dsd profile=%s rate=%u blocks=8 rt_alloc=0 rt_free=0 state_max=%.9g v_max=%.9g\n",profile,rate,encoder.max_state(),encoder.max_v());
        }
    }
    // PCM integer quantizer/dither hot path: all precision/mode combinations
    // must remain allocation-free after Dsp::init().
    const std::array<ca::PcmDitherMode,7> pcm_modes{{ca::PcmDitherMode::Off,ca::PcmDitherMode::Tpdf,ca::PcmDitherMode::HpTpdf,ca::PcmDitherMode::TpdfNs1,ca::PcmDitherMode::TpdfNs2,ca::PcmDitherMode::HpTpdfNs1,ca::PcmDitherMode::HpTpdfNs2}};
    ca::Filter pcm_filter;std::string pcm_error;if(!pcm_filter.load(caf_paths[0],pcm_error))return 13;
    for(int bits:{16,24,32})for(const auto mode:pcm_modes){
        ca::DspParams params;params.bits=bits;params.drift=false;params.eq="off";params.gain_db=0.0;params.seed=0xAABBCCDDULL;params.dither_mode=mode;params.dither=mode!=ca::PcmDitherMode::Off;
        ca::Dsp dsp;if(!dsp.init(pcm_filter,params,pcm_error))return 14;dsp.force_gain(1.0);
        std::array<int16_t,frames*2> pcm{};std::array<int32_t,frames*8*2+256> output{};
        for(unsigned block=0;block<8;++block){for(std::size_t i=0;i<frames;++i){const double t=double(block*frames+i)/44100.0;pcm[2*i]=static_cast<int16_t>(std::lrint(7000.0*std::sin(2.0*3.14159265358979323846*997.0*t)));pcm[2*i+1]=static_cast<int16_t>(std::lrint(5000.0*std::sin(2.0*3.14159265358979323846*431.0*t+0.2)));}
            alloc_count=0;free_count=0;track_alloc=true;const int m=dsp.process(pcm.data(),static_cast<int>(frames),output.data());track_alloc=false;
            if(m<=0||alloc_count.load()!=0||free_count.load()!=0){std::fprintf(stderr,"PCM RT allocation/processing failure bits=%d mode=%s alloc=%u free=%u\n",bits,ca::pcm_dither_mode_name(mode),alloc_count.load(),free_count.load());return 15;}
        }
        std::printf("PASS integrated_pcm_quantizer bits=%d mode=%s blocks=8 rt_alloc=0 rt_free=0\n",bits,ca::pcm_dither_mode_name(mode));
    }
    return 0;
}
