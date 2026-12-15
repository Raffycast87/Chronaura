// ChronAura runtime component trust gate.
// Verifies signed, target-qualified CAF approval bundles before a CAF is opened.
// This header is used only on the control/startup path, never in the audio callback.
#pragma once

#include <openssl/evp.h>
#include <openssl/pem.h>
#include <openssl/sha.h>

#include <algorithm>
#include <cerrno>
#include <cstring>
#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <iterator>
#include <map>
#include <set>
#include <sstream>
#include <string>
#include <system_error>
#include <utility>
#include <vector>
#if defined(_MSC_VER)
#include <intrin.h>
#endif
#if defined(_WIN32)
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#else
#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>
#endif

namespace ca::security {
namespace fs = std::filesystem;

struct JsonValue {
    enum class Type { Null, Boolean, Number, String, Array, Object } type = Type::Null;
    bool boolean = false;
    double number = 0.0;
    std::string string;
    std::vector<JsonValue> array;
    std::map<std::string, JsonValue> object;
};

class StrictJsonParser {
public:
    explicit StrictJsonParser(const std::string& source) : source_(source) {}
    bool parse(JsonValue& out, std::string& error) {
        error_.clear(); pos_ = 0;
        if (source_.size() > 1'048'576) return fail(error, "manifest oltre 1 MiB");
        if (!value(out, 0)) return fail(error, error_);
        ws();
        if (pos_ != source_.size()) return fail(error, "dati JSON residui dopo il valore radice");
        return true;
    }
private:
    const std::string& source_;
    size_t pos_ = 0;
    std::string error_;

