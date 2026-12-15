#include <emmintrin.h>
#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <vector>

#if defined(__GNUC__) || defined(__clang__)
#define NOINLINE __attribute__((noinline))
#else
#define NOINLINE
#endif

static NOINLINE double dot8_reference(const double* h, const double* c, int T) {
    double a0=0,a1=0,a2=0,a3=0,a4=0,a5=0,a6=0,a7=0;
    for (int t=0;t<T;t+=8) {
        a0+=h[t]*c[t]; a1+=h[t+1]*c[t+1]; a2+=h[t+2]*c[t+2]; a3+=h[t+3]*c[t+3];
        a4+=h[t+4]*c[t+4]; a5+=h[t+5]*c[t+5]; a6+=h[t+6]*c[t+6]; a7+=h[t+7]*c[t+7];
    }
    return ((a0+a1)+(a2+a3))+((a4+a5)+(a6+a7));
}

static NOINLINE void dot8_stereo_sse2(const double* hl,const double* hr,const double* c,int T,double& ol,double& orr) {
    __m128d a0=_mm_setzero_pd(),a1=_mm_setzero_pd(),a2=_mm_setzero_pd(),a3=_mm_setzero_pd();
    __m128d a4=_mm_setzero_pd(),a5=_mm_setzero_pd(),a6=_mm_setzero_pd(),a7=_mm_setzero_pd();
    for(int t=0;t<T;t+=8) {
        a0=_mm_add_pd(a0,_mm_mul_pd(_mm_set_pd(hr[t],hl[t]),_mm_unpacklo_pd(_mm_load_sd(c+t), _mm_load_sd(c+t))));
        a1=_mm_add_pd(a1,_mm_mul_pd(_mm_set_pd(hr[t+1],hl[t+1]),_mm_unpacklo_pd(_mm_load_sd(c+t+1), _mm_load_sd(c+t+1))));
        a2=_mm_add_pd(a2,_mm_mul_pd(_mm_set_pd(hr[t+2],hl[t+2]),_mm_unpacklo_pd(_mm_load_sd(c+t+2), _mm_load_sd(c+t+2))));
        a3=_mm_add_pd(a3,_mm_mul_pd(_mm_set_pd(hr[t+3],hl[t+3]),_mm_unpacklo_pd(_mm_load_sd(c+t+3), _mm_load_sd(c+t+3))));
        a4=_mm_add_pd(a4,_mm_mul_pd(_mm_set_pd(hr[t+4],hl[t+4]),_mm_unpacklo_pd(_mm_load_sd(c+t+4), _mm_load_sd(c+t+4))));
        a5=_mm_add_pd(a5,_mm_mul_pd(_mm_set_pd(hr[t+5],hl[t+5]),_mm_unpacklo_pd(_mm_load_sd(c+t+5), _mm_load_sd(c+t+5))));
        a6=_mm_add_pd(a6,_mm_mul_pd(_mm_set_pd(hr[t+6],hl[t+6]),_mm_unpacklo_pd(_mm_load_sd(c+t+6), _mm_load_sd(c+t+6))));
        a7=_mm_add_pd(a7,_mm_mul_pd(_mm_set_pd(hr[t+7],hl[t+7]),_mm_unpacklo_pd(_mm_load_sd(c+t+7), _mm_load_sd(c+t+7))));
    }
    alignas(16) double v0[2],v1[2],v2[2],v3[2],v4[2],v5[2],v6[2],v7[2];
    _mm_store_pd(v0,a0);_mm_store_pd(v1,a1);_mm_store_pd(v2,a2);_mm_store_pd(v3,a3);
    _mm_store_pd(v4,a4);_mm_store_pd(v5,a5);_mm_store_pd(v6,a6);_mm_store_pd(v7,a7);
    ol=((v0[0]+v1[0])+(v2[0]+v3[0]))+((v4[0]+v5[0])+(v6[0]+v7[0]));
    orr=((v0[1]+v1[1])+(v2[1]+v3[1]))+((v4[1]+v5[1])+(v6[1]+v7[1]));
}

static double median(std::vector<double> v) { std::sort(v.begin(),v.end()); return v[v.size()/2]; }
int main() {
    constexpr double pi=3.141592653589793238462643383279502884;
    for(int T : {1024,2048,4096}) {
        std::vector<double> hl(T),hr(T),c(T);
        for(int i=0;i<T;++i){hl[i]=std::sin(0.017*i)+0.1*std::cos(0.071*i);hr[i]=std::cos(0.013*i)-0.08*std::sin(0.037*i);c[i]=std::sin(2*pi*(i+0.5)/T)*0.0001;}
        double rl=dot8_reference(hl.data(),c.data(),T),rr=dot8_reference(hr.data(),c.data(),T),sl=0,sr=0;
        dot8_stereo_sse2(hl.data(),hr.data(),c.data(),T,sl,sr);
        if(std::memcmp(&rl,&sl,sizeof(double))||std::memcmp(&rr,&sr,sizeof(double))) {
            std::fprintf(stderr,"FAIL bit-exact mismatch T=%d ref=(%.17g,%.17g) sse=(%.17g,%.17g)\n",T,rl,rr,sl,sr);return 1;
        }
        const int iterations=10000;
        std::vector<double> ref_times,sse_times;
        volatile double sink=0;
        for(int trial=0;trial<7;++trial) {
            auto begin=std::chrono::steady_clock::now();
            for(int i=0;i<iterations;++i){sink+=dot8_reference(hl.data(),c.data(),T);sink+=dot8_reference(hr.data(),c.data(),T);}
            auto end=std::chrono::steady_clock::now();ref_times.push_back(std::chrono::duration<double>(end-begin).count());
            begin=std::chrono::steady_clock::now();
            for(int i=0;i<iterations;++i){dot8_stereo_sse2(hl.data(),hr.data(),c.data(),T,sl,sr);sink+=sl+sr;}
            end=std::chrono::steady_clock::now();sse_times.push_back(std::chrono::duration<double>(end-begin).count());
        }
        const double ref=median(ref_times),sse=median(sse_times);
        std::printf("T=%d bit-exact PASS reference=%.3f ms stereo_sse2=%.3f ms speedup=%.3fx\n",T,ref*1000,sse*1000,ref/sse);
        (void)sink;
    }
    return 0;
}
