// TEMP DSP-05 stage-split bench: replicates Dsd256DoPStreamEncoder::process_block
// internals with per-stage timers, plus a buffered-interpolation variant.
// Not production code; used only for VM42 profiling evidence.
#include "../src/dsd_stream.hpp"
#include <chrono>
#include <cmath>
#include <cstdio>
#include <string>
#include <vector>
#include <array>
static constexpr double PI = 3.141592653589793238462643383279502884;
using Clock = std::chrono::steady_clock;
static double ms_since(Clock::time_point a, Clock::time_point b) {
    return std::chrono::duration<double, std::milli>(b - a).count();
}
static void pack_replica(const std::vector<uint8_t>& bl, const std::vector<uint8_t>& br,
                         std::vector<uint8_t>& packed) {
    uint16_t wl = 0, wr = 0; unsigned bits = 0; uint8_t marker = 0x05; size_t pos = 0;
    for (size_t i = 0; i < bl.size(); ++i) {
        wl = uint16_t((wl << 1U) | bl[i]); wr = uint16_t((wr << 1U) | br[i]);
        if (++bits == 16U) {
            packed[pos++] = 0; packed[pos++] = uint8_t(wl & 0xffU); packed[pos++] = uint8_t(wl >> 8U); packed[pos++] = marker;
            packed[pos++] = 0; packed[pos++] = uint8_t(wr & 0xffU); packed[pos++] = uint8_t(wr >> 8U); packed[pos++] = marker;
            bits = 0; wl = wr = 0; marker = (marker == 0x05U ? 0xFAU : 0x05U);
        }
    }
}
static bool run_mod(ca::DsdModulatorSelector& mod, const std::vector<double>& cl,
                    const std::vector<double>& cr, std::vector<uint8_t>& bl,
                    std::vector<uint8_t>& br, std::string& err) {
    if (!mod.uses_reference())
        return mod.process_block_sequential(cl.data(), cr.data(), cl.size(), bl.data(), br.data(), err);
    for (size_t i = 0; i < cl.size(); ++i)
        if (!mod.process(cl[i], cr[i], bl[i], br[i], err)) return false;
    return true;
}

int main() {
    const char* names[] = {"ca.ref.05", "ca.feedback.05", "ca.multistage.32"};
    for (unsigned rate : {352800U, 705600U}) {
        const unsigned stages = (rate == 352800U ? 5U : 4U);
        const size_t nbits = size_t(1U) << stages;
        const size_t BLOCK = 2048;
        const size_t clocks = BLOCK * nbits;
        const unsigned BLOCKS = 40;
        std::vector<double> in(BLOCK * 2);
        for (size_t i = 0; i < BLOCK; ++i) {
            double t = double(i) / rate;
            in[2*i]   = .21*std::sin(2*PI*997*t) + .04*std::sin(2*PI*19001*t+.3);
            in[2*i+1] = .19*std::sin(2*PI*1301*t+.71) + .03*std::sin(2*PI*22003*t);
        }
        const double budget_ms = 1000.0 * BLOCK / rate;
        for (const char* name : names) {
            {   // A: exact live encoder
                ca::Dsd256DoPStreamEncoder enc(rate, name);
                std::vector<uint8_t> packed;
                packed.reserve(ca::Dsd256DoPStreamEncoder::MAX_CANDIDATE_CLOCKS/16U*8U+16U);
                std::string err; uint64_t h = 1469598103934665603ULL;
                auto t0 = Clock::now();
                for (unsigned b = 0; b < BLOCKS; ++b) {
                    if (!enc.process_block(in.data(), BLOCK, packed, err)) { std::printf("FAIL A %s\n", err.c_str()); return 2; }
                    for (uint8_t v : packed) { h ^= v; h *= 1099511628211ULL; }
                }
                auto t1 = Clock::now();
                double per = ms_since(t0,t1)/BLOCKS;
                std::printf("rate=%u %-20s A-live-stream   %.3f ms/block (%.1f%% of %.3fms) digest=%016llx\n",
                            rate, name, per, 100.0*per/budget_ms, budget_ms, (unsigned long long)h);
            }
            {   // B: split, process_stream fill (live candidate structure)
                ca::HalfbandCascadeStereoStream interp(stages);
                ca::DsdModulatorSelector mod(name);
                if (!mod.valid()) { std::printf("invalid %s\n", name); return 1; }
                std::vector<double> cl(clocks), cr(clocks);
                std::vector<uint8_t> bl(clocks), br(clocks), packed(clocks/16*8);
                std::string err; double ti=0, tm=0, tp=0; uint64_t h = 1469598103934665603ULL;
                for (unsigned b = 0; b < BLOCKS; ++b) {
                    auto a0 = Clock::now(); size_t at = 0;
                    for (size_t i = 0; i < BLOCK; ++i)
                        interp.process_stream({0.5*in[2*i], 0.5*in[2*i+1]},
                            [&](const ca::StereoSample& s){ cl[at]=s.l; cr[at]=s.r; ++at; });
                    auto a1 = Clock::now();
                    if (!run_mod(mod, cl, cr, bl, br, err)) { std::printf("FAIL B %s\n", err.c_str()); return 2; }
                    auto a2 = Clock::now(); pack_replica(bl, br, packed); auto a3 = Clock::now();
                    ti += ms_since(a0,a1); tm += ms_since(a1,a2); tp += ms_since(a2,a3);
                    for (uint8_t v : packed) { h ^= v; h *= 1099511628211ULL; }
                }
                std::printf("rate=%u %-20s B-split-stream  interp=%.3f mod=%.3f pack=%.3f tot=%.3f digest=%016llx\n",
                            rate, name, ti/BLOCKS, tm/BLOCKS, tp/BLOCKS, (ti+tm+tp)/BLOCKS, (unsigned long long)h);
            }
            if (nbits <= 64) {   // C: split, buffered process()
                ca::HalfbandCascadeStereoStream interp(stages);
                ca::DsdModulatorSelector mod(name);
                std::vector<double> cl(clocks), cr(clocks);
                std::vector<uint8_t> bl(clocks), br(clocks), packed(clocks/16*8);
                std::string err; double ti=0, tm=0, tp=0; uint64_t h = 1469598103934665603ULL;
                std::array<ca::StereoSample, 64> hi{};
                for (unsigned b = 0; b < BLOCKS; ++b) {
                    auto a0 = Clock::now(); size_t at = 0;
                    for (size_t i = 0; i < BLOCK; ++i) {
                        interp.process({0.5*in[2*i], 0.5*in[2*i+1]}, hi);
                        for (size_t j = 0; j < nbits; ++j) { cl[at]=hi[j].l; cr[at]=hi[j].r; ++at; }
                    }
                    auto a1 = Clock::now();
                    if (!run_mod(mod, cl, cr, bl, br, err)) { std::printf("FAIL C %s\n", err.c_str()); return 2; }
                    auto a2 = Clock::now(); pack_replica(bl, br, packed); auto a3 = Clock::now();
                    ti += ms_since(a0,a1); tm += ms_since(a1,a2); tp += ms_since(a2,a3);
                    for (uint8_t v : packed) { h ^= v; h *= 1099511628211ULL; }
                }
                std::printf("rate=%u %-20s C-split-buffer  interp=%.3f mod=%.3f pack=%.3f tot=%.3f digest=%016llx\n",
                            rate, name, ti/BLOCKS, tm/BLOCKS, tp/BLOCKS, (ti+tm+tp)/BLOCKS, (unsigned long long)h);
            }
        }
    }
    return 0;
}
