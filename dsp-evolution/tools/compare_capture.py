#!/usr/bin/env python3
"""Test di trasparenza dell'ingresso ottico (X-Fi HD): la cattura e' identica al CD?

  1) estrai la traccia dal CD in WAV 16 bit / 44.1 kHz (il riferimento: es. con cdparanoia / EAC)
  2) con ChronAura FERMO:  arecord -D hw:CARD=HD,DEV=1 -c 2 -r 44100 -f S16_LE -d 40 cattura.wav
     mentre il lettore CD riproduce la STESSA traccia (anche da meta' brano)
  3) python3 compare_capture.py riferimento.wav cattura.wav

Esito: IDENTICA bit a bit = scheda trasparente. Altrimenti il rapporto fra campioni e' stato toccato
(guadagno, dither, ricampionamento interno) e nessun lavoro a valle puo' rimediare.
"""
import sys, wave
import numpy as np
from scipy.signal import fftconvolve

def load(p):
    with wave.open(p, "rb") as w:
        assert w.getsampwidth() == 2 and w.getnchannels() == 2, "serve WAV stereo 16 bit"
        assert w.getframerate() == 44100, "serve 44100 Hz (%d)" % w.getframerate()
        return np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").reshape(-1, 2).astype(np.int64)

def offset(ref, cap, start, n):
    seg = cap[start:start + n, 0].astype(np.float64); seg -= seg.mean()
    r = ref[:, 0].astype(np.float64); r = r - r.mean()
    xc = fftconvolve(r, seg[::-1], mode="valid")          # correlazione: indice = posizione del segmento nel riferimento
    k = int(np.argmax(xc))
    cs = np.concatenate([[0.0], np.cumsum(r ** 2)])       # energia di finestra con somma cumulativa (O(N))
    e = float(np.sqrt((seg ** 2).sum() * (cs[k + n] - cs[k])))
    return k - start, float(xc[k] / e) if e > 0 else 0.0   # offset di cap rispetto a ref, correlazione normalizzata

def main(refp, capp):
    ref, cap = load(refp), load(capp)
    n = min(44100 * 2, len(cap) // 6)      # finestre corte: una deriva non le deve "stirare"
    pts = [int(len(cap) * f) for f in (0.05, 0.25, 0.45, 0.65, 0.85)]
    offs = []
    for s in pts:
        if s + n > len(cap): s = max(0, len(cap) - n)
        o, c = offset(ref, cap, s, n); offs.append((s, o, c))
        print("  a %.1f s della cattura: posizione nel riferimento %d (correlazione %.4f)" % (s / 44100, s + o, c))
    if min(c for _, _, c in offs) < 0.4:
        print("ESITO: segnali non corrispondenti (correlazione bassa): traccia/riferimento sbagliato o cattura rumorosa"); return 2
    xs = np.array([s0 / 44100.0 for s0, _, _ in offs]); ys = np.array([o for _, o, _ in offs], dtype=float)
    slope = np.polyfit(xs, ys, 1)[0]                       # campioni di offset per secondo
    d = int(ys.max() - ys.min()); span = xs[-1] - xs[0]
    if d != 0:
        print("  DERIVA: l'offset varia di %d campioni in %.1f s: stima %+.1f ppm (regressione su %d punti)" % (d, span, slope / 44100 * 1e6, len(offs)))
        print("ESITO: NON trasparente (deriva + ricampionamento interno). Le correlazioni cosi' basse sono l'effetto della deriva stessa."); return 1
    o = offs[0][1]; a0 = max(0, -o); b0 = a0 + o
    m = min(len(cap) - a0, len(ref) - b0); a, b = cap[a0:a0 + m], ref[b0:b0 + m]
    same = (a == b).all(axis=1).mean() * 100; diff = np.abs(a - b)
    print("  confronto su %d campioni (%.1f s): identici %.4f %%, differenza max %d LSB, media %.3f LSB" % (m, m / 44100, same, diff.max(), diff.mean()))
    if same == 100.0 and d == 0: print("ESITO: IDENTICA bit a bit -> ingresso ottico TRASPARENTE"); return 0
    g = float((a[:, 0] * b[:, 0]).sum() / max(1, (b[:, 0] ** 2).sum()))
    print("  guadagno stimato %.5f (%.3f dB)" % (g, 20 * np.log10(abs(g) + 1e-12)))
    print("ESITO: NON identica -> la scheda modifica i campioni (ASRC interno / guadagno / dither). Verifica le impostazioni del lettore e della scheda")
    return 1

if __name__ == "__main__":
    if len(sys.argv) != 3: print(__doc__); sys.exit(2)
    sys.exit(main(sys.argv[1], sys.argv[2]))
