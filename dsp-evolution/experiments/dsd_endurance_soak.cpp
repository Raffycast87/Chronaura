#include "../src/dsd_stream.hpp"
#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <iostream>
#include <string>
#include <vector>

int main(int argc, char** argv) {
    if (argc != 4) { std::cerr << "usage: dsd_endurance_soak <352800|705600> <profile> <seconds>\n"; return 64; }
    const unsigned rate = static_cast<unsigned>(std::strtoul(argv[1], nullptr, 10));
    const std::string profile = argv[2];
    const double seconds = std::strtod(argv[3], nullptr);
    if ((rate != 352800U && rate != 705600U) || !std::isfinite(seconds) || seconds <= 0.0 || seconds > 3600.0) return 64;
    ca::Dsd256DoPStreamEncoder encoder(rate, profile);
    if (!encoder.valid()) { std::cerr << "invalid profile/rate\n"; return 64; }
    constexpr std::size_t block = 1024U;
    const std::uint64_t total = static_cast<std::uint64_t>(std::llround(seconds * rate));
    std::vector<double> input(block * 2U);
    std::vector<std::uint8_t> packed;
    packed.reserve(block * (rate == 352800U ? 16U : 8U) + 16U);
    const double w1 = 2.0 * 3.14159265358979323846 * 997.0 / rate;
    const double w2 = 2.0 * 3.14159265358979323846 * 19003.0 / rate;
    double s1=0.0,c1=1.0,s2=0.0,c2=1.0;
    const double ds1=std::sin(w1), dc1=std::cos(w1), ds2=std::sin(w2), dc2=std::cos(w2);
    std::uint64_t rng=0x8D12E4A7C39B5F61ULL, frames=0, dop_frames=0;
    std::uint8_t expected_marker=0x05U;
    std::string err;
    const auto start=std::chrono::steady_clock::now();
    while (frames < total) {
        const std::size_t n=static_cast<std::size_t>(std::min<std::uint64_t>(block,total-frames));
        for (std::size_t i=0;i<n;++i) {
            rng ^= rng >> 12; rng ^= rng << 25; rng ^= rng >> 27;
            const double noise=(static_cast<double>((rng*2685821657736338717ULL)>>11) / 9007199254740992.0 - 0.5) * 0.035;
            const double burst=((frames+i) % (rate*7ULL) < rate/20U) ? 0.12 : 0.0;
            const double env=0.78 + 0.18*std::sin(2.0*3.14159265358979323846*0.17*static_cast<double>(frames+i)/rate);
            input[2*i]=env*(0.30*s1+0.055*s2+noise)+burst;
            input[2*i+1]=env*(0.27*c1-0.06*c2-noise*0.73)-burst*0.83;
            const double ns1=s1*dc1+c1*ds1, nc1=c1*dc1-s1*ds1; s1=ns1;c1=nc1;
            const double ns2=s2*dc2+c2*ds2, nc2=c2*dc2-s2*ds2; s2=ns2;c2=nc2;
        }
        if (!encoder.process_block(input.data(),n,packed,err)) {
            std::cerr << "FAULT frame=" << frames << " reason=" << err << " max_v=" << encoder.max_v() << " max_state=" << encoder.max_state() << '\n'; return 3;
        }
        for (std::size_t pos=0;pos<packed.size();pos+=8U) {
            if (packed[pos]!=0U || packed[pos+4U]!=0U || packed[pos+3U]!=expected_marker || packed[pos+7U]!=expected_marker) {
                std::cerr << "DOP_MARKER_FAULT frame=" << frames << " byte=" << pos << '\n'; return 4;
            }
            expected_marker = expected_marker==0x05U ? 0xFAU : 0x05U;
            ++dop_frames;
        }
        frames += n;
    }
    const auto end=std::chrono::steady_clock::now();
    const double wall=std::chrono::duration<double>(end-start).count();
    const double audio=static_cast<double>(frames)/rate;
    std::cout.precision(12);
    std::cout << "RESULT profile=" << profile << " input_rate=" << rate << " audio_s=" << audio
              << " wall_s=" << wall << " realtime_factor=" << wall/audio << " frames=" << frames
              << " dop_frames=" << dop_frames << " max_v=" << encoder.max_v()
              << " max_state=" << encoder.max_state() << " lookahead_ms=" << encoder.lookahead_ms()
              << " dop_marker_check=PASS\n";
    return 0;
}
