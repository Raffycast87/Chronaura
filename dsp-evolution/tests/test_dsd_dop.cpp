// Test DoP256 framing for S32_LE USB PCM endpoints.
#include "../src/dsd_stream.hpp"
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <string>
#include <vector>

static constexpr double PI = 3.141592653589793238462643383279502884;
static std::vector<double> signal(unsigned fs, size_t n) {
    std::vector<double> v(2U*n);
    for (size_t i=0;i<n;++i) {
        const double t=double(i)/fs;
        const double x=0.22*std::sin(2*PI*997*t)+0.04*std::sin(2*PI*11731*t+0.3);
        v[2*i]=x; v[2*i+1]=0.93*x;
    }
    return v;
}
static bool run(unsigned fs, size_t n) {
    auto in=signal(fs,n); std::string err; std::vector<uint8_t> whole_bytes;
    const size_t bytes_per_frame=(size_t)(11289600U/fs)/2U;whole_bytes.reserve(n*bytes_per_frame+16U); // 8 bytes per 16-clock DoP frame
    ca::Dsd256DoPStreamEncoder whole(fs,"ca.ref.05");
    if(!whole.valid() || !whole.process_block(in.data(),n,whole_bytes,err)) {
        std::fprintf(stderr,"DoP fs=%u: %s\n",fs,err.c_str()); return false;
    }
    const size_t expect=n*bytes_per_frame;
    if(whole_bytes.size()!=expect || whole_bytes.size()%8U) {
        std::fprintf(stderr,"DoP fs=%u: size %zu expected %zu\n",fs,whole_bytes.size(),expect); return false;
    }
    // S32_LE bytes: [padding, DSD-low, DSD-high, marker] per channel.
    const size_t frames=whole_bytes.size()/8U;
    for(size_t f=0;f<frames;++f) {
        const uint8_t marker=(f&1U)?0xFAU:0x05U;
        if(whole_bytes[8U*f+3U]!=marker || whole_bytes[8U*f+7U]!=marker ||
           whole_bytes[8U*f]!=0 || whole_bytes[8U*f+4U]!=0) {
            std::fprintf(stderr,"DoP marker/padding errati a frame %zu\n",f); return false;
        }
    }
    ca::Dsd256DoPStreamEncoder split(fs,"ca.ref.05"); std::vector<uint8_t> joined, part;joined.reserve(n*bytes_per_frame+16U);part.reserve(256U*bytes_per_frame+16U);
    const size_t chunks[]={1,7,31,2,13,64,5,127,3,256,11}; size_t pos=0,ci=0;
    while(pos<n) { size_t m=std::min(chunks[ci++%11],n-pos); part.clear();
        if(!split.process_block(in.data()+2U*pos,m,part,err)) { std::fprintf(stderr,"split: %s\n",err.c_str()); return false; }
        joined.insert(joined.end(),part.begin(),part.end()); pos+=m;
    }
    if(joined!=whole_bytes) { std::fprintf(stderr,"DoP output depends on block boundaries\n"); return false; }
    std::printf("PASS DoP256 fs_in=%u -> S32_LE 705600 Hz, %zu frames, markers/padding/block state valid, max_state=%.4g\n",fs,frames,whole.max_state());
    return true;
}
int main() {
    if(!run(352800U,257U)) return 1;
    if(!run(705600U,259U)) return 1;
    // Direct 1:1 native-rate entry (8 half-band stages, no FIR oversampling).
    if(!run(44100U,130U)) return 1;
    ca::Dsd256DoPStreamEncoder bad(48000U,"ca.ref.05");
    if(bad.valid()) { std::fprintf(stderr,"unsupported input rate accepted\n"); return 1; }
    std::puts("PASS DoP256 stereo framing"); return 0;
}
