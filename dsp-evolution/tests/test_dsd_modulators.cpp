#include "../src/dsd_stream.hpp"
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <string>
#include <vector>

static constexpr double PI=3.141592653589793238462643383279502884;
static bool run(const char* name,unsigned fs,size_t n) {
    std::vector<double> in(2U*n);
    for(size_t i=0;i<n;++i){double t=double(i)/fs;double x=0.18*std::sin(2*PI*997*t)+0.035*std::sin(2*PI*11731*t+0.3);in[2*i]=x;in[2*i+1]=0.91*x;}
    std::string err;std::vector<std::uint8_t> whole_bytes,joined,part;
    const size_t bytes_per_frame=fs==352800U?16U:8U;whole_bytes.reserve(n*bytes_per_frame+16U);joined.reserve(n*bytes_per_frame+16U);part.reserve(256U*bytes_per_frame+16U);
    ca::Dsd256DoPStreamEncoder whole(fs,name);
    if(!whole.valid()||!whole.process_block(in.data(),n,whole_bytes,err)){std::fprintf(stderr,"FAIL %s fs=%u whole: %s\n",name,fs,err.c_str());return false;}
    const size_t expected=n*(fs==352800U?16U:8U);
    if(whole_bytes.size()!=expected){std::fprintf(stderr,"FAIL %s fs=%u bytes=%zu expected=%zu\n",name,fs,whole_bytes.size(),expected);return false;}
    for(size_t f=0;f<whole_bytes.size()/8U;++f){std::uint8_t marker=(f&1U)?0xFAU:0x05U;if(whole_bytes[8*f+3]!=marker||whole_bytes[8*f+7]!=marker||whole_bytes[8*f]!=0||whole_bytes[8*f+4]!=0){std::fprintf(stderr,"FAIL %s DoP marker/padding frame=%zu\n",name,f);return false;}}
    ca::Dsd256DoPStreamEncoder split(fs,name);const size_t chunks[]={1,7,31,2,13,64,5,127,3,256,11};size_t pos=0,ci=0;
    while(pos<n){size_t m=std::min(chunks[ci++%11],n-pos);part.clear();if(!split.process_block(in.data()+2*pos,m,part,err)){std::fprintf(stderr,"FAIL %s split: %s\n",name,err.c_str());return false;}joined.insert(joined.end(),part.begin(),part.end());pos+=m;}
    if(joined!=whole_bytes){std::fprintf(stderr,"FAIL %s block-boundary dependence fs=%u\n",name,fs);return false;}
    std::printf("PASS profile=%s fs_in=%u bytes=%zu output=1-bit DoP256 block-invariant\n",name,fs,whole_bytes.size());return true;
}
static bool run_candidate_block_equivalence(const char* name) {
    constexpr size_t n = 12000U;
    std::vector<double> left(n), right(n);
    for (size_t i=0; i<n; ++i) {
        const double t = static_cast<double>(i) / 11289600.0;
        left[i] = 0.19 * std::sin(2.0 * PI * 997.0 * t) + 0.025 * std::sin(2.0 * PI * 7311.0 * t);
        right[i] = 0.17 * std::sin(2.0 * PI * 1301.0 * t + 0.31) - 0.018 * std::sin(2.0 * PI * 9137.0 * t);
    }
    ca::DsdCandidateStereoModulator block(name), scalar(name);
    if (!block.valid() || !scalar.valid()) return false;
    std::vector<std::uint8_t> ql(n), qr(n), sl(n), sr(n);
    const size_t chunks[] = {1U, 7U, 31U, 257U, 1024U, 4093U};
    size_t pos = 0, ci = 0;
    std::string err;
    while (pos < n) {
        const size_t count = std::min(chunks[ci++ % 6U], n - pos);
        if (!block.process_block_sequential(left.data()+pos, right.data()+pos, count,
                                             ql.data()+pos, qr.data()+pos, err)) {
            std::fprintf(stderr, "FAIL %s sequential block: %s\n", name, err.c_str());
            return false;
        }
        for (size_t j=0; j<count; ++j) {
            if (!scalar.process(left[pos+j], right[pos+j], sl[pos+j], sr[pos+j], err)) {
                std::fprintf(stderr, "FAIL %s scalar reference: %s\n", name, err.c_str());
                return false;
            }
        }
        pos += count;
    }
    if (ql != sl || qr != sr) {
        std::fprintf(stderr, "FAIL %s sequential block differs from scalar reference\n", name);
        return false;
    }
    std::printf("PASS profile=%s sequential-block output bit-identical to scalar (%zu clocks)\n", name, n);
    return true;
}

int main(){const char* names[]={"ca.ref.05","ca.temporal.07","ca.dynamic.05","ca.multistage.32","ca.feedback.05"};for(const char* n:names){if(!run(n,352800U,300U)||!run(n,705600U,300U))return 1;}const char* candidates[]={"ca.temporal.07","ca.dynamic.05","ca.multistage.32","ca.feedback.05"};for(const char* n:candidates)if(!run_candidate_block_equivalence(n))return 1;ca::Dsd256DoPStreamEncoder bad(352800U,"not-a-modulator");if(bad.valid()){std::puts("FAIL unknown profile accepted");return 1;}std::puts("PASS unknown profile rejected");return 0;}
