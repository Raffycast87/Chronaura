#!/usr/bin/env python3
"""ChronAura - progetto e verifica del filtro polifase di upsampling.

  design_filter.py design --L 8 --taps-per-phase 128 --atten 140 --phase linear -o filters/x8_lin_1024.caf
  design_filter.py verify filters/x8_lin_1024.caf

Prototipo: sinc con taglio a fs_in/2 e finestra Kaiser. Larghezza di transizione
(Kaiser) = (A-7.95)/(14.36*T) * fs_in, con T = tap per fase: con T=128 e A=140 dB
sono ~3.2 kHz, centrati su 22.05 kHz => banda piatta fino a ~20.5 kHz, stopband
da ~23.6 kHz (la prima immagine di un CD a 20 kHz cade a 24.1 kHz).
Fase minima: opzionale (cepstrum), elimina il pre-ringing ma NON e' a fase lineare.
Formato .caf: "CAF1", 6 x uint32 (versione, L, T, fs_in, fase, 0), L*T double [fase][tap].
"""
import argparse, json, struct, sys
import numpy as np

NFFT = 1 << 20

def kaiser_beta(a):
    if a > 50: return 0.1102 * (a - 8.7)
    if a > 21: return 0.5842 * (a - 21) ** 0.4 + 0.07886 * (a - 21)
    return 0.0

def design_linear(L, T, atten):
    N = L * T
    n = np.arange(N) - (N - 1) / 2.0
    h = np.sinc(n / L) * np.kaiser(N, kaiser_beta(atten))   # taglio a fs_in/2
    return h * (L / h.sum())

def to_min_phase(h, L):
    N = len(h); nfft = 1 << 18
    mag = np.maximum(np.abs(np.fft.fft(h, nfft)), 1e-12)
    c = np.fft.ifft(np.log(mag)).real
    w = np.zeros(nfft); w[0] = 1; w[1:nfft // 2] = 2; w[nfft // 2] = 1
    hm = np.fft.ifft(np.exp(np.fft.fft(c * w))).real[:N]
    return hm * (L / hm.sum())

def polyphase(h, L, T):                       # P[p][t] = h[t*L + p]
    # A polyphase interpolator needs unity DC gain in every branch, not only
    # unity gain for the sum of the prototype. Normalize each branch explicitly
    # so the serialized CAF passes the same deterministic per-phase gate used
    # by the Component Validator (tolerance 1e-6).
    P = np.ascontiguousarray(h.reshape(T, L).T)
    gains = P.sum(axis=1, keepdims=True)
    if not np.isfinite(gains).all() or np.any(np.abs(gains) < 1e-15):
        raise ValueError("polyphase branch has invalid DC gain")
    P = P / gains
    return np.ascontiguousarray(P)

def measure(h, L, fs_in, f_pass=20000.0):
    fs = fs_in * L
    H = np.fft.rfft(h, NFFT); f = np.fft.rfftfreq(NFFT, 1 / fs)
    db = 20 * np.log10(np.abs(H) / L + 1e-30)          # 0 dB = guadagno DC unitario
    pb = f <= f_pass; sb = f >= fs_in - f_pass
    pk = int(np.argmax(np.abs(h)))
    e = h ** 2
    r = dict(
        taps=len(h), fs_out=fs,
        ripple_db=float(db[pb].max() - db[pb].min()),
        gain_at_20k_db=float(db[np.argmin(abs(f - f_pass))]),
        stopband_peak_db=float(db[sb].max()),
        stopband_from_hz=float(fs_in - f_pass),
        peak_index=pk, peak_delay_ms=pk / fs * 1e3,
        energy_before_peak_pct=float(100 * e[:pk].sum() / e.sum()),
        db_at={str(x): float(db[np.argmin(abs(f - x))]) for x in (1000, 10000, 20000, 22050, 24100)})
    return r

def report(r, name=""):
    print("== %s ==" % name)
    print("  tap totali %d, uscita %.1f kHz" % (r["taps"], r["fs_out"] / 1e3))
    print("  ripple 0-20 kHz       : %.5f dB  (a 20 kHz: %+.4f dB)" % (r["ripple_db"], r["gain_at_20k_db"]))
    print("  stopband da %.1f kHz   : %.1f dB (picco)" % (r["stopband_from_hz"] / 1e3, r["stopband_peak_db"]))
    print("  picco risposta a %.2f ms, energia prima del picco %.1f%%" % (r["peak_delay_ms"], r["energy_before_peak_pct"]))

def write_caf(path, P, L, T, fs_in, phase):
    with open(path, "wb") as f:
        f.write(b"CAF1"); f.write(struct.pack("<6I", 1, L, T, fs_in, phase, 0))
        f.write(P.astype("<f8").tobytes())

def read_caf(path):
    with open(path, "rb") as f:
        assert f.read(4) == b"CAF1", "magic errato"
        v, L, T, fs_in, ph, _ = struct.unpack("<6I", f.read(24))
        P = np.frombuffer(f.read(), dtype="<f8").reshape(L, T)
    return P, L, T, fs_in, ph

def main():
    ap = argparse.ArgumentParser(); sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("design")
    d.add_argument("--L", type=int, default=8); d.add_argument("--taps-per-phase", type=int, default=128)
    d.add_argument("--fs-in", type=int, default=44100); d.add_argument("--atten", type=float, default=140.0)
    d.add_argument("--phase", choices=["linear", "minimum"], default="linear"); d.add_argument("-o", required=True)
    v = sub.add_parser("verify"); v.add_argument("file"); v.add_argument("--min-atten", type=float, default=130.0)
    a = ap.parse_args()
    if a.cmd == "design":
        assert a.taps_per_phase % 8 == 0, "tap per fase multiplo di 8"
        h = design_linear(a.L, a.taps_per_phase, a.atten)
        if a.phase == "minimum": h = to_min_phase(h, a.L)
        write_caf(a.o, polyphase(h, a.L, a.taps_per_phase), a.L, a.taps_per_phase, a.fs_in, 0 if a.phase == "linear" else 1)
        r = measure(h, a.L, a.fs_in); report(r, a.o)
        json.dump(r, open(a.o + ".json", "w"), indent=1)
    else:
        P, L, T, fs_in, ph = read_caf(a.file)
        h = P.T.reshape(-1)                      # [t*L+p]
        ps = P.sum(axis=1)
        r = measure(h, L, fs_in); report(r, a.file)
        print("  somma per fase: min %.9f max %.9f" % (ps.min(), ps.max()))
        ok = r["stopband_peak_db"] <= -a.min_atten and r["ripple_db"] < 0.01 and abs(ps - 1).max() < 1e-6
        print("  ESITO:", "OK" if ok else "FALLITO"); sys.exit(0 if ok else 1)

if __name__ == "__main__": main()
