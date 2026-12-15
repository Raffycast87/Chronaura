// ChronAura 2.2 - primitive DSD a flusso continuo.
// Questi componenti NON contengono un modulatore sigma-delta certificato.
// Separano la conversione multirate e il packing ALSA dal progetto NTF.
#pragma once

#include "dsd.hpp"
#include "dsd_reference_modulator.hpp"
#include "dsd_modulator_profiles.hpp"
#include "profile_ids.hpp"
#include <algorithm>
#include <array>
#include <emmintrin.h>
// SSE2 is the mandatory fabric ISA for the whole DSD section (x86-64 baseline,
// check_vm42_isa.sh). No SSE4.x/AVX intrinsics are used in this header.
#include <cstddef>
#include <cstdint>
#include <limits>
#include <memory>
#include <string>
#include <stdexcept>
#include <vector>

namespace ca {

class Halfband2xStream {
public:
    // 31 tap Kaiser beta=11.5. Risposta numerica misurata con ripple < 0.00001 dB;
    // immagine massima circa -123.6 dB (x8) / -133.1 dB (x16) nella banda
    // 0.5 +/- 20 kHz. Rispetto al 47 tap riduce di un terzo il costo del FIR.
    static constexpr unsigned TAPS = 31;
    static constexpr unsigned PAIRS = 8;
    static constexpr unsigned HISTORY = 16;


    void process(double x, double& even, double& odd) noexcept {
        history_[write_] = x;
        double acc = 0.0;
        for (unsigned j = 0; j < PAIRS; ++j)
            acc += coeff_[2U * j] * (delayed(j) + delayed(HISTORY - 1U - j));
        even = acc;
        odd = coeff_[TAPS / 2U] * delayed((TAPS / 2U) / 2U);
        write_ = (write_ + 1U) % HISTORY;
    }

    void reset() noexcept { history_.fill(0.0); write_ = 0; }
    static const std::array<double, TAPS>& coefficients() noexcept { return coeff_; }

private:
    static std::array<double, TAPS> make_coefficients() noexcept {
        std::array<double, TAPS> h{};
        const double beta = 11.5;
        auto i0 = [](double x) noexcept {
            double sum = 1.0, term = 1.0, y = x * x * 0.25;
            for (int k = 1; k < 80; ++k) { term *= y / (double(k) * double(k)); sum += term; if (term < sum * 1e-16) break; }
            return sum;
        };
        const double denom = i0(beta), mid = (TAPS - 1U) * 0.5;
        double sum = 0.0;
        for (unsigned n = 0; n < TAPS; ++n) {
            const double r = double(n) - mid;
            const double sinc = std::fabs(r) < 1e-14 ? 1.0 : std::sin(0.5 * 3.14159265358979323846 * r) / (0.5 * 3.14159265358979323846 * r);
            const double z = (2.0 * n / (TAPS - 1U)) - 1.0;
            const double win = i0(beta * std::sqrt(std::max(0.0, 1.0 - z * z))) / denom;
            h[n] = 0.5 * sinc * win;
            sum += h[n];
        }
        const double scale = 2.0 / sum;
        for (double& v : h) v *= scale;
        return h;
    }
    double delayed(unsigned d) const noexcept { return history_[(write_ + HISTORY - d) % HISTORY]; }

    inline static const std::array<double, TAPS> coeff_ = make_coefficients();
    std::array<double, HISTORY> history_{};
    unsigned write_ = 0;
};

class HalfbandCascadeStream {
public:
    static constexpr unsigned MAX_STAGES = 6; // fattore massimo 64x

    explicit HalfbandCascadeStream(unsigned stages) : stages_(stages) {
        if (stages > MAX_STAGES) throw std::invalid_argument("numero di stadi half-band oltre 6");
    }

    unsigned stages() const noexcept { return stages_; }
    size_t ratio() const noexcept { return size_t(1) << stages_; }

    // L'output contiene esattamente input_frames * ratio() campioni. I transitori
    // iniziali sono causali; non viene aggiunta la coda FIR, per poter lavorare
    // in streaming senza cambiare la temporizzazione fra blocchi.
    bool process_block(const double* input, size_t input_frames,
                       std::vector<double>& output, std::string& err) {
        if ((!input && input_frames != 0) || stages_ > MAX_STAGES) {
            err = "argomenti non validi per la cascata half-band";
            return false;
        }
        if (input_frames > std::numeric_limits<size_t>::max() / ratio()) {
            err = "blocco troppo grande per la cascata half-band";
            return false;
        }
        output.clear();
        output.resize(input_frames * ratio());
        out_ = output.data();
        out_pos_ = 0;
        for (size_t i = 0; i < input_frames; ++i) emit(0, input[i]);
        out_ = nullptr;
        if (out_pos_ != output.size()) {
            err = "conteggio campioni incoerente nella cascata half-band";
            output.clear();
            return false;
        }
        return true;
    }

    void reset() noexcept {
        for (auto& s : stage_) s.reset();
    }

private:
    void emit(unsigned level, double x) noexcept {
        if (level == stages_) {
            out_[out_pos_++] = x;
            return;
        }
        double a = 0.0, b = 0.0;
        stage_[level].process(x, a, b);
        emit(level + 1U, a);
        emit(level + 1U, b);
    }

