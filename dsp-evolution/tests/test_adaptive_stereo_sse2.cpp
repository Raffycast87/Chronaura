#include "../src/adaptive_stereo_sse2.hpp"
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <string>

namespace {
constexpr std::size_t W = 16934;
constexpr std::size_t N = 240000;

template <std::size_t Order>
bool run(const char* label, const chronaura::advanced::BlendConfig& cfg) {
    using namespace chronaura::advanced;
    AdaptiveBlend1Bit<Order> scalar_l(cfg, 11289600.0), scalar_r(cfg, 11289600.0);
    AdaptiveBlend1BitStereoSse2<Order> simd(cfg, 11289600.0);
    LookaheadPeakDelay<W> delay_l, delay_r;
    delay_l.reset(); delay_r.reset();
    for (std::size_t i=0;i<W;++i) {
        double dx=0,px=0; bool produced=false;
        delay_l.push(0.0,dx,px,produced); delay_r.push(0.0,dx,px,produced);
    }
    for (std::size_t i=0;i<N;++i) {
        const double t = static_cast<double>(i) / 11289600.0;
        double l = 0.21*std::sin(2.0*3.141592653589793*997.0*t)
                 + 0.08*std::sin(2.0*3.141592653589793*19001.0*t+0.3);
        double r = 0.19*std::sin(2.0*3.141592653589793*1301.0*t+0.71)
                 + 0.07*std::sin(2.0*3.141592653589793*22003.0*t);
        if ((i % 17321U) < 8U) { l *= 1.7; r *= 1.65; }
        l = std::max(-0.49, std::min(0.49, l));
        r = std::max(-0.49, std::min(0.49, r));
        double dl=0,pl=0,dr=0,pr=0; bool ol=false,orr=false;
        if (!delay_l.push(l,dl,pl,ol) || !delay_r.push(r,dr,pr,orr) || ol!=orr) {
            std::printf("FAIL %s lookahead\n",label); return false;
        }
        if (!ol) continue;
        std::uint8_t sl=0,sr=0,vl=0,vr=0;
        if (!scalar_l.process(dl,pl,sl) || !scalar_r.process(dr,pr,sr)) {
            std::printf("FAIL %s scalar fault at %zu\n",label,i); return false;
        }
        if (!simd.process(dl,dr,pl,pr,vl,vr)) {
            std::printf("FAIL %s SIMD fault at %zu\n",label,i); return false;
        }
        if (sl!=vl || sr!=vr) {
            std::printf("FAIL %s mismatch at %zu scalar=%u,%u simd=%u,%u\n",label,i,sl,sr,vl,vr); return false;
        }
    }
    const auto& a=scalar_l.stats(); const auto& b=simd.stats(0);
    const auto& c=scalar_r.stats(); const auto& d=simd.stats(1);
    if (a.samples!=b.samples || c.samples!=d.samples ||
        a.safe_fallback_samples!=b.safe_fallback_samples || c.safe_fallback_samples!=d.safe_fallback_samples ||
        a.max_abs_v!=b.max_abs_v || c.max_abs_v!=d.max_abs_v ||
        a.lambda_sum!=b.lambda_sum || c.lambda_sum!=d.lambda_sum) {
        std::printf("FAIL %s statistics mismatch\n",label); return false;
    }
    std::printf("PASS %s SSE2 stereo bit-identical (%llu emitted pairs)\n",label,
                static_cast<unsigned long long>(a.samples));
    return true;
}
}

int main() {
    const bool ok7 = run<7>("temporal-order-7", chronaura::advanced::temporal_config());
    const bool ok5 = run<5>("dynamic-order-5", chronaura::advanced::dynamic_config());
    return (ok7 && ok5) ? 0 : 1;
}
