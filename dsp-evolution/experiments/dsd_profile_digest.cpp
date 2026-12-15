#include "dsd_modulator_profiles.hpp"
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <string>
#include <vector>
int main(){const char* names[]={"ca.temporal.07","ca.dynamic.05","ca.multistage.32","ca.feedback.05"};constexpr size_t N=200000;std::vector<double> l(N),r(N);for(size_t i=0;i<N;i++){double t=double(i)/11289600.;double a=0.23*std::sin(2*3.141592653589793*997*t)+0.07*std::sin(2*3.141592653589793*19001*t+.3);double b=0.21*std::sin(2*3.141592653589793*1301*t+.71)+0.05*std::sin(2*3.141592653589793*22003*t);l[i]=a;r[i]=b;}for(auto name:names){ca::DsdCandidateStereoModulator m(name);std::vector<uint8_t> bl(N),br(N);std::string e;if(!m.process_block_sequential(l.data(),r.data(),N,bl.data(),br.data(),e)){std::printf("FAIL %s %s\n",name,e.c_str());return 2;}uint64_t h=1469598103934665603ULL;for(size_t i=0;i<N;i++){h^=bl[i];h*=1099511628211ULL;h^=br[i];h*=1099511628211ULL;}std::printf("%s %016llx\n",name,(unsigned long long)h);} }
