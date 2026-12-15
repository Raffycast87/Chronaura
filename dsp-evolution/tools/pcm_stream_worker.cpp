// Continuous block-oriented PCM worker for Sandbox/pipe integration.
// Protocol: stdin = repeated [uint32_le frame_count][frame_count * 2 float64_le]
// stereo samples], frame_count 1..256; clean EOF at a packet boundary terminates.
// stdout = continuous little-endian signed PCM32 interleaved stereo.
// This is a streaming DSP worker, not a hardware/realtime audio callback.
#include "dsp.hpp"
#include <array>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <iostream>
#include <limits>
#include <string>
#include <vector>

namespace {
uint32_t read_u32_le(const unsigned char* p) {
    return uint32_t(p[0])|(uint32_t(p[1])<<8U)|(uint32_t(p[2])<<16U)|(uint32_t(p[3])<<24U);
}
uint64_t read_u64_le(const unsigned char* p) {
    uint64_t v=0; for(unsigned i=0;i<8;++i) v|=uint64_t(p[i])<<(8U*i); return v;
}
void write_i32_le(std::ostream& out, int32_t value) {
    const uint32_t v=static_cast<uint32_t>(value);
    const char b[4]={char(v),char(v>>8U),char(v>>16U),char(v>>24U)};
    out.write(b,4);
}
bool parse_dither(const std::string& s, ca::PcmDitherMode& mode) {
    if(s=="off") mode=ca::PcmDitherMode::Off;
    else if(s=="tpdf") mode=ca::PcmDitherMode::Tpdf;
    else if(s=="hp_tpdf") mode=ca::PcmDitherMode::HpTpdf;
    else if(s=="tpdf_ns1") mode=ca::PcmDitherMode::TpdfNs1;
    else if(s=="tpdf_ns2") mode=ca::PcmDitherMode::TpdfNs2;
    else return false;
    return true;
}
}

int main(int argc,char** argv) {
    if(argc!=6) {
        std::cerr<<"usage: chronaura_pcm_stream_worker filter.caf eq gain_db bits dither\n";
        return 2;
    }
    const std::string caf=argv[1], eq=argv[2], dither=argv[5];
    double gain=0.0; int bits=0;
    try { gain=std::stod(argv[3]); bits=std::stoi(argv[4]); }
    catch(...) { std::cerr<<"gain/bits non validi\n"; return 2; }
    if(!std::isfinite(gain)||gain < -60.0||gain>0.0||(bits!=16&&bits!=24&&bits!=32)) {
        std::cerr<<"gain/bits fuori range\n"; return 2;
    }
    ca::PcmDitherMode dm;
    if(!parse_dither(dither,dm)){std::cerr<<"modalita' dither sconosciuta\n";return 2;}
    ca::Filter filter; std::string err;
    if(!filter.load(caf,err)){std::cerr<<"CAF: "<<err<<"\n";return 1;}
    ca::DspParams p; p.bits=bits; p.drift=false; p.eq=eq; p.eq_auto_headroom=false;
    p.eq_warm_when_bypassed=false; p.gain_db=gain; p.fade_ms=0.1; p.seed=0x4348524F4E415552ULL;
    p.dither=dm!=ca::PcmDitherMode::Off; p.dither_mode=dm;
    ca::Dsp dsp; if(!dsp.init(filter,p,err)){std::cerr<<"DSP init: "<<err<<"\n";return 1;}
    dsp.force_gain(1.0);
    std::array<double,ca::Dsp::B_MAX*2> input{};
    std::array<int32_t,ca::Dsp::B_MAX*64*2+128> output{};
    std::array<unsigned char,ca::Dsp::B_MAX*2*8> raw{};
    unsigned char packet_header[4]{};
    uint64_t total_in=0,total_out=0;
    for(;;) {
        std::cin.read(reinterpret_cast<char*>(packet_header),4);
        const std::streamsize header_bytes=std::cin.gcount();
        if(header_bytes==0 && std::cin.eof()) break;
        if(header_bytes!=4) {std::cerr<<"input packet header troncato\n";return 1;}
        const uint32_t frames_u=read_u32_le(packet_header);
        if(frames_u==0||frames_u>uint32_t(ca::Dsp::B_MAX)) {std::cerr<<"packet frame_count fuori range 1..256\n";return 1;}
        const int frames=static_cast<int>(frames_u);
        const std::streamsize expected=std::streamsize(frames)*16;
        std::cin.read(reinterpret_cast<char*>(raw.data()),expected);
        if(std::cin.gcount()!=expected) {std::cerr<<"input packet PCM troncato\n";return 1;}
        for(int i=0;i<frames*2;++i) {
            const uint64_t bits64=read_u64_le(raw.data()+size_t(i)*8U);
            std::memcpy(&input[size_t(i)],&bits64,sizeof(bits64));
            if(!std::isfinite(input[size_t(i)])||input[size_t(i)] < -1.0||input[size_t(i)] >= 1.0) {
                std::cerr<<"input sample fuori range normalizzato\n";return 1;
            }
        }
        const int produced=dsp.process_normalized(input.data(),frames,output.data());
        if(produced<=0){std::cerr<<"DSP block processing failed\n";return 1;}
        for(int i=0;i<produced*2;++i) write_i32_le(std::cout,output[size_t(i)]);
        if(!std::cout){std::cerr<<"output stream write failed\n";return 1;}
        total_in+=uint64_t(frames); total_out+=uint64_t(produced);
    }
    input.fill(0.0);
    uint64_t tail=uint64_t(filter.T);
    while(tail) {
        const int n=static_cast<int>(std::min<uint64_t>(tail,ca::Dsp::B_MAX));
        const int produced=dsp.process_normalized(input.data(),n,output.data());
        if(produced<=0){std::cerr<<"DSP FIR tail flush failed\n";return 1;}
        for(int i=0;i<produced*2;++i) write_i32_le(std::cout,output[size_t(i)]);
        if(!std::cout){std::cerr<<"output stream write failed\n";return 1;}
        total_out+=uint64_t(produced); tail-=uint64_t(n);
    }
    std::cout.flush();
    std::cerr<<"{\"status\":\"PASS\",\"input_frames\":"<<total_in
             <<",\"output_frames\":"<<total_out<<",\"tail_frames_in\":"<<filter.T
             <<",\"mode\":\"continuous_pcm_blocks\"}\n";
    return 0;
}
