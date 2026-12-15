#include <emmintrin.h>
#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <iomanip>
#include <iostream>
#include <vector>

#if defined(__GNUC__)
__attribute__((noinline, optimize("no-tree-vectorize")))
#endif
double scalar_dot8(const double* h, const double* c, int taps) {
    double a0=0,a1=0,a2=0,a3=0,a4=0,a5=0,a6=0,a7=0;
    for (int t=0;t<taps;t+=8) {
        a0+=h[t]*c[t]; a1+=h[t+1]*c[t+1]; a2+=h[t+2]*c[t+2]; a3+=h[t+3]*c[t+3];
        a4+=h[t+4]*c[t+4]; a5+=h[t+5]*c[t+5]; a6+=h[t+6]*c[t+6]; a7+=h[t+7]*c[t+7];
    }
    return ((a0+a1)+(a2+a3))+((a4+a5)+(a6+a7));
}

__attribute__((noinline))
double sse2_dot8(const double* h, const double* c, int taps) {
    __m128d a01=_mm_setzero_pd(),a23=_mm_setzero_pd(),a45=_mm_setzero_pd(),a67=_mm_setzero_pd();
    for (int t=0;t<taps;t+=8) {
        a01=_mm_add_pd(a01,_mm_mul_pd(_mm_loadu_pd(h+t),_mm_loadu_pd(c+t)));
        a23=_mm_add_pd(a23,_mm_mul_pd(_mm_loadu_pd(h+t+2),_mm_loadu_pd(c+t+2)));
        a45=_mm_add_pd(a45,_mm_mul_pd(_mm_loadu_pd(h+t+4),_mm_loadu_pd(c+t+4)));
        a67=_mm_add_pd(a67,_mm_mul_pd(_mm_loadu_pd(h+t+6),_mm_loadu_pd(c+t+6)));
    }
    alignas(16) double v01[2],v23[2],v45[2],v67[2];
    _mm_store_pd(v01,a01);_mm_store_pd(v23,a23);_mm_store_pd(v45,a45);_mm_store_pd(v67,a67);
    return ((v01[0]+v01[1])+(v23[0]+v23[1]))+((v45[0]+v45[1])+(v67[0]+v67[1]));
}

volatile double sink=0.0;
int main(int argc,char**argv) {
    const int iterations=argc>1?std::max(1000,std::atoi(argv[1])):300000;
    for (int taps : {128,512}) {
        std::vector<double> h(256U*static_cast<unsigned>(taps)),c(h.size());
        for (std::size_t i=0;i<h.size();++i) {h[i]=std::sin(double(i)*0.17);c[i]=std::cos(double(i)*0.13);}
        std::vector<double> scalar_ms,sse2_ms;
        for (int repeat=0;repeat<7;++repeat) {
            auto run=[&](auto fn) {
                const auto start=std::chrono::steady_clock::now(); double sum=0.0;
                for (int i=0;i<iterations;++i) {
                    const std::size_t offset=static_cast<std::size_t>(i%256)*static_cast<std::size_t>(taps);
                    sum+=fn(h.data()+offset,c.data()+offset,taps);
                }
                sink=sum;
                return std::chrono::duration<double,std::milli>(std::chrono::steady_clock::now()-start).count();
            };
            scalar_ms.push_back(run(scalar_dot8)); sse2_ms.push_back(run(sse2_dot8));
        }
        for (int i=0;i<256;++i) {
            const double a=scalar_dot8(h.data()+static_cast<std::size_t>(i)*taps,c.data()+static_cast<std::size_t>(i)*taps,taps);
            const double b=sse2_dot8(h.data()+static_cast<std::size_t>(i)*taps,c.data()+static_cast<std::size_t>(i)*taps,taps);
            if (a!=b) {std::cerr<<"scalar/SSE2 mismatch at taps="<<taps<<" row="<<i<<"\n";return 2;}
        }
        std::sort(scalar_ms.begin(),scalar_ms.end());std::sort(sse2_ms.begin(),sse2_ms.end());
        const double scalar=scalar_ms[3],vector=sse2_ms[3];
        std::cout<<std::fixed<<std::setprecision(6)<<"taps="<<taps<<" iterations="<<iterations
                 <<" scalar_median_ms="<<scalar<<" sse2_median_ms="<<vector
                 <<" speedup="<<(scalar/vector)<<" bit_exact=true\n";
    }
    return 0;
}