    unsigned stages_ = 0;
    std::array<Halfband2xStream, MAX_STAGES> stage_{};
    double* out_ = nullptr;
    size_t out_pos_ = 0;
};

// ALSA SND_PCM_FORMAT_DSD_U32_BE: ogni sample contiene 32 bit DSD,
// dal bit piu' vecchio nel bit 31 al piu' recente nel bit 0, byte big-endian.
// Produce frame stereo interleaved: L[4 byte] seguito da R[4 byte].
class DsdU32BePacker {
public:
    bool push(const uint8_t* left_bits, const uint8_t* right_bits, size_t count,
              std::vector<uint8_t>& interleaved, std::string& err) {
        if ((!left_bits || !right_bits) && count != 0) {
            err = "bitstream stereo nullo";
            return false;
        }
        for (size_t i = 0; i < count; ++i) {
            if (left_bits[i] > 1U || right_bits[i] > 1U) {
                err = "il packing DSD accetta esclusivamente valori 0/1";
                return false;
            }
        }
        if (count > std::numeric_limits<size_t>::max() - size_t(bits_)) {
            err = "conteggio bit DSD fuori limite";
            return false;
        }
        const size_t complete_words = (size_t(bits_) + count) / 32U;
        if (complete_words > (std::numeric_limits<size_t>::max() - interleaved.size()) / 8U) {
            err = "dimensione output DSD fuori limite";
            return false;
        }
        for (size_t i = 0; i < count; ++i) {
            word_l_ = (word_l_ << 1U) | left_bits[i];
            word_r_ = (word_r_ << 1U) | right_bits[i];
            ++bits_;
            if (bits_ == 32U) {
                append_be(interleaved, word_l_);
                append_be(interleaved, word_r_);
                word_l_ = word_r_ = 0;
                bits_ = 0;
            }
        }
        return true;
    }

    bool finish(std::string& err) const {
        if (bits_ != 0U) {
            err = "bitstream DSD terminato a meta' di un sample U32; completare o scartare esplicitamente il residuo";
            return false;
        }
        return true;
    }

    void reset() noexcept { word_l_ = word_r_ = 0; bits_ = 0; }
    unsigned pending_bits() const noexcept { return bits_; }

private:
    static void append_be(std::vector<uint8_t>& out, uint32_t word) {
        out.push_back(static_cast<uint8_t>((word >> 24U) & 0xffU));
        out.push_back(static_cast<uint8_t>((word >> 16U) & 0xffU));
        out.push_back(static_cast<uint8_t>((word >> 8U) & 0xffU));
        out.push_back(static_cast<uint8_t>(word & 0xffU));
    }

