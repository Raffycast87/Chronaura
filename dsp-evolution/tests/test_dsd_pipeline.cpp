// Test integrato pipeline streaming DSD256: x8/x16, continuita' fra blocchi,
// packer U32_BE e rifiuto delle configurazioni non supportate.
#include "../src/dsd_stream.hpp"
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <string>
#include <vector>

static constexpr double PI = 3.141592653589793238462643383279502884;

static std::vector<double> make_signal(unsigned fs, size_t n) {
    std::vector<double> v(2U*n);
    for (size_t i=0; i<n; ++i) {
        const double t = double(i)/fs;
        const double x = 0.12*std::sin(2.0*PI*997.0*t)
                       + 0.035*std::sin(2.0*PI*7013.0*t + 0.2);
        v[2U*i] = x;
        v[2U*i+1U] = 0.91*x + 0.008*std::cos(2.0*PI*311.0*t);
    }
    return v;
}

static bool run_rate(unsigned fs, size_t n) {
    const auto input = make_signal(fs,n);
    ca::Dsd256StreamEncoder whole(fs,"ca.ref.05");
    if (!whole.valid()) {
        std::fprintf(stderr,"rate %u: encoder intero non valido\n",fs);
        return false;
    }
    std::vector<uint8_t> a;
    const size_t bytes_per_input=fs==352800U?8U:4U;
    a.reserve(n*bytes_per_input+16U);
    std::string err;
    if (!whole.process_block(input.data(),n,a,err) || !whole.finish(err)) {
        std::fprintf(stderr,"rate %u: pipeline intera fallita: %s\n",fs,err.c_str());
        return false;
    }
    const size_t expected = fs==352800U ? n*8U : (n/2U)*8U;
    if (a.size()!=expected) {
        std::fprintf(stderr,"rate %u: output bytes %zu, attesi %zu\n",fs,a.size(),expected);
        return false;
    }

    ca::Dsd256StreamEncoder split(fs,"ca.ref.05");
    std::vector<uint8_t> b, part;
    b.reserve(n*bytes_per_input+16U);part.reserve(256U*bytes_per_input+16U);
    const size_t chunks[] = {1,7,31,2,13,64,5,127,3,256,11};
    size_t pos=0, ci=0;
    while (pos<n) {
        const size_t count=std::min(chunks[ci++%(sizeof(chunks)/sizeof(chunks[0]))],n-pos);
        part.clear();
        if (!split.process_block(input.data()+2U*pos,count,part,err)) {
            std::fprintf(stderr,"rate %u block %zu: %s\n",fs,pos,err.c_str());
            return false;
        }
        b.insert(b.end(),part.begin(),part.end());
        pos+=count;
    }
    if (!split.finish(err)) {
        std::fprintf(stderr,"rate %u split finish: %s\n",fs,err.c_str());
        return false;
    }
    if (a!=b) {
        std::fprintf(stderr,"rate %u: output diverso a seconda della dimensione dei blocchi (%zu vs %zu byte)\n",fs,a.size(),b.size());
        return false;
    }
    std::printf("PASS pipeline DSD256 input=%u, frame ALSA=352800, output=%zu byte, blocchi invarianti, max_state=%.4g max_v=%.4g\n",
                fs,a.size(),whole.max_state(),whole.max_v());
    return true;
}

int main() {
    // 352.8 kHz: 32 bit DSD per frame di ingresso, uscita U32 completa.
    if (!run_rate(352800U,257U)) return 1;
    // 705.6 kHz: 16 bit per frame; numero pari per chiudere il sample U32.
    if (!run_rate(705600U,258U)) return 1;

    ca::Dsd256StreamEncoder invalid(44100U,"ca.ref.05");
    if (invalid.valid()) {
        std::fprintf(stderr,"encoder ha accettato un input rate non supportato\n");
        return 1;
    }
    ca::Dsd256StreamEncoder bad_filter(352800U,"missing-filter");
    if (bad_filter.valid()) {
        std::fprintf(stderr,"encoder ha accettato un filtro sconosciuto\n");
        return 1;
    }
    ca::Dsd256StreamEncoder over(352800U,"ca.ref.05");
    const double too_hot[2]={1.2,0.0};
    std::vector<uint8_t> rejected;
    std::string over_err;
    if (over.process_block(too_hot,1,rejected,over_err)) {
        std::fprintf(stderr,"pipeline ha accettato un input oltre il limite di headroom\n");
        return 1;
    }
    std::puts("PASS: pipeline stereo DSD256, packing U32_BE e continuita' di stato verificati; configurazioni non valide rifiutate");
    return 0;
}
