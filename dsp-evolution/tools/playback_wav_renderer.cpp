// ChronAura offline playback renderer: WAV PCM16 stereo -> real C++ DSP -> WAV PCM32 stereo.
// This is a file-playback/Sandbox path; it does not open audio devices or claim native playback support.
#include "dsp.hpp"
#include "dsd_stream.hpp"
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <cstdio>
#include <condition_variable>
#include <mutex>
#include <thread>
#include <fstream>
#include <iostream>
#include <limits>
#include <string>
#include <vector>

namespace {
uint16_t u16(const unsigned char* p){return uint16_t(p[0])|uint16_t(p[1])<<8;}
uint32_t u32(const unsigned char* p){return uint32_t(p[0])|uint32_t(p[1])<<8|uint32_t(p[2])<<16|uint32_t(p[3])<<24;}
void put16(std::ostream& o,uint16_t v){char b[2]={char(v),char(v>>8)};o.write(b,2);}
void put32(std::ostream& o,uint32_t v){char b[4]={char(v),char(v>>8),char(v>>16),char(v>>24)};o.write(b,4);}
struct WavInfo { uint32_t rate=0, data_bytes=0; uint16_t channels=0,bits=0,format=0,align=0; std::streamoff data_pos=0; };
bool read_wav_header(std::ifstream& in,WavInfo& w,std::string& err){
 unsigned char h[12]{}; if(!in.read(reinterpret_cast<char*>(h),12)||std::memcmp(h,"RIFF",4)||std::memcmp(h+8,"WAVE",4)){err="input non è un WAV RIFF valido";return false;}
 bool fmt=false,data=false; in.seekg(0,std::ios::end); const auto end_pos=in.tellg(); in.clear(); in.seekg(12,std::ios::beg);
 while(in && !(fmt&&data)){unsigned char ch[8]{};if(!in.read(reinterpret_cast<char*>(ch),8))break;uint32_t n=u32(ch+4);auto pos=in.tellg();
  if(!std::memcmp(ch,"fmt ",4)){
   if(n<16||n>4096){err="chunk fmt WAV non valido";return false;}
   std::vector<unsigned char>b(n);if(!in.read(reinterpret_cast<char*>(b.data()),n)){err="fmt WAV troncato";return false;}
   w.format=u16(b.data());w.channels=u16(b.data()+2);w.rate=u32(b.data()+4);w.align=u16(b.data()+12);w.bits=u16(b.data()+14);
   if(w.format==0xFFFEU){
    static constexpr unsigned char pcm_guid[16]={1,0,0,0,0,0,16,0,128,0,0,170,0,56,155,113};
    if(n<40||u16(b.data()+16)<22||u16(b.data()+18)!=w.bits||
       (u32(b.data()+20)!=0U&&u32(b.data()+20)!=3U)||std::memcmp(b.data()+24,pcm_guid,16)!=0){
     err="WAV extensible non PCM stereo supportato";return false;
    }
    w.format=1;
   }
   fmt=true;
  }
  else if(!std::memcmp(ch,"data",4)){w.data_bytes=n;w.data_pos=pos;in.seekg(n,std::ios::cur);data=true;}
  else in.seekg(n,std::ios::cur);
  if(n&1U)in.seekg(1,std::ios::cur);
  if(in.tellg()<0||in.tellg()>end_pos){err="chunk WAV oltre la fine del file";return false;}
 }
 if(!fmt||!data){err="chunk fmt/data mancante";return false;}
 const uint16_t expected_align = static_cast<uint16_t>(w.channels * (w.bits / 8U));
 if(w.format!=1||w.channels!=2||(w.bits!=16&&w.bits!=24&&w.bits!=32)||w.align!=expected_align||w.rate<8000||w.rate>192000){err="formato supportato: WAV PCM16/24/32 stereo, 8–192 kHz";return false;}
 if(w.data_bytes==0){err="WAV senza frame audio";return false;}
 if(w.data_bytes%w.align){err="dimensione data WAV non allineata a frame stereo";return false;}
 in.clear();in.seekg(w.data_pos);return bool(in);
}
void write_header(std::ofstream& o,uint32_t rate,uint32_t bytes){o.write("RIFF",4);put32(o,36U+bytes);o.write("WAVEfmt ",8);put32(o,16);put16(o,1);put16(o,2);put32(o,rate);put32(o,rate*8U);put16(o,8);put16(o,32);o.write("data",4);put32(o,bytes);}
struct OutputCleanup {
 const std::string& path; bool keep=false;
 ~OutputCleanup(){if(!keep)std::remove(path.c_str());}
};

class PcmPrefetchReader {
public:
 static constexpr std::size_t CAPACITY=32768, CHUNK=1024;
 PcmPrefetchReader(std::ifstream& stream,uint64_t frames,uint16_t bits):stream_(stream),remaining_(frames),bits_(bits),bytes_per_sample_(bits/8U),ring_(CAPACITY*2U,0.0){worker_=std::thread(&PcmPrefetchReader::run,this);}
 PcmPrefetchReader(const PcmPrefetchReader&)=delete;PcmPrefetchReader& operator=(const PcmPrefetchReader&)=delete;
 ~PcmPrefetchReader(){
  {std::lock_guard<std::mutex>lk(m_);cancel_=true;}
  cv_space_.notify_all();cv_data_.notify_all();join();
 }
 bool wait_prefill(std::size_t target){std::unique_lock<std::mutex>lk(m_);cv_data_.wait(lk,[&]{return count_>=target||done_||cancel_;});prefill_frames_=count_;return count_>0||done_;}
 std::size_t read(double*dst,std::size_t max_frames){std::unique_lock<std::mutex>lk(m_);if(count_==0&&!done_)++consumer_waits_;cv_data_.wait(lk,[&]{return count_>0||done_||cancel_;});const std::size_t n=std::min(count_,max_frames);for(std::size_t i=0;i<n;++i){const std::size_t at=((head_+i)%CAPACITY)*2U;dst[2U*i]=ring_[at];dst[2U*i+1U]=ring_[at+1U];}head_=(head_+n)%CAPACITY;count_-=n;cv_space_.notify_one();return n;}
 void join(){if(worker_.joinable())worker_.join();}
 std::string error(){std::lock_guard<std::mutex>lk(m_);return error_;}
 std::size_t high_watermark()const{std::lock_guard<std::mutex>lk(m_);return high_watermark_;}
 std::size_t consumer_waits()const{std::lock_guard<std::mutex>lk(m_);return consumer_waits_;}
 std::size_t prefill_frames()const{std::lock_guard<std::mutex>lk(m_);return prefill_frames_;}
 static constexpr std::size_t capacity_frames()noexcept{return CAPACITY;}
private:
 static double decode_sample(const unsigned char* p,uint16_t bits){
  if(bits==16){int32_t v=int32_t(u16(p));if(v&0x8000)v-=0x10000;return double(v)/32768.0;}
  if(bits==24){int32_t v=int32_t(p[0])|(int32_t(p[1])<<8)|(int32_t(p[2])<<16);if(v&0x00800000)v-=0x01000000;return double(v)/8388608.0;}
  const uint32_t raw=u32(p);const int64_t v=(raw&0x80000000U)?(int64_t(raw)-0x100000000LL):int64_t(raw);return double(v)/2147483648.0;
 }
 void run(){std::array<unsigned char,CHUNK*8U> temp{};while(remaining_){const std::size_t n=std::size_t(std::min<uint64_t>(remaining_,CHUNK));const std::size_t frame_bytes=bytes_per_sample_*2U;const auto bytes=std::streamsize(n*frame_bytes);if(!stream_.read(reinterpret_cast<char*>(temp.data()),bytes)){std::lock_guard<std::mutex>lk(m_);error_="lettura WAV incompleta nel thread prefetch";done_=true;cv_data_.notify_all();return;}std::unique_lock<std::mutex>lk(m_);cv_space_.wait(lk,[&]{return cancel_||CAPACITY-count_>=n;});if(cancel_){done_=true;lk.unlock();cv_data_.notify_all();return;}for(std::size_t i=0;i<n;++i){const std::size_t at=((tail_+i)%CAPACITY)*2U;ring_[at]=decode_sample(temp.data()+i*frame_bytes,bits_);ring_[at+1U]=decode_sample(temp.data()+i*frame_bytes+bytes_per_sample_,bits_);}tail_=(tail_+n)%CAPACITY;count_+=n;high_watermark_=std::max(high_watermark_,count_);remaining_-=n;lk.unlock();cv_data_.notify_one();}std::lock_guard<std::mutex>lk(m_);done_=true;cv_data_.notify_all();}
 std::ifstream&stream_;uint64_t remaining_;uint16_t bits_;std::size_t bytes_per_sample_;std::vector<double>ring_;std::thread worker_;mutable std::mutex m_;std::condition_variable cv_data_,cv_space_;std::size_t head_=0,tail_=0,count_=0,high_watermark_=0,consumer_waits_=0,prefill_frames_=0;bool done_=false,cancel_=false;std::string error_;
};
}

