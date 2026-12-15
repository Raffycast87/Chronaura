#include "../src/dsd_stream.hpp"

#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <iostream>
#include <limits>
#include <string>
#include <vector>

int main(int argc, char** argv) {
    if (argc != 5) {
        std::cerr << "usage: dsd_signal_lab <352800|705600> <profile> <input_f64_stereo.raw> <output_dop256.raw>\n";
        return 64;
    }
    const unsigned rate = static_cast<unsigned>(std::strtoul(argv[1], nullptr, 10));
    const std::string profile(argv[2]);
    std::ifstream in(argv[3], std::ios::binary | std::ios::ate);
    if (!in) { std::cerr << "cannot open input\n"; return 2; }
    const auto bytes = in.tellg();
    if (bytes < 0 || (static_cast<std::uint64_t>(bytes) % (2U * sizeof(double))) != 0U) {
        std::cerr << "input size is not a whole number of stereo float64 frames\n"; return 2;
    }
    const std::size_t frames = static_cast<std::size_t>(bytes) / (2U * sizeof(double));
    std::vector<double> pcm(frames * 2U);
    in.seekg(0);
    if (!in.read(reinterpret_cast<char*>(pcm.data()), static_cast<std::streamsize>(bytes))) {
        std::cerr << "cannot read input\n"; return 2;
    }
    in.close();

    ca::Dsd256DoPStreamEncoder encoder(rate, profile);
    if (!encoder.valid()) { std::cerr << "invalid rate/profile\n"; return 64; }
    std::ofstream out(argv[4], std::ios::binary | std::ios::trunc);
    if (!out) { std::cerr << "cannot open output\n"; return 2; }

    // 1024 input frames -> 32768 (8x) or 16384 (16x) DSD clocks,
    // comfortably below the candidate preallocation limit of 65536.
    constexpr std::size_t kBlock = 1024U;
    std::vector<std::uint8_t> packed;
    packed.reserve(kBlock * (rate == 352800U ? 16U : 8U) + 16U);
    std::string err;
    std::size_t done = 0U;
    const auto t0 = std::chrono::steady_clock::now();
    while (done < frames) {
        const std::size_t count = std::min(kBlock, frames - done);
        if (!encoder.process_block(pcm.data() + 2U * done, count, packed, err)) {
            const auto t1 = std::chrono::steady_clock::now();
            const double ms = std::chrono::duration<double, std::milli>(t1 - t0).count();
            std::cerr << "FAULT frame=" << done << " of " << frames << " elapsed_ms=" << ms
                      << " max_v=" << encoder.max_v() << " max_state=" << encoder.max_state() << " lookahead_ms=" << encoder.lookahead_ms()
                      << " reason=" << err << "\n";
            return 3;
        }
        out.write(reinterpret_cast<const char*>(packed.data()), static_cast<std::streamsize>(packed.size()));
        if (!out) { std::cerr << "output write failed\n"; return 2; }
        done += count;
    }
    out.close();
    const auto t1 = std::chrono::steady_clock::now();
    const double seconds = std::chrono::duration<double>(t1 - t0).count();
    const double input_seconds = static_cast<double>(frames) / static_cast<double>(rate);
    const double rt = input_seconds > 0.0 ? seconds / input_seconds : 0.0;
    const std::uint64_t clocks = static_cast<std::uint64_t>(frames) * (rate == 352800U ? 32U : 16U);
    std::cout.precision(10);
    std::cout << "RESULT profile=" << encoder.filter_name()
              << " input_rate=" << rate
              << " frames=" << frames
              << " dsd_clocks=" << clocks
              << " elapsed_s=" << seconds
              << " audio_s=" << input_seconds
              << " realtime_factor=" << rt
              << " max_v=" << encoder.max_v()
              << " max_state=" << encoder.max_state()
              << " lookahead_ms=" << encoder.lookahead_ms()
              << " dop_bytes=" << (frames * (rate == 352800U ? 16U : 8U))
              << "\n";
    return 0;
}