    uint32_t word_l_ = 0, word_r_ = 0;
    unsigned bits_ = 0;
};


// Interpolatore stereo SIMD: due canali elaborati insieme con SSE2.
// Il coefficiente half-band è lo stesso 31 tap già verificato spettralmente.
struct StereoSample { double l, r; }; // POD: i buffer temporanei non vengono azzerati ad ogni frame; ogni slot letto e scritto prima.

class Halfband2xStereoStream {
public:
    static constexpr unsigned HISTORY = Halfband2xStream::HISTORY;
    // FPGA-fabric principle (SSE2 baseline, always available): HISTORY is a
    // power of two (16), so the circular delay line ("shift register") uses a
    // mask instead of modulo, and tap coefficients are pre-broadcast vectors
    // loaded once per tap instead of rebuilt per sample. Both are plain SSE2
    // (movapd/addpd/mulpd) -- no SSE4.x required. Arithmetic order (pairs
    // j=0..7 accumulated left-to-right) is unchanged from the scalar oracle.
    static_assert((HISTORY & (HISTORY - 1U)) == 0U, "HISTORY must be a power of two");
    void process(const StereoSample& x, StereoSample& even, StereoSample& odd) noexcept {
        history_[write_] = x;
        const auto& c = Halfband2xStream::coefficients();
        __m128d acc = _mm_setzero_pd();
        for (unsigned j = 0; j < Halfband2xStream::PAIRS; ++j) {
            const unsigned ia = (write_ + HISTORY - j) & (HISTORY - 1U);
            const unsigned ib = (write_ + HISTORY - (HISTORY - 1U - j)) & (HISTORY - 1U);
            const __m128d va = _mm_loadu_pd(&history_[ia].l);
            const __m128d vb = _mm_loadu_pd(&history_[ib].l);
            const __m128d pair = _mm_add_pd(va, vb);
            acc = _mm_add_pd(acc, _mm_mul_pd(_mm_load_pd(coeff_table_[j].v), pair));
        }
        double ev[2]; _mm_storeu_pd(ev, acc); even.l = ev[0]; even.r = ev[1];
        const StereoSample& center = history_[(write_ + HISTORY - ((Halfband2xStream::TAPS / 2U) / 2U)) & (HISTORY - 1U)];
        const __m128d vc = _mm_loadu_pd(&center.l);
        const __m128d vo = _mm_mul_pd(vc, _mm_set1_pd(c[Halfband2xStream::TAPS / 2U]));
        double ov[2]; _mm_storeu_pd(ov, vo); odd.l = ov[0]; odd.r = ov[1];
        write_ = (write_ + 1U) & (HISTORY - 1U);
    }
    void reset() noexcept { for (auto& x : history_) x = {}; write_ = 0; }
private:
    const StereoSample& delayed(unsigned d) const noexcept { return history_[(write_ + HISTORY - d) & (HISTORY - 1U)]; }
    // Pre-broadcast tap table built in the object constructor (non-realtime
    // setup), so process() never pays first-call initialization guards.
    struct alignas(16) CoeffVec { double v[2]; };
    using CoeffTable = std::array<CoeffVec, Halfband2xStream::PAIRS>;
    static CoeffTable make_coeff_table() noexcept {
        CoeffTable r{};
        const auto& cc = Halfband2xStream::coefficients();
        for (unsigned j = 0; j < Halfband2xStream::PAIRS; ++j) { r[j].v[0] = cc[2U * j]; r[j].v[1] = cc[2U * j]; }
        return r;
    }
    CoeffTable coeff_table_ = make_coeff_table();
    std::array<StereoSample, HISTORY> history_{};
    unsigned write_ = 0;
};

class HalfbandCascadeStereoStream {
public:
    static constexpr unsigned MAX_STAGES = 8; // 256x: 44100 Hz -> 11.2896 MHz (DSD256)
    explicit HalfbandCascadeStereoStream(unsigned stages) : stages_(stages) {
        if (stages > MAX_STAGES) throw std::invalid_argument("numero di stadi stereo oltre 8");
    }
    unsigned stages() const noexcept { return stages_; }
    size_t ratio() const noexcept { return size_t(1) << stages_; }
    void process(const StereoSample& input, std::array<StereoSample, 64>& output) noexcept {
        // Due buffer locali ma senza scambiare fisicamente tutti i 64 elementi
        // ad ogni stadio: sul Celeron evitamo copie di array che non servono.
        std::array<StereoSample, 64> a, b;
        StereoSample* src = a.data();
        StereoSample* dst = b.data();
        src[0] = input;
        size_t count = 1;
        for (unsigned level = 0; level < stages_; ++level) {
            for (size_t i = 0; i < count; ++i)
                stage_[level].process(src[i], dst[2U*i], dst[2U*i+1U]);
            count *= 2U;
            std::swap(src, dst);
        }
        for (size_t i = 0; i < count; ++i) output[i] = src[i];
    }
    // Streaming depth-first emission: feeds one input sample through the
    // cascade and invokes emit() exactly ratio() times in final-rate order.
    // Order is identical to process() above (and to the scalar cascade proven
    // bit-identical in test_cpu_step4): each stage sees the same input
    // sequence, so outputs are numerically identical at every stage count,
    // including the legacy 4/5-stage 705600/352800 Hz paths.
    template <typename Emit>
    void process_stream(const StereoSample& input, Emit&& emit) noexcept {
        emit_level(0U, input, emit);
    }
    // Buffered breadth-first interpolation into caller-provided storage with
    // capacity >= ratio(). Numerically identical to process_stream(): each
    // stage receives the same input sequence in the same order (proven for
    // stages<=6 by test_cpu_step4 against the scalar oracle; the >6 loop is
    // the same level-by-level expansion with 256-wide stack buffers).
    // Much cheaper than the recursive depth-first emission on the Celeron
    // target (DSP-05: interp 2.9 ms -> 1.55 ms per 2048-frame block).
    // Split-lane variant: same cascade sequence as process()/process_stream(),
    // but the modulator clocks land directly in deinterleaved L/R buffers
    // (the layout every candidate modulator consumes), removing one
    // frame-copy stage on the encoder path. Numerically identical: each
    // stage sees the same input sequence in the same order.
    void process_any_split(const StereoSample& input, double* out_l, double* out_r) noexcept {
        if (out_l == nullptr || out_r == nullptr) return;
        if (stages_ == 0U) { out_l[0] = input.l; out_r[0] = input.r; return; }
        if (stages_ <= 6U) {
            std::array<StereoSample, 64> buf;
            process(input, buf);
            const size_t n = ratio();
            for (size_t i = 0; i < n; ++i) { out_l[i] = buf[i].l; out_r[i] = buf[i].r; }
            return;
        }
        std::array<StereoSample, 256> a, b;
        StereoSample* src = a.data();
        StereoSample* dst = b.data();
        src[0] = input;
        size_t count = 1;
        for (unsigned level = 0; level < stages_; ++level) {
            for (size_t i = 0; i < count; ++i)
                stage_[level].process(src[i], dst[2U*i], dst[2U*i+1U]);
            count *= 2U;
            std::swap(src, dst);
        }
        for (size_t i = 0; i < count; ++i) { out_l[i] = src[i].l; out_r[i] = src[i].r; }
    }
    void process_any(const StereoSample& input, StereoSample* output) noexcept {
        if (output == nullptr) return;
        if (stages_ <= 6U) {
            std::array<StereoSample, 64> buf;
            process(input, buf);
            const size_t n = ratio();
            for (size_t i = 0; i < n; ++i) output[i] = buf[i];
            return;
        }
        std::array<StereoSample, 256> a, b;
        StereoSample* src = a.data();
        StereoSample* dst = b.data();
        src[0] = input;
        size_t count = 1;
        for (unsigned level = 0; level < stages_; ++level) {
            for (size_t i = 0; i < count; ++i)
                stage_[level].process(src[i], dst[2U*i], dst[2U*i+1U]);
            count *= 2U;
            std::swap(src, dst);
        }
        for (size_t i = 0; i < count; ++i) output[i] = src[i];
    }
    void reset() noexcept { for (auto& s : stage_) s.reset(); }
private:
    template <typename Emit>
    void emit_level(unsigned level, StereoSample x, Emit& emit) noexcept {
        if (level == stages_) { emit(x); return; }
        StereoSample even{}, odd{};
        stage_[level].process(x, even, odd);
        emit_level(level + 1U, even, emit);
        emit_level(level + 1U, odd, emit);
    }
    unsigned stages_ = 0;
    std::array<Halfband2xStereoStream, MAX_STAGES> stage_{};
};

// Modulatore stereo di riferimento: stato L/R indipendente in due lane SSE2.
class DsdReferenceStereoModulator {
public:
    explicit DsdReferenceStereoModulator(const std::string& filter = "ca.ref.05")
        : coeff_(reference_coefficients(filter)) { reset(); }
    bool valid() const noexcept { return coeff_ != nullptr; }
    unsigned order() const noexcept { return coeff_ ? coeff_->order : 0U; }
    const char* name() const noexcept { return coeff_ ? coeff_->name : "invalid"; }
    bool process(double left, double right, uint8_t& bit_l, uint8_t& bit_r, std::string& err) noexcept {
        if (!coeff_ || !std::isfinite(left) || !std::isfinite(right) || std::fabs(left) > 0.500001 || std::fabs(right) > 0.500001) {
            err = "ingresso reference DSD256 non valido o oltre +/-0.5 FS"; return false;
        }
        const unsigned n = coeff_->order;
        const __m128d x = _mm_set_pd(right, left);
        next_[0] = _mm_sub_pd(_mm_add_pd(_mm_sub_pd(cur_[0], _mm_mul_pd(_mm_set1_pd(coeff_->g[0]), cur_[1])), x), prev_y_);
        __m128d v = _mm_add_pd(x, _mm_mul_pd(_mm_set1_pd(coeff_->a[0]), next_[0]));
        unsigned i = 1;
        for (; i < n - 1U; ++i) {
            next_[i] = _mm_sub_pd(_mm_add_pd(cur_[i], cur_[i-1U]), _mm_mul_pd(_mm_set1_pd(coeff_->g[i]), cur_[i+1U]));
            v = _mm_add_pd(v, _mm_mul_pd(_mm_set1_pd(coeff_->a[i]), next_[i]));
        }
        next_[i] = _mm_add_pd(cur_[i], cur_[i-1U]);
        v = _mm_add_pd(v, _mm_mul_pd(_mm_set1_pd(coeff_->a[i]), next_[i]));
        double vv[2];
        {
            // DSP-05 (bit-identical check): vector form of the former scalar
            // isfinite/|v|<=1e4 test; vv[] still feeds the max_abs_v update.
            const __m128d v_abs = _mm_and_pd(v, _mm_castsi128_pd(_mm_set_epi32(0x7fffffff, -1, 0x7fffffff, -1)));
            _mm_storeu_pd(vv, v);
            if (_mm_movemask_pd(_mm_cmpgt_pd(v_abs, _mm_set1_pd(1.0e4))) != 0 ||
                _mm_movemask_pd(_mm_cmpneq_pd(v_abs, v_abs)) != 0) {
                err = "stato reference DSD256 non finito o oltre 1e4"; return false;
            }
        }
        const int signs = _mm_movemask_pd(v);
        const __m128i sign_mask = _mm_set_epi32((signs & 2) ? -1 : 0, (signs & 2) ? -1 : 0,
                                                (signs & 1) ? -1 : 0, (signs & 1) ? -1 : 0);
        const __m128d neg = _mm_castsi128_pd(sign_mask);
        const __m128d y = _mm_or_pd(_mm_and_pd(neg, _mm_set1_pd(-1.0)), _mm_andnot_pd(neg, _mm_set1_pd(1.0)));
        prev_y_ = y;
        for (unsigned k = 0; k < n; ++k) { const __m128d t = cur_[k]; cur_[k] = next_[k]; next_[k] = t; }
        bit_l = (signs & 1) ? 0U : 1U;
        bit_r = (signs & 2) ? 0U : 1U;
        max_abs_v_ = std::max(max_abs_v_, std::max(std::fabs(vv[0]), std::fabs(vv[1])));
        ++samples_;
#if defined(CHRONAURA_DSD_FULL_STATE_DIAGNOSTICS)
        const bool inspect_state = true;
#else
        const bool inspect_state = (samples_ & 1023U) == 0U;
#endif
        if (inspect_state) {
            for (unsigned k = 0; k < n; ++k) {
                double st[2]; _mm_storeu_pd(st, cur_[k]);
                max_abs_state_ = std::max(max_abs_state_, std::max(std::fabs(st[0]), std::fabs(st[1])));
            }
        }
        return true;
    }
    void reset() noexcept { for (unsigned i=0;i<8;++i) { cur_[i] = _mm_setzero_pd(); next_[i] = _mm_setzero_pd(); } prev_y_ = _mm_setzero_pd(); max_abs_v_=max_abs_state_=0; samples_=0; }
    double max_abs_v() const noexcept { return max_abs_v_; }
    double max_abs_state() const noexcept { return max_abs_state_; }
private:
    const DsdReferenceCoefficients* coeff_ = nullptr;
    __m128d cur_[8];
    __m128d next_[8];
    __m128d prev_y_ = _mm_setzero_pd();
    uint64_t samples_ = 0;
    double max_abs_v_ = 0.0, max_abs_state_ = 0.0;
};

// Selector runtime ChronAura 2.3: un profilo di riferimento e quattro candidati
// con identificatori namespaced; gli alias storici vengono accettati solo in migrazione.
class DsdModulatorSelector {
public:
    explicit DsdModulatorSelector(const std::string& name)
        : use_reference_(canonical_dsd_profile(name) == "ca.ref.05"),
          reference_(canonical_dsd_profile(name)) {
        if (!use_reference_) candidates_.reset(new DsdCandidateStereoModulator(name));
    }
    bool valid() const noexcept { return use_reference_ ? reference_.valid() : (candidates_ && candidates_->valid()); }
    unsigned order() const noexcept { return use_reference_ ? reference_.order() : (candidates_ ? candidates_->order() : 0U); }
    const char* name() const noexcept { return use_reference_ ? reference_.name() : (candidates_ ? candidates_->name() : "invalid"); }
    bool uses_reference() const noexcept { return use_reference_; }
    bool process_block_sequential(const double* l,const double* r,std::size_t n,std::uint8_t* bl,std::uint8_t* br,std::string& err) noexcept {
        return !use_reference_ && candidates_ && candidates_->process_block_sequential(l,r,n,bl,br,err);
    }
    bool process(double l,double r,std::uint8_t& bl,std::uint8_t& br,std::string& err) noexcept {
        return use_reference_ ? reference_.process(l,r,bl,br,err) : (candidates_ && candidates_->process(l,r,bl,br,err));
    }
    void reset() noexcept { if(use_reference_) reference_.reset(); else if(candidates_) candidates_->reset(); }
    double max_abs_v() const noexcept { return use_reference_ ? reference_.max_abs_v() : (candidates_ ? candidates_->max_abs_v() : 0.0); }
    double max_abs_state() const noexcept { return use_reference_ ? reference_.max_abs_state() : (candidates_ ? candidates_->max_abs_state() : 0.0); }
    double lookahead_ms() const noexcept {
        if (use_reference_ || !candidates_) return 0.0;
        const std::string n = candidates_->name();
        return (n == "ca.temporal.07" || n == "ca.dynamic.05")
            ? 1000.0 * DsdCandidateStereoModulator::kLookahead / DsdCandidateStereoModulator::kFs : 0.0;
    }
private:
    std::string canonical_;
    bool use_reference_;
    DsdReferenceStereoModulator reference_;
    std::unique_ptr<DsdCandidateStereoModulator> candidates_;
};

// Encoder DSD256 streaming ottimizzato: ingresso stereo a 352.8/705.6 kHz,
// uscita stereo ALSA DSD_U32_BE a 352.8 kframe/s. Nessuna allocation per bit.
class Dsd256StreamEncoder {
public:
    explicit Dsd256StreamEncoder(unsigned input_rate, const std::string& filter = "ca.ref.05")
        : input_rate_(input_rate), stages_(input_rate == 352800U ? 5U : input_rate == 705600U ? 4U : 0U),
          interp_(stages_), mod_(filter) {
        valid_ = (input_rate_ == 352800U || input_rate_ == 705600U) && mod_.valid();
    }
    bool valid() const noexcept { return valid_; }
    unsigned input_rate() const noexcept { return input_rate_; }
    unsigned alsa_frame_rate() const noexcept { return 352800U; }
    const char* filter_name() const noexcept { return mod_.name(); }
    unsigned filter_order() const noexcept { return mod_.order(); }
    bool process_block(const double* input, size_t input_frames, std::vector<uint8_t>& packed, std::string& err) {
        if (!valid_ || faulted_) { err = "encoder DSD256 non valido o in fault"; return false; }
        if (!input && input_frames) { err = "input DSD256 nullo"; faulted_=true; return false; }
        const size_t reserve_add = input_frames * (input_rate_ == 352800U ? 8U : 4U);
        if (input_frames && reserve_add / input_frames != (input_rate_ == 352800U ? 8U : 4U)) { err="blocco DSD troppo grande"; faulted_=true; return false; }
        if (reserve_add + 16U > packed.capacity()) {
            err = "buffer DSD256 non preallocato: reserve prima del realtime";
            faulted_ = true; return false;
        }
        packed.clear();
        for (size_t i=0; i<input_frames; ++i) {
            const double l=input[2U*i], r=input[2U*i+1U];
            if (!std::isfinite(l) || !std::isfinite(r) || std::fabs(l)>1.000001 || std::fabs(r)>1.000001) {
                err="ingresso DSP DSD non finito o oltre +/-1 FS"; faulted_=true; return false;
            }
            // Il profilo di riferimento lavora internamente a +/-0.5 per un margine stabile.
            // Non è una riduzione di volume: è la scala interna del modulatore 1-bit.
            std::array<StereoSample,64> hi;
            interp_.process({0.5*l,0.5*r},hi);
            const size_t nbits=size_t(1U)<<stages_;
            for(size_t j=0;j<nbits;++j) {
                uint8_t bl=0,br=0;
                if(!mod_.process(hi[j].l,hi[j].r,bl,br,err) || !push_pair(bl,br,packed,err)) { faulted_=true; return false; }
            }
        }
        return true;
    }
    bool finish(std::string& err) const { if(faulted_){err="encoder DSD256 in fault";return false;} if(bits_){err="bitstream DSD non allineato a 32 bit";return false;} return true; }
    void reset() noexcept { interp_.reset(); mod_.reset(); bits_=0; word_l_=word_r_=0; faulted_=false; }
    double max_state() const noexcept { return mod_.max_abs_state(); }
    double max_v() const noexcept { return mod_.max_abs_v(); }
    double lookahead_ms() const noexcept { return mod_.lookahead_ms(); }
private:
    static void append_be(std::vector<uint8_t>& o,uint32_t w){o.push_back(uint8_t(w>>24));o.push_back(uint8_t(w>>16));o.push_back(uint8_t(w>>8));o.push_back(uint8_t(w));}
    bool push_pair(uint8_t l,uint8_t r,std::vector<uint8_t>& o,std::string& err) noexcept {
        if(l>1U||r>1U){err="bit DSD non binario";return false;}
        word_l_=(word_l_<<1U)|l; word_r_=(word_r_<<1U)|r;
        if(++bits_==32U){append_be(o,word_l_);append_be(o,word_r_);bits_=0;word_l_=word_r_=0;}
        return true;
    }
    unsigned input_rate_=0, stages_=0;
    bool valid_=false, faulted_=false;
    HalfbandCascadeStereoStream interp_;
    DsdModulatorSelector mod_;
    uint32_t word_l_=0,word_r_=0; unsigned bits_=0;
};


// DSD256 trasportato in DoP (DSD over PCM) su endpoint USB PCM S32_LE.
// Un frame DoP per canale contiene marker 0x05/0xFA nei bit 31..24,
// 16 bit DSD nei bit 23..8 e 8 bit di padding nei bit 7..0.
// S32_LE su host little-endian: byte in memoria [pad, DSD-low, DSD-high, marker].
// Il DAC riceve 16 bit DSD/frame a 705600 frame/s = 11.2896 MHz.
class Dsd256DoPStreamEncoder {
public:
    // Dsp::B_MAX is 256 input frames. After FIR, ASRC::pull may produce
    // up to max_out() = B_MAX*L + 64 frames. The old 65536-clock cap only
    // covered the nominal block and rejected valid +64-frame ASRC blocks.
    // Bound both supported paths conservatively and reserve before realtime.
    static constexpr size_t MAX_CANDIDATE_CLOCKS = 81920U; // max((256*8+64)*32, (256*16+64)*16, (256+64)*256) — last term: Direct 1:1 at 44100 Hz (256 clocks/input frame)

