#!/usr/bin/env python3
"""Verifica del nucleo DSP: immagini spettrali su tono reale (16 bit in -> 24 bit out)."""
import subprocess, sys, numpy as np
from scipy.signal import windows
T = "./tests/test_dsp"
def tone(filt, hz, eq="off", drift=0):
    subprocess.run([T, "tone", filt, str(hz), eq, str(drift), "/tmp/tone.raw"], check=True, stderr=subprocess.DEVNULL)
    x = np.fromfile("/tmp/tone.raw", dtype=np.int32).astype(np.float64) / 2**31
    return x
def analyse(filt, hz, L, fs_in=44100, drift=0):
    x = tone(filt, hz, "off", drift); fs = fs_in * L
    w = windows.blackmanharris(len(x)); X = np.abs(np.fft.rfft(x * w)); X /= X.max()
    db = 20 * np.log10(X + 1e-30); f = np.fft.rfftfreq(len(x), 1 / fs); k = np.argmax(X)
    out = {}
    for name, lo, hi in (("prima immagine", fs_in - hz - 150, fs_in - hz + 150), ("zona 23.6k-fs/2", 23600, fs / 2)):
        m = (f >= lo) & (f <= hi); out[name] = (db[m].max(), f[m][np.argmax(db[m])])
    m = (f > 100) & (f < 20000) & (abs(f - f[k]) > 300); out["rumore 0.1-20k"] = (db[m].max(), f[m][np.argmax(db[m])])
    return out
ok = True
for filt, L in (("filters/x8_lin_1024.caf", 8), ("filters/x16_lin_2048.caf", 16), ("filters/x8_min_1024.caf", 8)):
    for drift in (0, 1):
        r = analyse(filt, 19000, L, drift=drift)
        print("%-28s drift=%d | " % (filt, drift) + " | ".join("%s %.1f dBc" % (n, v[0]) for n, v in r.items()))
        # il limite e' il rumore di quantizzazione a 16 bit dell'ingresso (~ -92 dBc), non il filtro
        ok &= r["prima immagine"][0] < -85 and r["zona 23.6k-fs/2"][0] < -85
print("ESITO:", "OK" if ok else "FALLITO"); sys.exit(0 if ok else 1)