    static bool fail(std::string& out, const std::string& why) { out = why; return false; }
    void ws() { while (pos_ < source_.size() && (source_[pos_] == ' ' || source_[pos_] == '\n' || source_[pos_] == '\r' || source_[pos_] == '\t')) ++pos_; }
    bool consume(char c) { ws(); if (pos_ < source_.size() && source_[pos_] == c) { ++pos_; return true; } return false; }
    bool error(const char* text) { error_ = text; return false; }
    static void utf8(std::string& out, uint32_t cp) {
        if (cp <= 0x7f) out.push_back(static_cast<char>(cp));
        else if (cp <= 0x7ff) { out.push_back(static_cast<char>(0xc0 | (cp >> 6))); out.push_back(static_cast<char>(0x80 | (cp & 0x3f))); }
        else if (cp <= 0xffff) { out.push_back(static_cast<char>(0xe0 | (cp >> 12))); out.push_back(static_cast<char>(0x80 | ((cp >> 6) & 0x3f))); out.push_back(static_cast<char>(0x80 | (cp & 0x3f))); }
        else { out.push_back(static_cast<char>(0xf0 | (cp >> 18))); out.push_back(static_cast<char>(0x80 | ((cp >> 12) & 0x3f))); out.push_back(static_cast<char>(0x80 | ((cp >> 6) & 0x3f))); out.push_back(static_cast<char>(0x80 | (cp & 0x3f))); }
    }
    bool hex4(uint32_t& value) {
        if (pos_ + 4 > source_.size()) return false;
        value = 0;
        for (int i = 0; i < 4; ++i) {
            const char c = source_[pos_++]; value <<= 4;
            if (c >= '0' && c <= '9') value |= static_cast<uint32_t>(c - '0');
            else if (c >= 'a' && c <= 'f') value |= static_cast<uint32_t>(c - 'a' + 10);
            else if (c >= 'A' && c <= 'F') value |= static_cast<uint32_t>(c - 'A' + 10);
            else return false;
        }
        return true;
    }
    bool string_value(std::string& out) {
        if (pos_ >= source_.size() || source_[pos_++] != '"') return error("stringa JSON attesa");
        out.clear();
        while (pos_ < source_.size()) {
            unsigned char c = static_cast<unsigned char>(source_[pos_++]);
            if (c == '"') return true;
            if (c < 0x20) return error("carattere di controllo nella stringa JSON");
            if (c != '\\') { out.push_back(static_cast<char>(c)); }
            else {
                if (pos_ >= source_.size()) return error("escape JSON incompleto");
                const char e = source_[pos_++];
                switch (e) {
                    case '"': out.push_back('"'); break; case '\\': out.push_back('\\'); break; case '/': out.push_back('/'); break;
                    case 'b': out.push_back('\b'); break; case 'f': out.push_back('\f'); break; case 'n': out.push_back('\n'); break;
                    case 'r': out.push_back('\r'); break; case 't': out.push_back('\t'); break;
                    case 'u': {
                        uint32_t cp = 0; if (!hex4(cp)) return error("escape Unicode non valido");
                        if (cp >= 0xd800 && cp <= 0xdbff) {
                            if (pos_ + 2 > source_.size() || source_[pos_] != '\\' || source_[pos_ + 1] != 'u') return error("surrogate Unicode incompleto");
                            pos_ += 2; uint32_t low = 0; if (!hex4(low) || low < 0xdc00 || low > 0xdfff) return error("surrogate Unicode non valido");
                            cp = 0x10000 + ((cp - 0xd800) << 10) + (low - 0xdc00);
                        } else if (cp >= 0xdc00 && cp <= 0xdfff) return error("surrogate Unicode isolato");
                        utf8(out, cp); break;
                    }
                    default: return error("escape JSON sconosciuto");
                }
            }
            if (out.size() > 262144) return error("stringa JSON troppo lunga");
        }
        return error("stringa JSON non terminata");
    }
    bool value(JsonValue& out, unsigned depth) {
        if (depth > 32) return error("annidamento JSON oltre il limite");
        ws(); if (pos_ >= source_.size()) return error("valore JSON mancante");
        const char c = source_[pos_];
        if (c == '{') return object_value(out, depth + 1);
        if (c == '[') return array_value(out, depth + 1);
        if (c == '"') { out.type = JsonValue::Type::String; return string_value(out.string); }
        if (source_.compare(pos_, 4, "true") == 0) { pos_ += 4; out.type = JsonValue::Type::Boolean; out.boolean = true; return true; }
        if (source_.compare(pos_, 5, "false") == 0) { pos_ += 5; out.type = JsonValue::Type::Boolean; out.boolean = false; return true; }
        if (source_.compare(pos_, 4, "null") == 0) { pos_ += 4; out.type = JsonValue::Type::Null; return true; }
        return number_value(out);
    }
    bool object_value(JsonValue& out, unsigned depth) {
        ++pos_; out.type = JsonValue::Type::Object; out.object.clear(); ws();
        if (consume('}')) return true;
        for (size_t count = 0; count < 100000; ++count) {
            ws(); std::string key; if (!string_value(key)) return false;
            if (out.object.find(key) != out.object.end()) return error("chiave JSON duplicata");
            if (!consume(':')) return error("due punti JSON mancanti");
            JsonValue item; if (!value(item, depth)) return false;
            out.object.emplace(std::move(key), std::move(item));
            if (consume('}')) return true;
            if (!consume(',')) return error("separatore oggetto JSON non valido");
        }
        return error("oggetto JSON oltre il limite");
    }
    bool array_value(JsonValue& out, unsigned depth) {
        ++pos_; out.type = JsonValue::Type::Array; out.array.clear(); ws();
        if (consume(']')) return true;
        for (size_t count = 0; count < 100000; ++count) {
            JsonValue item; if (!value(item, depth)) return false; out.array.push_back(std::move(item));
            if (consume(']')) return true;
            if (!consume(',')) return error("separatore array JSON non valido");
        }
        return error("array JSON oltre il limite");
    }
    bool number_value(JsonValue& out) {
        const size_t start = pos_;
        if (pos_ < source_.size() && source_[pos_] == '-') ++pos_;
        if (pos_ >= source_.size()) return error("numero JSON incompleto");
        if (source_[pos_] == '0') ++pos_;
        else if (source_[pos_] >= '1' && source_[pos_] <= '9') { while (pos_ < source_.size() && source_[pos_] >= '0' && source_[pos_] <= '9') ++pos_; }
        else return error("numero JSON non valido");
        if (pos_ < source_.size() && source_[pos_] == '.') { ++pos_; const size_t d=pos_; while (pos_ < source_.size() && source_[pos_] >= '0' && source_[pos_] <= '9') ++pos_; if (d==pos_) return error("frazione JSON non valida"); }
        if (pos_ < source_.size() && (source_[pos_] == 'e' || source_[pos_] == 'E')) { ++pos_; if (pos_ < source_.size() && (source_[pos_] == '+' || source_[pos_] == '-')) ++pos_; const size_t d=pos_; while (pos_ < source_.size() && source_[pos_] >= '0' && source_[pos_] <= '9') ++pos_; if (d==pos_) return error("esponente JSON non valido"); }
        const std::string token=source_.substr(start,pos_-start); char* end=nullptr; const double n=std::strtod(token.c_str(),&end);
        if (!end || *end || !std::isfinite(n)) return error("numero JSON non finito o non valido");
        out.type=JsonValue::Type::Number; out.number=n; return true;
    }
};

inline const JsonValue* member(const JsonValue& value, const std::string& key) {
    if (value.type != JsonValue::Type::Object) return nullptr;
    const auto it=value.object.find(key); return it==value.object.end()?nullptr:&it->second;
}
inline bool string_member(const JsonValue& value,const std::string& key,std::string& out) {
    const auto* v=member(value,key); if(!v||v->type!=JsonValue::Type::String)return false; out=v->string; return true;
}
inline bool bool_member(const JsonValue& value,const std::string& key,bool& out) {
    const auto* v=member(value,key); if(!v||v->type!=JsonValue::Type::Boolean)return false; out=v->boolean; return true;
}
inline bool uint_member(const JsonValue& value,const std::string& key,uint64_t& out) {
    const auto* v=member(value,key); if(!v||v->type!=JsonValue::Type::Number||v->number<0||v->number>9007199254740991.0||std::floor(v->number)!=v->number)return false;
    out=static_cast<uint64_t>(v->number); return true;
}

inline bool no_symlink_chain(const fs::path& path,std::string& error) {
    std::error_code ec;
    const fs::path absolute=fs::absolute(path,ec).lexically_normal();
    if(ec){error="percorso non risolvibile: "+path.string();return false;}
    fs::path current=absolute.root_path();
    for(const auto& part:absolute.relative_path()) {
        current/=part;
        const auto status=fs::symlink_status(current,ec);
        if(ec){error="componente percorso non accessibile: "+current.string();return false;}
        if(fs::is_symlink(status)){error="symlink nel percorso: "+current.string();return false;}
    }
    return true;
}

inline bool read_regular(const fs::path& path,size_t maximum,std::vector<unsigned char>& bytes,std::string& error) {
    if(!no_symlink_chain(path,error))return false;
#if defined(_WIN32)
    HANDLE handle=CreateFileW(path.wstring().c_str(),GENERIC_READ,FILE_SHARE_READ,nullptr,OPEN_EXISTING,
                              FILE_FLAG_OPEN_REPARSE_POINT|FILE_FLAG_SEQUENTIAL_SCAN,nullptr);
    if(handle==INVALID_HANDLE_VALUE){error="impossibile aprire in modo sicuro: "+path.string();return false;}
    BY_HANDLE_FILE_INFORMATION before{};
    if(!GetFileInformationByHandle(handle,&before) || (before.dwFileAttributes&(FILE_ATTRIBUTE_REPARSE_POINT|FILE_ATTRIBUTE_DIRECTORY))!=0) {
        CloseHandle(handle);error="file non regolare o reparse point: "+path.string();return false;
    }
    const uint64_t size=(static_cast<uint64_t>(before.nFileSizeHigh)<<32)|before.nFileSizeLow;
    if(size>maximum){CloseHandle(handle);error="file oltre il limite: "+path.string();return false;}
    bytes.resize(static_cast<size_t>(size));
    size_t offset=0;
    while(offset<bytes.size()) {
        DWORD requested=static_cast<DWORD>(std::min<size_t>(bytes.size()-offset,1u<<20)); DWORD got=0;
        if(!ReadFile(handle,bytes.data()+offset,requested,&got,nullptr)||got==0){CloseHandle(handle);error="lettura incompleta: "+path.string();return false;}
        offset+=got;
    }
    BY_HANDLE_FILE_INFORMATION after{}; const bool stable=GetFileInformationByHandle(handle,&after) &&
        before.dwVolumeSerialNumber==after.dwVolumeSerialNumber && before.nFileIndexHigh==after.nFileIndexHigh &&
        before.nFileIndexLow==after.nFileIndexLow && before.nFileSizeHigh==after.nFileSizeHigh &&
        before.nFileSizeLow==after.nFileSizeLow && CompareFileTime(&before.ftLastWriteTime,&after.ftLastWriteTime)==0;
    CloseHandle(handle);
    if(!stable){error="file modificato durante la lettura: "+path.string();return false;}
    return true;
#else
    int flags=O_RDONLY;
#ifdef O_CLOEXEC
    flags|=O_CLOEXEC;
#endif
#ifdef O_NOFOLLOW
    flags|=O_NOFOLLOW;
#endif
    const int fd=::open(path.c_str(),flags);
    if(fd<0){error="impossibile aprire senza seguire symlink: "+path.string();return false;}
    struct stat before{};
    if(::fstat(fd,&before)!=0||!S_ISREG(before.st_mode)||before.st_size<0||static_cast<uint64_t>(before.st_size)>maximum){
        ::close(fd);error="file non regolare o oltre il limite: "+path.string();return false;
    }
    bytes.resize(static_cast<size_t>(before.st_size)); size_t offset=0;
    while(offset<bytes.size()) {
        const ssize_t got=::read(fd,bytes.data()+offset,bytes.size()-offset);
        if(got<0&&errno==EINTR)continue;
        if(got<=0){::close(fd);error="lettura incompleta: "+path.string();return false;}
        offset+=static_cast<size_t>(got);
    }
    struct stat after{};
    const bool stable=::fstat(fd,&after)==0 && before.st_dev==after.st_dev && before.st_ino==after.st_ino &&
        before.st_size==after.st_size && before.st_mtime==after.st_mtime && before.st_ctime==after.st_ctime;
    ::close(fd);
    if(!stable){error="file modificato durante la lettura: "+path.string();return false;}
    return true;
#endif
}
inline std::string hex(const unsigned char* data,size_t size) {
    static const char digits[]="0123456789abcdef"; std::string out; out.reserve(size*2);
    for(size_t i=0;i<size;++i){out.push_back(digits[data[i]>>4]);out.push_back(digits[data[i]&15]);} return out;
}
inline bool digest_hex(const std::vector<unsigned char>& bytes,std::string& out) {
    unsigned char digest[EVP_MAX_MD_SIZE]; unsigned int n=0;
    if(EVP_Digest(bytes.data(),bytes.size(),digest,&n,EVP_sha256(),nullptr)!=1||n!=32)return false;
    out=hex(digest,n); return true;
}
inline std::string trim(std::string s) {
    while(!s.empty()&&(s.back()=='\n'||s.back()=='\r'||s.back()==' '||s.back()=='\t'))s.pop_back();
    size_t i=0;while(i<s.size()&&(s[i]==' '||s[i]=='\t'))++i;return s.substr(i);
}
struct HostResourceFacts {
    uint64_t physical_cores = 0;
    uint64_t memory_total_bytes = 0;
    bool physical_cores_known = false;
    bool memory_known = false;
};

inline HostResourceFacts host_resource_facts() {
    HostResourceFacts facts;
#if defined(_WIN32)
    DWORD bytes = 0;
    (void)GetLogicalProcessorInformationEx(RelationProcessorCore, nullptr, &bytes);
    if (bytes > 0 && bytes <= 1'048'576) {
        std::vector<unsigned char> storage(bytes);
        if (GetLogicalProcessorInformationEx(RelationProcessorCore,
                reinterpret_cast<PSYSTEM_LOGICAL_PROCESSOR_INFORMATION_EX>(storage.data()), &bytes)) {
            size_t offset = 0;
            while (offset + sizeof(SYSTEM_LOGICAL_PROCESSOR_INFORMATION_EX) <= bytes) {
                const auto* item = reinterpret_cast<const SYSTEM_LOGICAL_PROCESSOR_INFORMATION_EX*>(storage.data() + offset);
                if (item->Size == 0 || offset + item->Size > bytes) break;
                if (item->Relationship == RelationProcessorCore) ++facts.physical_cores;
                offset += item->Size;
            }
            facts.physical_cores_known = facts.physical_cores > 0;
        }
    }
    MEMORYSTATUSEX memory{}; memory.dwLength = sizeof(memory);
    if (GlobalMemoryStatusEx(&memory) && memory.ullTotalPhys > 0) {
        facts.memory_total_bytes = static_cast<uint64_t>(memory.ullTotalPhys);
        facts.memory_known = true;
    }
#else
    // Mirrors the Studio target-capture policy: count unique (physical id, core id)
    // pairs; do not guess physical cores from logical CPU count.
    std::ifstream cpu("/proc/cpuinfo");
    if (cpu) {
        std::set<std::pair<std::string,std::string>> cores;
        std::string line, physical, core;
        auto commit = [&]() {
            if (!physical.empty() && !core.empty()) cores.emplace(physical, core);
            physical.clear(); core.clear();
        };
        while (std::getline(cpu, line)) {
            if (line.empty()) { commit(); continue; }
            const size_t colon = line.find(':');
            if (colon == std::string::npos) continue;
            const std::string key = trim(line.substr(0, colon));
            const std::string value = trim(line.substr(colon + 1));
            if (key == "physical id") physical = value;
            else if (key == "core id") core = value;
        }
        commit();
        facts.physical_cores = static_cast<uint64_t>(cores.size());
        facts.physical_cores_known = !cores.empty();
    }
    std::ifstream memory("/proc/meminfo");
    if (memory) {
        std::string line;
        while (std::getline(memory, line)) {
            if (line.compare(0, 9, "MemTotal:") != 0) continue;
            std::istringstream row(line.substr(9));
            uint64_t kib = 0; std::string unit;
            if ((row >> kib) && kib <= UINT64_MAX / 1024U) {
                row >> unit;
                if (unit == "kB") { facts.memory_total_bytes = kib * 1024U; facts.memory_known = true; }
            }
            break;
        }
    }
#endif
    return facts;
}

inline bool cpu_has(const std::string& isa) {
    if(isa=="sse2") {
#if defined(__SSE2__) || defined(_M_X64) || (defined(_M_IX86_FP) && _M_IX86_FP>=2)
        return true;
#else
        return false;
#endif
    }
#if defined(__GNUC__) || defined(__clang__)
    if(isa=="sse4.1")return __builtin_cpu_supports("sse4.1");
    if(isa=="sse4.2")return __builtin_cpu_supports("sse4.2");
#elif defined(_MSC_VER) && (defined(_M_X64) || defined(_M_IX86))
    if(isa=="sse4.1"||isa=="sse4.2") {
        int cpu[4]={0,0,0,0}; __cpuid(cpu,1);
        return isa=="sse4.1" ? ((cpu[2]&(1<<19))!=0) : ((cpu[2]&(1<<20))!=0);
    }
#endif
    return false;
}

inline bool verify_runtime_filter(const fs::path& artifact_path,const std::string& public_key_path,
                                  const std::string& expected_target_fingerprint,std::string& error,
                                  std::vector<unsigned char>* verified_artifact=nullptr) {
    std::vector<unsigned char> artifact,manifest_raw,signature,key_raw,fingerprint_raw;
    const fs::path approval=artifact_path.parent_path()/"runtime-approval";
    std::error_code path_ec;
    const auto parent_status=fs::symlink_status(artifact_path.parent_path(),path_ec);
    if(path_ec||fs::is_symlink(parent_status)||!fs::is_directory(parent_status)){error="directory componente non sicura";return false;}
    const auto approval_status=fs::symlink_status(approval,path_ec);
    if(path_ec||fs::is_symlink(approval_status)||!fs::is_directory(approval_status)){error="directory runtime-approval assente o non sicura";return false;}
    if(!read_regular(artifact_path,50'000'000,artifact,error))return false;
    if(!read_regular(approval/"manifest.json",1'048'576,manifest_raw,error))return false;
    if(!read_regular(approval/"manifest.ed25519",128,signature,error))return false;
    if(!read_regular(approval/"signing-key-fingerprint.txt",256,fingerprint_raw,error))return false;
    if(signature.size()!=64){error="firma Ed25519 di dimensione non valida";return false;}
    if(!read_regular(public_key_path,16'384,key_raw,error))return false;

    std::string expected_key=trim(std::string(fingerprint_raw.begin(),fingerprint_raw.end()));
    std::string actual_key; if(!digest_hex(key_raw,actual_key)||actual_key!=expected_key){error="fingerprint della chiave pubblica non corrispondente";return false;}

    std::string payload(manifest_raw.begin(),manifest_raw.end());
    if(!payload.empty()&&payload.back()=='\n')payload.pop_back();
    if(!payload.empty()&&payload.back()=='\r')payload.pop_back();
    JsonValue manifest; StrictJsonParser parser(payload);
    if(!parser.parse(manifest,error)){error="manifest runtime: "+error;return false;}
    std::string schema,kind,id,file,digest,target,qualification_target,qualification_state;
    bool eligible=false; uint64_t declared_size=0;
    if(!string_member(manifest,"release_schema",schema)||schema!="chronaura-official-component/1"||
       !string_member(manifest,"kind",kind)||kind!="filter"||
       !string_member(manifest,"id",id)||id!=artifact_path.parent_path().filename().string()||
       !string_member(manifest,"file",file)||file!=artifact_path.filename().string()||
       !string_member(manifest,"sha256",digest)||!bool_member(manifest,"runtime_eligible",eligible)||!eligible||
       !uint_member(manifest,"artifact_size_bytes",declared_size)||declared_size!=artifact.size()||
       !string_member(manifest,"target_fingerprint",target)) {
        error="manifest runtime incompleto, non approvato o non coerente con l'artefatto";return false;
    }
    if(target.empty()||expected_target_fingerprint.empty()||target!=expected_target_fingerprint){
        error="Hardware Target fingerprint assente o differente da quello configurato nell'Engine";return false;
    }
    const JsonValue* qualification=member(manifest,"qualification");
    if(!qualification||!string_member(*qualification,"state",qualification_state)||qualification_state!="runtime-qualified"||
       !string_member(*qualification,"target_fingerprint",qualification_target)||qualification_target!=target){
        error="qualifica hardware non valida o non legata al target";return false;
    }
    std::string actual_digest; if(!digest_hex(artifact,actual_digest)||actual_digest!=digest){error="SHA-256 del profilo CAF non corrispondente";return false;}

    const JsonValue* requirements=member(manifest,"hardware_requirements");
    if(!requirements||requirements->type!=JsonValue::Type::Object){error="hardware_requirements assente";return false;}
    uint64_t minimum_cores=0, minimum_ram=0;
    if(!uint_member(*requirements,"physical_cores",minimum_cores)||minimum_cores==0||
       !uint_member(*requirements,"ram_bytes",minimum_ram)){
        error="requisiti minimi core/RAM assenti o non validi";return false;
    }
    const HostResourceFacts host=host_resource_facts();
    if(!host.physical_cores_known||host.physical_cores<minimum_cores){
        error="core fisici disponibili non sufficienti o non rilevabili";return false;
    }
    if(!host.memory_known||host.memory_total_bytes<minimum_ram){
        error="RAM fisica disponibile non sufficiente o non rilevabile";return false;
    }
    const JsonValue* isa=member(*requirements,"isa");
    if(!isa||isa->type!=JsonValue::Type::Array||isa->array.empty()){error="requisiti ISA mancanti";return false;}
    for(const auto& item:isa->array){
        if(item.type!=JsonValue::Type::String||!(item.string=="sse2"||item.string=="sse4.1"||item.string=="sse4.2")){
            error="requisito ISA sconosciuto o non ammesso";return false;
        }
        if(!cpu_has(item.string)){error="ISA richiesta non disponibile: "+item.string;return false;}
    }

    BIO* bio=BIO_new_mem_buf(key_raw.data(),static_cast<int>(key_raw.size()));
    if(!bio){error="BIO OpenSSL non disponibile";return false;}
    EVP_PKEY* public_key=PEM_read_bio_PUBKEY(bio,nullptr,nullptr,nullptr); BIO_free(bio);
    if(!public_key){error="chiave pubblica PEM non valida";return false;}
    if(EVP_PKEY_base_id(public_key)!=EVP_PKEY_ED25519){EVP_PKEY_free(public_key);error="la chiave pinned non è Ed25519";return false;}
    EVP_MD_CTX* ctx=EVP_MD_CTX_new();
    if(!ctx){EVP_PKEY_free(public_key);error="contesto Ed25519 non disponibile";return false;}
    const bool init_ok=EVP_DigestVerifyInit(ctx,nullptr,nullptr,nullptr,public_key)==1;
    const bool sig_ok=init_ok&&EVP_DigestVerify(ctx,signature.data(),signature.size(),
        reinterpret_cast<const unsigned char*>(payload.data()),payload.size())==1;
    EVP_MD_CTX_free(ctx);EVP_PKEY_free(public_key);
    if(!sig_ok){error="firma Ed25519 del profilo non valida";return false;}
    if(verified_artifact) *verified_artifact=std::move(artifact); // exact bytes whose digest was signed
    return true;
}

inline bool path_within(const fs::path& candidate,const fs::path& root) {
    std::error_code ec; const fs::path c=fs::weakly_canonical(candidate,ec); if(ec)return false;
    const fs::path r=fs::weakly_canonical(root,ec); if(ec)return false;
    const fs::path rel=c.lexically_relative(r); if(rel.empty())return c==r;
    auto it=rel.begin(); return it!=rel.end()&&*it!="..";
}

inline bool verify_filter_path(const fs::path& artifact_path,const fs::path& trusted_builtin_root,
                               const std::string& public_key_path,const std::string& expected_target_fingerprint,
                               std::string& error,std::vector<unsigned char>& verified_artifact) {
    if(!no_symlink_chain(artifact_path,error))return false;
    std::error_code ec; const auto st=fs::symlink_status(artifact_path,ec);
    if(ec||fs::is_symlink(st)||!fs::is_regular_file(st)){error="profilo assente, non regolare o symlink";return false;}
    if(path_within(artifact_path,trusted_builtin_root)) {
        // Factory bundle is trusted by immutable installation provenance, but bytes are still
        // read once and the very same verified buffer is handed to the CAF parser.
        return read_regular(artifact_path,50'000'000,verified_artifact,error);
    }
    return verify_runtime_filter(artifact_path,public_key_path,expected_target_fingerprint,error,&verified_artifact);
}

} // namespace ca::security