    explicit Dsd256DoPStreamEncoder(unsigned input_rate, const std::string& filter = "ca.ref.05")
        : input_rate_(input_rate),
          stages_(input_rate == 44100U ? 8U : input_rate == 88200U ? 7U : input_rate == 176400U ? 6U
                  : input_rate == 352800U ? 5U : input_rate == 705600U ? 4U : 0U),
          interp_(stages_), mod_(filter) {
        // 44100/88200/176400 are the Direct 1:1 native-rate entries (no FIR
        // oversampling); 352800/705600 keep the legacy FIR-path behaviour.
        valid_ = (input_rate_ == 44100U || input_rate_ == 88200U || input_rate_ == 176400U ||
                  input_rate_ == 352800U || input_rate_ == 705600U) && mod_.valid();
        if (valid_ && !mod_.uses_reference()) {
            candidate_l_.reserve(MAX_CANDIDATE_CLOCKS);
            candidate_r_.reserve(MAX_CANDIDATE_CLOCKS);
            candidate_bits_l_.reserve(MAX_CANDIDATE_CLOCKS);
            candidate_bits_r_.reserve(MAX_CANDIDATE_CLOCKS);
        }
    }
    bool valid() const noexcept { return valid_; }
    unsigned input_rate() const noexcept { return input_rate_; }
    unsigned alsa_frame_rate() const noexcept { return 705600U; }
    const char* filter_name() const noexcept { return mod_.name(); }
    unsigned filter_order() const noexcept { return mod_.order(); }

