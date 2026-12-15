#include "../src/runtime_profile_verifier.hpp"
#include "../src/dsp.hpp"
#include <iostream>

int main(int argc,char** argv) {
    if(argc!=4) { std::cerr<<"usage: verify <artifact.caf> <public-key.pem> <target-fingerprint>\n"; return 2; }
    std::string error;
    std::vector<unsigned char> verified_bytes;
    if(!ca::security::verify_runtime_filter(argv[1],argv[2],argv[3],error,&verified_bytes)) {
        std::cerr<<"REJECT: "<<error<<"\n"; return 1;
    }
    ca::Filter filter;
    if(!filter.load_bytes(verified_bytes,argv[1],error)) {
        std::cerr<<"REJECT: verified bytes failed CAF parser: "<<error<<"\n"; return 1;
    }
    std::cout<<"PASS: signature, hash and target verified; same immutable bytes accepted by CAF parser\n";
    return 0;
}