int main(int argc,char**argv){
 if(argc<4){std::cerr<<"usage: chronaura_wav_renderer input.wav output.wav filter.caf [eq=off|amir] [gain_db=-6] [bits=24] [dither=tpdf|off|hp_tpdf|tpdf_ns1|tpdf_ns2] [mode=pcm|dop256] [profile=ca.ref.05]\n";return 2;}
 const std::string inpath=argv[1],outpath=argv[2],cafpath=argv[3],eq=argc>4?argv[4]:"off";double gain=argc>5?std::stod(argv[5]):-6.0;int bits=argc>6?std::stoi(argv[6]):24;std::string dm=argc>7?argv[7]:"tpdf";std::string output_mode=argc>8?argv[8]:"pcm";std::string dsd_profile=argc>9?argv[9]:"ca.ref.05";
 if(output_mode!="pcm"&&output_mode!="dop256"){std::cerr<<"mode deve essere pcm oppure dop256\n";return 2;}
 if(!std::isfinite(gain)||gain < -60||gain>0||(bits!=16&&bits!=24&&bits!=32)){std::cerr<<"gain/bits fuori range\n";return 2;}
 std::ifstream input(inpath,std::ios::binary);if(!input){std::cerr<<"impossibile aprire input WAV\n";return 1;}WavInfo wi;std::string err;if(!read_wav_header(input,wi,err)){std::cerr<<err<<"\n";return 1;}
 ca::Filter filter;if(!filter.load(cafpath,err)){std::cerr<<"CAF: "<<err<<"\n";return 1;}if(filter.fs_in!=int(wi.rate)){std::cerr<<"sample rate WAV/CAF non corrispondente\n";return 1;}
 ca::PcmDitherMode mode=ca::PcmDitherMode::Tpdf;
 if(dm=="off")mode=ca::PcmDitherMode::Off;else if(dm=="tpdf")mode=ca::PcmDitherMode::Tpdf;else if(dm=="hp_tpdf")mode=ca::PcmDitherMode::HpTpdf;else if(dm=="tpdf_ns1")mode=ca::PcmDitherMode::TpdfNs1;else if(dm=="tpdf_ns2")mode=ca::PcmDitherMode::TpdfNs2;else{std::cerr<<"modalità dither sconosciuta\n";return 2;}
 // File playback can be pre-scanned: measure the actual oversampled C++ DSP peak
 // (FIR + EQ, before gain/quantization), then choose track-specific gain to leave 1 dBFS.
 ca::DspParams scanp;scanp.bits=bits;scanp.drift=false;scanp.eq=eq;scanp.eq_auto_headroom=false;scanp.eq_warm_when_bypassed=false;scanp.gain_db=0.0;scanp.fade_ms=0.1;scanp.seed=0x4348524F4E415552ULL;scanp.dither=false;scanp.dither_mode=ca::PcmDitherMode::Off;
 ca::Dsp scanner;if(!scanner.init(filter,scanp,err)){std::cerr<<"DSP scan init: "<<err<<"\n";return 1;}scanner.force_gain(1.0);
 std::array<double,ca::Dsp::B_MAX*2> in{};std::array<double,ca::Dsp::B_MAX*64*2+128> scanout{};
 double scan_peak=0;uint64_t scan_remaining=wi.data_bytes/wi.align;input.clear();input.seekg(wi.data_pos);
 PcmPrefetchReader scan_reader(input,scan_remaining,wi.bits);const std::size_t scan_prefill=std::size_t(std::min<uint64_t>(4096U,scan_remaining));if(!scan_reader.wait_prefill(scan_prefill)){std::cerr<<"prefetch scansione non ha prodotto dati\n";return 1;}
 auto scan_block=[&](int n)->bool{int m=scanner.process_normalized(in.data(),n,scanout.data());if(m<=0)return false;for(int i=0;i<m*2;++i){if(!std::isfinite(scanout[size_t(i)]))return false;scan_peak=std::max(scan_peak,std::fabs(scanout[size_t(i)]));}return true;};
 while(scan_remaining){const std::size_t n=scan_reader.read(in.data(),ca::Dsp::B_MAX);if(n==0||!scan_block(int(n))){std::cerr<<"errore nella scansione preventiva del WAV\n";return 1;}scan_remaining-=uint64_t(n);}
 scan_reader.join();if(!scan_reader.error().empty()){std::cerr<<scan_reader.error()<<"\n";return 1;}
 std::fill(in.begin(),in.end(),0.0);uint64_t scan_tail=uint64_t(filter.T);while(scan_tail){int n=int(std::min<uint64_t>(scan_tail,ca::Dsp::B_MAX));if(!scan_block(n)){std::cerr<<"errore nel flush della scansione WAV\n";return 1;}scan_tail-=uint64_t(n);}
 const double gain_limit_db=scan_peak>0.0 ? -1.0-20.0*std::log10(scan_peak) : 0.0;
 const double applied_gain_db=std::min(gain,gain_limit_db);
 ca::DspParams p=scanp;p.gain_db=applied_gain_db;p.dither=mode!=ca::PcmDitherMode::Off;p.dither_mode=mode;
 ca::Dsp dsp;if(!dsp.init(filter,p,err)){std::cerr<<"DSP init: "<<err<<"\n";return 1;}dsp.force_gain(1.0);
 const uint64_t source_frames=uint64_t(wi.data_bytes/wi.align);const uint64_t out_frames=(source_frames+uint64_t(filter.T))*uint64_t(filter.L);
 const uint64_t out_bytes=output_mode=="pcm"?out_frames*8U:(source_frames+uint64_t(filter.T))*128U;
 if(output_mode=="pcm"&&out_bytes>0xFFFFFFFFULL-36U){std::cerr<<"output oltre limite WAV RIFF 32-bit; usare RF64 in una futura versione\n";return 1;}
 if(output_mode=="dop256"&&filter.L!=8&&filter.L!=16){std::cerr<<"DoP256 supporta CAF x8 o x16\n";return 1;}
 OutputCleanup output_cleanup{outpath};
 std::ofstream output(outpath,std::ios::binary|std::ios::trunc);if(!output){std::cerr<<"impossibile creare output\n";return 1;}
 if(output_mode=="pcm")write_header(output,uint32_t(wi.rate*filter.L),uint32_t(out_bytes));
 std::array<int32_t,ca::Dsp::B_MAX*64*2+128> out{};std::array<double,ca::Dsp::B_MAX*64*2+128> out_double{};
 ca::Dsd256DoPStreamEncoder dop(wi.rate*unsigned(filter.L),dsd_profile);if(output_mode=="dop256"&&!dop.valid()){std::cerr<<"profilo DSD o frequenza non valida\n";return 1;}
 std::vector<uint8_t> packed;packed.reserve(std::size_t(ca::Dsp::B_MAX*filter.L)*(filter.L==8?16U:8U)+16U);
 uint64_t input_frames=0,output_frames_written=0;double peak=0,sumsq=0;uint64_t samples=0,clips_before=dsp.clips();input.clear();input.seekg(wi.data_pos);
 auto process=[&](int n)->bool{int m=0;if(output_mode=="pcm"){m=dsp.process_normalized(in.data(),n,out.data());if(m<=0)return false;for(int i=0;i<m*2;++i){const int32_t v=out[size_t(i)];peak=std::max(peak,std::fabs(double(v)/2147483648.0));const double x=double(v)/2147483648.0;sumsq+=x*x;++samples;}output.write(reinterpret_cast<const char*>(out.data()),std::streamsize(size_t(m)*8U));}
 else{m=dsp.process_normalized(in.data(),n,out_double.data());if(m<=0)return false;for(int i=0;i<m*2;++i){const double x=out_double[size_t(i)];if(!std::isfinite(x))return false;peak=std::max(peak,std::fabs(x));sumsq+=x*x;++samples;}err.clear();if(!dop.process_block(out_double.data(),size_t(m),packed,err)){std::cerr<<"DSD: "<<err<<"\n";return false;}output.write(reinterpret_cast<const char*>(packed.data()),std::streamsize(packed.size()));}
 output_frames_written+=output_mode=="pcm"?uint64_t(m):uint64_t(packed.size()/8U);return bool(output);};
 PcmPrefetchReader prefetch(input,source_frames,wi.bits);const std::size_t prefill_target=std::size_t(std::min<uint64_t>(4096U,source_frames));if(!prefetch.wait_prefill(prefill_target)){std::cerr<<"prefetch non ha prodotto dati\n";return 1;}
 while(input_frames<source_frames){const std::size_t n=prefetch.read(in.data(),ca::Dsp::B_MAX);if(n==0)break;if(!process(int(n))){std::cerr<<"errore nel processamento DSP o nella scrittura\n";return 1;}input_frames+=uint64_t(n);}
 prefetch.join();if(!prefetch.error().empty()){std::cerr<<prefetch.error()<<"\n";return 1;}
 // Flush FIR causal tail with T zero input frames, preserving the complete finite response.
 std::fill(in.begin(),in.end(),0.0);uint64_t tail=uint64_t(filter.T);while(tail){int n=int(std::min<uint64_t>(tail,ca::Dsp::B_MAX));if(!process(n)){std::cerr<<"errore nel flush FIR\n";return 1;}tail-=uint64_t(n);}
 output.flush();if(!output){std::cerr<<"errore flush output WAV\n";output.close();return 1;}
 // The pre-scan is a track-specific finite-signal estimate. Enforce it again
 // against the actual second-pass output so drift, nondeterminism or a future
 // pipeline change cannot silently produce an over-ceiling render.
 constexpr double kPeakCeilingDbfs = -1.0;
 const double peak_ceiling = std::pow(10.0, kPeakCeilingDbfs / 20.0);
 constexpr double kPeakTolerance = 1.0e-6;
 const bool headroom_ok = std::isfinite(peak) && peak <= peak_ceiling + kPeakTolerance;
 if (!headroom_ok) {
     std::cerr << "post-condizione headroom fallita: peak_fs=" << peak
               << " ceiling_fs=" << peak_ceiling << "\n";
     output.close(); return 1;
 }
 output_cleanup.keep=true;
 const double rms=samples?std::sqrt(sumsq/double(samples)):0;std::cout<<"{\"input_frames\":"<<input_frames<<",\"output_frames\":"<<output_frames_written<<",\"input_rate\":"<<wi.rate<<",\"input_bits\":"<<wi.bits<<",\"output_rate\":"<<(output_mode=="pcm"?wi.rate*filter.L:705600U)<<",\"output_format\":\""<<(output_mode=="pcm"?"PCM32_WAV":"DoP256_RAW_S32LE")<<"\",\"caf\":\""<<filter.name<<"\",\"mode\":\""<<output_mode<<"\",\"dsd_profile\":\""<<dsd_profile<<"\",\"eq\":\""<<eq<<"\",\"gain_db_requested\":"<<gain<<",\"gain_db_applied\":"<<applied_gain_db<<",\"prescan_peak_fs\":"<<scan_peak<<",\"target_peak_dbfs\":-1.0,\"postcondition_peak_limit_fs\":"<<peak_ceiling<<",\"headroom_postcondition\":\"PASS\",\"bits\":"<<bits<<",\"dither\":\""<<dm<<"\",\"peak_fs\":"<<peak<<",\"rms_fs\":"<<rms<<",\"clips\":"<<(dsp.clips()-clips_before)<<",\"dsd_max_state\":"<<dop.max_state()<<",\"dsd_max_v\":"<<dop.max_v()<<",\"tail_frames_in\":"<<filter.T<<",\"prefetch_capacity_frames\":"<<PcmPrefetchReader::capacity_frames()<<",\"prefetch_high_watermark_frames\":"<<prefetch.high_watermark()<<",\"prefetch_consumer_waits\":"<<prefetch.consumer_waits()<<",\"prefetch_initial_fill_frames\":"<<prefetch.prefill_frames()<<",\"status\":\"PASS\"}\n";
 return 0;
}