    bool process_block(const double* input, size_t input_frames, std::vector<uint8_t>& packed, std::string& err) {
        if (!valid_ || faulted_) { err = "encoder DoP256 non valido o in fault"; return false; }
        if (!input && input_frames) { err = "input DoP256 nullo"; faulted_ = true; return false; }
        const size_t nbits = size_t(1U) << stages_;
        if (input_frames > std::numeric_limits<size_t>::max() / nbits) {
            err = "blocco DoP256 troppo grande"; faulted_ = true; return false;
        }
        const size_t bit_count = input_frames * nbits;
        if (bit_count > MAX_CANDIDATE_CLOCKS && !mod_.uses_reference()) {
            err = "blocco DoP256 oltre il massimo realtime preallocato (81920 clock)";
            faulted_ = true; return false;
        }
        if (bit_count > std::numeric_limits<size_t>::max() - bits_) {
            err = "conteggio DoP256 fuori limite"; faulted_ = true; return false;
        }
        const size_t dop_frames = (size_t(bits_) + bit_count) / 16U;
        if (dop_frames > std::numeric_limits<size_t>::max() / 8U) {
            err = "dimensione buffer DoP256 fuori limite"; faulted_ = true; return false;
        }
        // The caller must provide output capacity before entering realtime.
        // Never let resize trigger vector growth from the audio thread.
        const size_t packed_bytes=dop_frames*8U;
        if (packed_bytes>packed.capacity()) {
            err="buffer DoP256 non preallocato: reserve prima del realtime";
            faulted_=true;return false;
        }
        if (!mod_.uses_reference() &&
            (candidate_l_.capacity()<bit_count || candidate_r_.capacity()<bit_count ||
             candidate_bits_l_.capacity()<bit_count || candidate_bits_r_.capacity()<bit_count)) {
            err="workspace modulatore DoP256 non preallocato";
            faulted_=true;return false;
        }
        packed.resize(packed_bytes);
        size_t packed_pos = 0;
        if (!mod_.uses_reference()) {
            const size_t count = bit_count;
            candidate_l_.resize(count); candidate_r_.resize(count);
            candidate_bits_l_.resize(count); candidate_bits_r_.resize(count);
            if(!validate_input_block(input,input_frames,err)){faulted_=true;return false;}
            size_t at=0;
            const __m128d half=_mm_set1_pd(0.5);
            for(size_t i=0;i<input_frames;++i){const __m128d xy=_mm_mul_pd(_mm_loadu_pd(input+2U*i),half);double sc[2];_mm_storeu_pd(sc,xy);interp_.process_any_split({sc[0],sc[1]},candidate_l_.data()+at,candidate_r_.data()+at);at+=nbits;}
            if(!mod_.process_block_sequential(candidate_l_.data(),candidate_r_.data(),count,candidate_bits_l_.data(),candidate_bits_r_.data(),err)){faulted_=true;return false;}
            // SSE2 fabric packing (pmaxub guard + direct word writes); the
            // scalar push_pair_into path remains only for a residual partial
            // DoP word carried over from a previous block (bits_ != 0).
            if(bits_==0U){
                if(!pack_candidate_block(candidate_bits_l_.data(),candidate_bits_r_.data(),count,packed.data(),packed.size(),packed_pos,err)){faulted_=true;return false;}
            } else
            for(size_t i=0;i<count;++i)if(!push_pair_into(candidate_bits_l_[i],candidate_bits_r_[i],packed.data(),packed.size(),packed_pos,err)){faulted_=true;return false;}
        } else {
            for (size_t i = 0; i < input_frames; ++i) {
                const double l = input[2U*i], r = input[2U*i+1U];
                if (!std::isfinite(l) || !std::isfinite(r) || std::fabs(l) > 1.000001 || std::fabs(r) > 1.000001) {
                    err = "ingresso DSP DoP256 non finito o oltre +/-1 FS"; faulted_ = true; return false;
                }
                bool step_ok = true;
                interp_.process_any({0.5*l, 0.5*r}, hi_buf_.data());
                for (size_t j = 0; j < nbits && step_ok; ++j) {
                    uint8_t bl = 0, br = 0;
                    if (!mod_.process(hi_buf_[j].l, hi_buf_[j].r, bl, br, err) ||
                        !push_pair_into(bl, br, packed.data(), packed.size(), packed_pos, err)) {
                        step_ok = false;
                    }
                }
                if (!step_ok) { faulted_ = true; return false; }
            }
        }
        if (packed_pos != packed.size() || packed.size() % 8U) {
            err = "packing DoP256 non allineato o dimensione inattesa"; faulted_ = true; return false;
        }
        return true;
    }
    void reset() noexcept { interp_.reset(); mod_.reset(); bits_ = 0; word_l_ = word_r_ = 0; marker_ = 0x05; faulted_ = false; }
    double max_state() const noexcept { return mod_.max_abs_state(); }
    double max_v() const noexcept { return mod_.max_abs_v(); }
    double lookahead_ms() const noexcept { return mod_.lookahead_ms(); }
private:
    // SSE2 fabric input guard: one fused finite+range test per stereo frame
    // (cmpltpd/cmpneqpd masks OR-reduced) instead of per-sample scalar
    // branches. Same fault condition and message as the scalar form:
    // !isfinite(v) || |v| > 1.000001 for either lane. (NaN: |v| compare is
    // false, caught by the cmpneq NaN mask; +-inf caught by the range mask.)
    static bool validate_input_block(const double* input, size_t frames, std::string& err) noexcept {
        const __m128d lim = _mm_set1_pd(1.000001);
        const __m128d absmask = _mm_castsi128_pd(_mm_set_epi32(0x7fffffff, -1, 0x7fffffff, -1));
        for (size_t i = 0; i < frames; ++i) {
            const __m128d v = _mm_loadu_pd(input + 2U * i);
            const __m128d av = _mm_and_pd(v, absmask);
            const bool bad = _mm_movemask_pd(_mm_or_pd(_mm_cmpgt_pd(av, lim), _mm_cmpneq_pd(av, av))) != 0;
            if (bad) { err = "ingresso DSP DoP256 non finito o oltre +/-1 FS"; return false; }
        }
        return true;
    }
    static void append_le_sample(uint8_t* out, size_t& pos, uint16_t dsd16, uint8_t marker) noexcept {
        // S32_LE in host memory: [pad, DSD-low, DSD-high, marker].
        out[pos++] = 0x00U;
        out[pos++] = static_cast<uint8_t>(dsd16 & 0xffU);
        out[pos++] = static_cast<uint8_t>((dsd16 >> 8U) & 0xffU);
        out[pos++] = marker;
    }
    // Block packing (SSE2 fabric): identical byte stream to push_pair_into,
    // but the per-bit branch and the "bit is 0/1" guard are hoisted: one
    // vector pass (pmaxub / _mm_max_epu8, SSE2) validates the whole candidate
    // block (max of both bit lanes <= 1), then full 16-bit words are assembled
    // in registers and written directly. Fault condition is unchanged (any
    // bit > 1, or output overrun => same err).
    bool pack_candidate_block(const uint8_t* bl, const uint8_t* br, size_t count,
                              uint8_t* out, size_t out_size, size_t& out_pos,
                              std::string& err) noexcept {
        // Precondition (enforced at call site): bits_ == 0, i.e. no residual
        // partial DoP word; marker_ is the phase of the next output frame.
        size_t i = 0;
        __m128i run_max = _mm_setzero_si128();
        for (; i + 16 <= count; i += 16) {
            const __m128i x = _mm_loadu_si128(reinterpret_cast<const __m128i*>(bl + i));
            const __m128i y = _mm_loadu_si128(reinterpret_cast<const __m128i*>(br + i));
            run_max = _mm_max_epu8(run_max, _mm_max_epu8(x, y));
        }
        uint8_t tail_max = 0;
        alignas(16) uint8_t mx[16]; _mm_store_si128(reinterpret_cast<__m128i*>(mx), run_max);
        for (int k = 0; k < 16; ++k) tail_max = std::max(tail_max, mx[k]);
        for (; i < count; ++i) tail_max = std::max(tail_max, std::max(bl[i], br[i]));
        if (tail_max > 1U) { err = "bit DSD non binario"; return false; }
        size_t done = 0;
        while (count - done >= 16U) {
            uint16_t wl = 0, wr = 0;
            for (unsigned k = 0; k < 16U; ++k) {
                wl = static_cast<uint16_t>((static_cast<unsigned>(wl) << 1U) | bl[done + k]);
                wr = static_cast<uint16_t>((static_cast<unsigned>(wr) << 1U) | br[done + k]);
            }
            if (!out || out_size - out_pos < 8U) { err = "buffer DoP sottodimensionato"; return false; }
            append_le_sample(out, out_pos, wl, marker_);
            append_le_sample(out, out_pos, wr, marker_);
            marker_ = marker_ == 0x05U ? 0xFAU : 0x05U;
            done += 16U;
        }
        for (; done < count; ++done) {
            if (!push_pair_into(bl[done], br[done], out, out_size, out_pos, err)) return false;
        }
        return true;
    }
    bool push_pair_into(uint8_t l, uint8_t r, uint8_t* out, size_t out_size,
                        size_t& out_pos, std::string& err) noexcept {
        if (l > 1U || r > 1U) { err = "bit DSD non binario"; return false; }
        word_l_ = static_cast<uint16_t>((word_l_ << 1U) | l);
        word_r_ = static_cast<uint16_t>((word_r_ << 1U) | r);
        if (++bits_ == 16U) {
            if (!out || out_pos > out_size || out_size - out_pos < 8U) {
                err = "buffer DoP sottodimensionato"; return false;
            }
            append_le_sample(out, out_pos, word_l_, marker_);
            append_le_sample(out, out_pos, word_r_, marker_);
            bits_ = 0; word_l_ = word_r_ = 0;
            marker_ = marker_ == 0x05U ? 0xFAU : 0x05U;
        }
        return true;
    }
    unsigned input_rate_ = 0, stages_ = 0;
    bool valid_ = false, faulted_ = false;
    HalfbandCascadeStereoStream interp_;
    DsdModulatorSelector mod_;
    std::array<StereoSample, 256> hi_buf_{}; // max ratio 256x (8 stadi, Direct 44100 Hz)
    std::vector<double> candidate_l_, candidate_r_;
    std::vector<std::uint8_t> candidate_bits_l_, candidate_bits_r_;
    uint16_t word_l_ = 0, word_r_ = 0;
    unsigned bits_ = 0;
    uint8_t marker_ = 0x05U;
};

} // namespace ca
