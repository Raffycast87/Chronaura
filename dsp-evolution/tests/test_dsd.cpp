// ChronAura 2.2 - test offline del percorso PCM (352.8 kHz) -> DSD64.
#include "../src/dsd.hpp"
#include "../src/dsp.hpp"
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <numeric>
#include <string>
#include <complex>
#include <vector>

using namespace ca;

int main(int argc, char** argv) {
    if (argc < 2 || argc > 3) { std::fprintf(stderr, "uso: test_dsd <filtro-x8.caf> [dump-bits-interleaved.raw]\n"); return 2; }
    constexpr int fs_in = 352800;
    constexpr int fs_dsd = 2822400;
    constexpr double duration = 0.20;
    constexpr double tone_hz = 1000.0;
    const int n = int(fs_in * duration);
    std::vector<double> l((size_t)n), r((size_t)n);
    for (int i = 0; i < n; ++i) {
        l[(size_t)i] = 0.45 * std::sin(2.0 * PI * tone_hz * i / fs_in);
        r[(size_t)i] = 0.30 * std::sin(2.0 * PI * 431.0 * i / fs_in + 0.31);
    }

    DsdOfflineEncoder enc;
    DsdOfflineResult out;
    std::string err;
    if (!enc.encode(l, r, fs_in, fs_dsd, out, err)) {
        std::fprintf(stderr, "encode: %s\n", err.c_str()); return 1;
    }
    const size_t expected = (size_t)n * 8 + 875; // coda FIR completa: 125 * (1+2+4)
    if (out.left_bits.size() != expected || out.right_bits.size() != expected) {
        std::fprintf(stderr, "lunghezza errata: %zu atteso %zu\n", out.left_bits.size(), expected); return 1;
    }
    for (uint8_t b : out.left_bits) if (b > 1) { std::fprintf(stderr, "bit L non binario\n"); return 1; }
    for (uint8_t b : out.right_bits) if (b > 1) { std::fprintf(stderr, "bit R non binario\n"); return 1; }

    // Scarta il transitorio iniziale e verifica la densità media del bitstream.
    const size_t skip = (size_t)(0.01 * fs_dsd);
    auto density = [](const std::vector<uint8_t>& bits, size_t a, size_t b) {
        const uint64_t ones = std::accumulate(bits.begin() + (ptrdiff_t)a, bits.begin() + (ptrdiff_t)b, uint64_t(0));
        return 2.0 * double(ones) / double(b - a) - 1.0;
    };
    const double dc_l = density(out.left_bits, skip, out.left_bits.size());
    const double dc_r = density(out.right_bits, skip, out.right_bits.size());
    if (std::fabs(dc_l) > 0.015 || std::fabs(dc_r) > 0.015) {
        std::fprintf(stderr, "densita' media inattesa: L %.6f R %.6f\n", dc_l, dc_r); return 1;
    }
    if (out.max_state_l > 64.0 || out.max_state_r > 64.0) {
        std::fprintf(stderr, "stato modulatore oltre limite\n"); return 1;
    }

    // Controllo indipendente del filtro half-band: guadagno, banda audio e reiezione immagini.
    Halfband2x hb;
    const double sum = std::accumulate(hb.taps().begin(), hb.taps().end(), 0.0);
    if (std::fabs(sum - 2.0) > 1e-10) {
        std::fprintf(stderr, "guadagno interpolatore non unitario dopo zero-stuffing: %.12f\n", sum); return 1;
    }
    auto response_db = [&](double cycles_per_output_sample) {
        std::complex<double> hsum(0.0, 0.0);
        for (size_t k = 0; k < hb.taps().size(); ++k)
            hsum += hb.taps()[k] * std::exp(std::complex<double>(0.0, -2.0 * PI * cycles_per_output_sample * double(k)));
        return 20.0 * std::log10(std::abs(hsum) / 2.0);
    };
    const double pass_db = response_db(22000.0 / (2.0 * fs_in));
    const double image_db = response_db((double(fs_in) - 22000.0) / (2.0 * fs_in));
    if (std::fabs(pass_db) > 0.001 || image_db > -100.0) {
        std::fprintf(stderr, "half-band fuori specifica: pass %.6f dB, immagine %.2f dB\n", pass_db, image_db); return 1;
    }

    // Stima della componente fondamentale dopo aver escluso il transitorio iniziale.
    auto tone_amplitude = [&](const std::vector<uint8_t>& bits, double freq) {
        const size_t first = (size_t)(0.01 * fs_dsd);
        const size_t count = bits.size() - first;
        double c = 0.0, s = 0.0;
        for (size_t i = 0; i < count; ++i) {
            const double y = bits[first + i] ? 1.0 : -1.0;
            const double a = 2.0 * PI * freq * double(first + i) / fs_dsd;
            c += y * std::cos(a); s += y * std::sin(a);
        }
        return 2.0 * std::hypot(c, s) / double(count);
    };
    const double amp_l = tone_amplitude(out.left_bits, 1000.0);
    const double amp_r = tone_amplitude(out.right_bits, 431.0);
    if (std::fabs(amp_l - 0.45) > 0.015 || std::fabs(amp_r - 0.30) > 0.015) {
        std::fprintf(stderr, "ampiezza tono non conservata: L %.5f (0.45), R %.5f (0.30)\n", amp_l, amp_r); return 1;
    }



    // Smoke test dei quattro rate: stessa pipeline, fattore d'interpolazione coerente.
    for (int rate : {2822400, 5644800, 11289600, 22579200}) {
        const int ratio = rate / fs_in;
        std::vector<double> dc_l(2048, 0.20), dc_r(2048, -0.15);
        DsdOfflineResult rate_out;
        if (!enc.encode(dc_l, dc_r, fs_in, rate, rate_out, err)) {
            std::fprintf(stderr, "rate %d: %s\n", rate, err.c_str()); return 1;
        }
        const size_t expected_rate = dc_l.size() * (size_t)ratio + (size_t)125 * (ratio - 1);
        if (rate_out.left_bits.size() != expected_rate || rate_out.right_bits.size() != expected_rate) {
            std::fprintf(stderr, "rate %d: lunghezza bitstream non corretta\n", rate); return 1;
        }
        const size_t begin = 2000, end = rate_out.left_bits.size() - 2000;
        const double mean_l = density(rate_out.left_bits, begin, end);
        const double mean_r = density(rate_out.right_bits, begin, end);
        if (std::fabs(mean_l - 0.20) > 0.015 || std::fabs(mean_r + 0.15) > 0.015) {
            std::fprintf(stderr, "rate %d: densita' DC errata L %.5f R %.5f\n", rate, mean_l, mean_r); return 1;
        }
    }
    // Percorso CAF x16: 705.6 kHz -> DSD64 (rapporto 4), per verificare anche il secondo formato CAF.
    std::vector<double> x16_l(1024, 0.10), x16_r(1024, -0.10);
    DsdOfflineResult x16_result;
    if (!enc.encode(x16_l, x16_r, 705600, 2822400, x16_result, err) ||
        x16_result.interpolation_stages != 2 || x16_result.left_bits.size() != 1024 * 4 + 375) {
        std::fprintf(stderr, "percorso CAF x16 -> DSD64 non valido: %s\n", err.c_str()); return 1;
    }
    // Il modulatore deve rifiutare esplicitamente un ingresso oltre il limite di sicurezza.
    DsdModulator2 guard;
    std::vector<double> over(16, 0.95);
    std::vector<uint8_t> rejected;
    double guard_state = 0.0;
    if (guard.process(over, rejected, err, guard_state)) {
        std::fprintf(stderr, "il modulatore ha accettato un ingresso oltre 0.90 FS\n"); return 1;
    }

    if (argc == 3) {
        FILE* dump = std::fopen(argv[2], "wb");
        if (!dump) { std::fprintf(stderr, "impossibile creare dump DSD\n"); return 1; }
        for (size_t i = 0; i < out.left_bits.size(); ++i) {
            const uint8_t pair[2] = {out.left_bits[i], out.right_bits[i]};
            if (std::fwrite(pair, 1, 2, dump) != 2) { std::fclose(dump); std::fprintf(stderr, "errore scrittura dump DSD\n"); return 1; }
        }
        std::fclose(dump);
    }

    // Integrazione reale con il confine DSP di ChronAura: S16/44.1 -> CAF x8 -> double -> DSD64.
    Filter caf;
    if (!caf.load(argv[1], err)) { std::fprintf(stderr, "CAF: %s\n", err.c_str()); return 1; }
    if (caf.fs_in != 44100 || caf.L != 8) {
        std::fprintf(stderr, "il test d'integrazione richiede un CAF 44.1 kHz / x8\n"); return 1;
    }
    DspParams params;
    params.bits = 32; params.drift = false; params.eq = "off"; params.gain_db = 0.0;
    params.seed = 0x22334455;
    Dsp dsp;
    if (!dsp.init(caf, params, err)) { std::fprintf(stderr, "DSP init: %s\n", err.c_str()); return 1; }
    dsp.force_gain(1.0);
    const int source_frames = int(caf.fs_in * duration);
    std::vector<double> pcm_dsp_l, pcm_dsp_r;
    std::vector<int16_t> pcm_in((size_t)2 * Dsp::B_MAX);
    std::vector<double> pcm_out((size_t)2 * dsp.max_out());
    for (int offset = 0; offset < source_frames; offset += Dsp::B_MAX) {
        const int count = std::min(Dsp::B_MAX, source_frames - offset);
        for (int i = 0; i < count; ++i) {
            const int idx = offset + i;
            pcm_in[(size_t)2 * i] = (int16_t)std::lrint(0.45 * 32767.0 * std::sin(2.0 * PI * 1000.0 * idx / caf.fs_in));
            pcm_in[(size_t)2 * i + 1] = (int16_t)std::lrint(0.30 * 32767.0 * std::sin(2.0 * PI * 431.0 * idx / caf.fs_in + 0.31));
        }
        const int produced = dsp.process_double(pcm_in.data(), count, pcm_out.data());
        for (int i = 0; i < produced; ++i) {
            pcm_dsp_l.push_back(pcm_out[(size_t)2 * i]);
            pcm_dsp_r.push_back(pcm_out[(size_t)2 * i + 1]);
        }
    }
    DsdOfflineResult integrated;
    if (!enc.encode(pcm_dsp_l, pcm_dsp_r, caf.fs_in * caf.L, fs_dsd, integrated, err)) {
        std::fprintf(stderr, "integrazione DSP->DSD: %s\n", err.c_str()); return 1;
    }
    if (integrated.left_bits.size() != pcm_dsp_l.size() * 8 + 875) {
        std::fprintf(stderr, "numero bit errato nell'integrazione DSP->DSD\n"); return 1;
    }
    if (integrated.max_state_l > 64.0 || integrated.max_state_r > 64.0) {
        std::fprintf(stderr, "stato modulatore non stabile nell'integrazione DSP->DSD\n"); return 1;
    }

    std::printf("PASS: DSD64 %d -> %d Hz, %d stadi, %zu bit/canale; densita' L %.6f R %.6f; tono L %.4f R %.4f; half-band pass %.5f dB / immagini %.1f dB; stato max %.3f / %.3f; ritardo FIR %d campioni; integrazione DSP->DSD %zu bit/canale; smoke DSD64/128/256/512 e CAF x16 PASS\n",
                fs_in, fs_dsd, out.interpolation_stages, out.left_bits.size(), dc_l, dc_r,
                amp_l, amp_r, pass_db, image_db, out.max_state_l, out.max_state_r, out.group_delay_output_samples, integrated.left_bits.size());
    return 0;
}
