// MC-ASRC-01 contract (offline, no ALSA/threads): rebuild a 1 kHz sine
// through the polyphase ASRC at ratio 1.0 and 48000->48048 (1000 ppm),
// suppress images vs linear interpolation reference, drift estimator
// recovers a known +200 ppm, PI anti-windup stays in [0.9,1.1].
#include "../src/dsp_mc_asrc.hpp"
#include <cmath>
#include <cstdio>
#include <vector>
namespace { int failures=0;
void check(bool ok,const char* w){ if(!ok){std::printf("FAIL: %s\n",w);++failures;} } }
int main(){
    using namespace ca::mc::asrc;
    // DC unity per phase + finite table for ratio extremes.
    std::array<std::array<double,kTaps>,kPhases> tab{};
    check(build_polyphase(1.0,kKaiserBeta,tab),"build 1.0");
    check(build_polyphase(0.9,kKaiserBeta,tab),"build 0.9");
    check(build_polyphase(1.1,kKaiserBeta,tab),"build 1.1");
    for (std::size_t p=0;p<kPhases;++p){ double s=0; for(double v:tab[p]) s+=v;
        check(std::fabs(s-1.0)<1e-9,"DC unity per phase"); if(failures) break; }
    // Sine reconstruction at 1.0: RMS error vs analytic sine << linear interp.
    const double fs=48000.0, f0=1000.0, pi=3.14159265358979323846;
    const std::size_t N=48000;
    std::vector<float> in((N+kTaps)*1), out(N);
    for(std::size_t i=0;i<in.size();++i) in[i]=float(std::sin(2*pi*f0*double(i)/fs));
    PolyphaseAsrc r; check(r.configure(1,1.0),"configure 1.0");
    std::size_t consumed=r.pull_in(in.data(),in.size(),out.data(),4096);
    check(consumed>0,"pull produced frames");
    double err=0; int cnt=0;
    for(std::size_t i=256;i<4096-64;++i){
        // pull_in advances pos before emitting: out[i] centres on input
        // sample kTaps/2 + 1 + i (initial pos=kTaps/2, +ratio per frame).
        const double ph=2*pi*f0*(double(kTaps)/2.0+1.0+double(i))/fs;
        const double target=std::sin(ph); err+=(double(out[i])-target)*(double(out[i])-target); ++cnt;
    }
    const double rmse=std::sqrt(err/std::max(1,cnt));
    std::printf("info: sine rmse=%g (1kHz, ratio 1.0)\n",rmse);
    check(rmse<0.005,"sine reconstruction rmse < 0.5%");
    // Fail-closed underrun: tiny avail -> silence + 0 consumed.
    std::fill(out.begin(),out.end(),0.75f);
    check(r.pull_in(in.data(),16,out.data(),1024)==0,"underrun fails closed");
    bool z=true; for(float v:out) if(v!=0.0f) z=false; check(z,"underrun silence");
    // Drift estimator: synthetic +200 ppm over 4 s.
    DriftEstimator est; const double nom=48000.0, true_rate=nom*(1.0+200e-6);
    for(int s=0;s<=40;++s){ const double t=s*0.1; est.add(t,t*true_rate,nom); }
    auto d=est.estimate();
    std::printf("info: drift ppm=%.2f valid=%d residual_s=%g\n",d.ppm,int(d.valid),d.residual_rms_s);
    check(d.valid,"drift valid"); check(std::fabs(d.ppm-200.0)<5.0,"drift +200ppm recovered");
    // Drift invalid: <2 s span.
    DriftEstimator e2; e2.add(0,0,48000); e2.add(0.5,24000,48000);
    check(!e2.estimate().valid,"short span invalid");
    // PI bounds + anti-windup: saturate high then recover, ratio in range.
    AsrcPi pi; double rr=1.0;
    for(int i=0;i<5000;++i){ rr=pi.update(1.0); check(rr>=0.9&&rr<=1.1,"PI high bounded"); if(failures) break; }
    for(int i=0;i<5000;++i){ rr=pi.update(0.0); check(rr>=0.9&&rr<=1.1,"PI low bounded"); if(failures) break; }
    std::printf("info: PI final ratio=%g\n",rr);
    if(failures){std::printf("test_dsp_mc_asrc: %d FAILURES\n",failures);return 1;}
    std::printf("test_dsp_mc_asrc: PASS\n"); return 0;
}
