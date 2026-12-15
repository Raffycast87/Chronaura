#!/usr/bin/env python3
"""Batteria di test con segnali veri sul motore REALE (tests/test_dsp proc), senza hardware.

  python3 tools/signal_battery.py golden|noise|shapes|tones|imd|peaks|eq|all

golden : ogni segnale (rumore bianco/rosa/marrone, quadra, triangolare, sweep, musica sintetica, ...) passa dal
         motore e viene confrontato campione per campione con il calcolo float64 esatto: l'errore deve essere
         solo la quantizzazione a 24 (o 32) bit.
noise  : risposta in frequenza misurata con rumore colorato (densita' spettrale in/out) e reiezione fuori banda.
shapes : risposta al gradino/quadra: overshoot, pre-ringing e post-ringing (lineare vs fase minima).
tones  : linearita' di livello, armoniche e spurie a -1/-20/-60/-80 dBFS su 10 frequenze, con e senza ASRC.
imd    : intermodulazione SMPTE (60 Hz + 7 kHz) e CCIF (19 + 20 kHz).
peaks  : picchi intersample (true peak) e clip.   eq: il Filtro Amir misurato con toni.
"""
import os, subprocess, sys
import numpy as np
from scipy import signal as sg

os.chdir(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, "tools")
import design_filter as df

FS = 44100; ENG = "./tests/test_dsp"; RNG = np.random.default_rng(11)
FILT = {"lin": "filters/x8_lin_1024.caf", "lin4k": "filters/x8_lin_4096.caf", "min": "filters/x8_min_1024.caf", "x16": "filters/x16_lin_2048.caf"}
results = []
def check(name, ok, info=""):
    results.append(bool(ok)); print("[%s] %s%s" % ("PASS" if ok else "FAIL", name, "  " + info if info else ""), flush=True)

def dither16(x):                                  # float [-1,1) -> int16 con TPDF (niente armoniche d'ingresso)
    q = x * 32768.0 + RNG.random(len(x)) - RNG.random(len(x))
    return np.clip(np.round(q), -32768, 32767).astype(np.int16)

def engine(x, filt="lin", drift=0, ratio=1.0, eq="off", gain=-4.0, bits=24, chan=0, tag="b", eq_auto=1):
    x = np.asarray(x, dtype=np.int16); n = len(x); pad = np.zeros(2048, np.int16)
    st = np.stack([np.concatenate([x, pad]), np.concatenate([x, pad])], 1) if x.ndim == 1 else x
    st.astype("<i2").tofile("/tmp/sb_in.raw")
    subprocess.run([ENG, "proc", FILT[filt], "/tmp/sb_in.raw", "/tmp/sb_out.raw", str(drift), str(ratio), eq, str(gain), str(chan), str(bits), str(eq_auto)], check=True, stderr=subprocess.PIPE)
    y = np.fromfile("/tmp/sb_out.raw", dtype=np.int32).astype(np.float64) / 2.0 ** 31
    return y

def reference(x, filt="lin", gain=-4.0):          # calcolo float64 esatto del filtro polifase
    P, L, T, fs_in, _ = df.read_caf(FILT[filt]); xf = np.asarray(x, np.float64) / 32768.0
    y = np.zeros(len(xf) * L)
    for p in range(L): y[p::L] = sg.fftconvolve(xf, P[p])[:len(xf)]
    return y * 10 ** (gain / 20.0), L

def signals(dur=10.0):
    n = int(dur * FS); t = np.arange(n) / FS; s = {}
    def shaped(power):
        X = np.fft.rfft(RNG.normal(size=n)); f = np.fft.rfftfreq(n, 1 / FS); f[0] = f[1]
        y = np.fft.irfft(X / f ** (power / 2.0), n); return y / y.std() * 10 ** (-20 / 20)
    s["rumore bianco"] = dither16(shaped(0)); s["rumore rosa"] = dither16(shaped(1)); s["rumore marrone"] = dither16(shaped(2))
    per = np.arange(n) % 20; s["quadra 2205 Hz"] = np.where(per < 10, 16000, -16000).astype(np.int16)
    s["quadra fs/4 (11025 Hz) fondo scala"] = np.where((np.arange(n) % 4) < 2, 32767, -32768).astype(np.int16)
    tri = 1 - 4 * np.abs((np.arange(n) % 20) / 20.0 - 0.5); s["triangolare 2205 Hz"] = np.round(tri * 16000).astype(np.int16)
    f0, f1 = 20.0, 20000.0; kk = dur / np.log(f1 / f0); s["sweep log 20 Hz-20 kHz"] = dither16(0.5 * np.sin(2 * np.pi * f0 * kk * (np.exp(t / kk) - 1)))
    note = sum(0.12 / h * np.sin(2 * np.pi * 220 * 2 ** (m / 12.0) * h * t + h) for m in (0, 4, 7, 12) for h in range(1, 12))
    env = np.abs(np.sin(2 * np.pi * 1.7 * t)) ** 4; s["musica sintetica + transienti"] = dither16(np.clip(note * env + 0.02 * RNG.normal(size=n), -0.95, 0.95))
    imp = np.zeros(n, np.int16); imp[::4410] = 30000; s["treno d'impulsi"] = imp
    s["DC +0.25 FS"] = np.full(n, 8192, np.int16)
    return s

# ---------------------------------------------------------------------------------------------- golden
def t_golden():
    for filt in ("lin", "min", "x16"):
        for bits in (24, 32):
            worst = 0; name_w = ""
            for name, x in signals(5.0).items():
                if filt != "lin" and name not in ("rumore bianco", "quadra fs/4 (11025 Hz) fondo scala", "sweep log 20 Hz-20 kHz"): continue
                yr, L = reference(x, filt); ye = engine(x, filt, bits=bits)[:len(yr)]
                err = np.abs(ye - yr[:len(ye)]).max() * 2.0 ** (bits - 1)         # in LSB del formato d'uscita
                if err > worst: worst, name_w = err, name
            lim = 3.0 if bits == 24 else 3.0
            check("golden %-4s %d bit: errore massimo vs float64 esatto" % (filt, bits), worst <= lim, "%.2f LSB%d (peggiore: %s); atteso <= %.0f" % (worst, bits, name_w, lim))
    x = signals(5.0)["musica sintetica + transienti"]
    a = engine(x, drift=0, bits=32); b = engine(x, drift=1, ratio=1.0, bits=32); m = min(len(a), len(b)); a, b = a[:m], b[:m]
    check("ASRC a rapporto 1.0 == percorso solo-FIR (24 bit)", np.abs(a - b).max() * 2 ** 31 <= 3, "differenza max %.2f LSB32" % (np.abs(a - b).max() * 2 ** 31))
    d = engine(signals(5.0)["DC +0.25 FS"], bits=32)[8192:-20000]; exp = 0.25 * 10 ** (-4 / 20)
    check("DC: guadagno esatto e nessun offset", abs(d.mean() - exp) < 1e-7, "media %.9f, attesa %.9f" % (d.mean(), exp))
    z = engine(np.zeros(FS * 5, np.int16))[4096:]; check("silenzio: media del dither ~0 (nessun bias di arrotondamento)", abs(z.mean()) * 2 ** 23 < 0.01, "media %.4f LSB24, rms %.3f LSB24" % (z.mean() * 2 ** 23, z.std() * 2 ** 23))
    # crosstalk e polarita'
    st = np.zeros((FS * 3, 2), np.int16); st[:, 0] = dither16(0.5 * np.sin(2 * np.pi * 1000 * np.arange(FS * 3) / FS))
    yl = engine(st, chan=0); yr = engine(st, chan=1)
    xt = 20 * np.log10(np.sqrt(np.mean(yr[8192:-20000] ** 2)) / np.sqrt(np.mean(yl[8192:-20000] ** 2)))
    check("separazione fra i canali (segnale solo a sinistra)", xt < -125, "diafonia %.1f dBc (solo dither/quantizzazione)" % xt)
    imp = np.zeros(2000, np.int16); imp[10] = 20000; y = engine(imp, bits=32); check("polarita' preservata (impulso positivo -> picco positivo)", y[np.argmax(np.abs(y))] > 0)

# ---------------------------------------------------------------------------------------------- rumori colorati
def psd_bands(x, fs, nper):
    f, p = sg.welch(x, fs=fs, nperseg=nper, window="hann"); return f, p
def t_noise():
    n = int(40 * FS); X = signals(40.0)
    for name in ("rumore bianco", "rumore rosa", "rumore marrone"):
        x = X[name]; yo = engine(x, bits=32)
        f1, pin = psd_bands(x.astype(np.float64) / 32768.0, FS, 1 << 16); f2, pout = psd_bands(yo[2048:], FS * 8, 1 << 19)
        edges = [(50, 100), (100, 200), (200, 500), (500, 1000), (1000, 2000), (2000, 5000), (5000, 10000), (10000, 15000), (15000, 19000)]
        dev = []
        for lo, hi in edges:
            a = pin[(f1 >= lo) & (f1 < hi)].sum(); b = pout[(f2 >= lo) & (f2 < hi)].sum(); dev.append(10 * np.log10(b / a) - (-4.0))
        sb = pout[(f2 >= 24100)].mean(); ib = pout[(f2 >= 100) & (f2 < 19000)].mean()
        check("%s: risposta in frequenza (guadagno atteso -4.00 dB)" % name, max(abs(np.array(dev))) < 0.1, "scarto max %.3f dB su 9 bande 50 Hz-19 kHz" % max(abs(np.array(dev))))
        check("%s: reiezione fuori banda (32 bit, >24.1 kHz)" % name, 10 * np.log10(sb / ib) < -120, "%.1f dB rispetto alla densita' in banda" % (10 * np.log10(sb / ib)))

# ---------------------------------------------------------------------------------------------- forme d'onda / ringing
def step_metrics(filt):
    x = np.zeros(4000, np.int16); x[1000:] = 20000
    y = engine(x, filt, bits=32); L = 16 if filt == "x16" else 8; fsout = L * FS
    y = y[:3800 * L] / (20000 / 32768.0 * 10 ** (-4 / 20.0))                 # escludo il fronte di discesa causato dallo zero-padding
    plateau = y[3000 * L - 200:3000 * L + 200].mean()
    c = int(np.argmax(y > 0.5 * plateau)); pre = y[max(0, c - int(0.004 * fsout)):c - int(0.0003 * fsout)]
    post = y[c + int(0.0003 * fsout):c + int(0.004 * fsout)] - plateau
    return dict(pre=np.abs(pre).max() / plateau, over=(y[:c + int(0.001 * fsout)].max() - plateau) / plateau, post=np.abs(post).max() / plateau,
                delay_ms=1e3 * (c - 1000 * L) / fsout, plateau=plateau)
def t_shapes():
    for f in ("lin", "lin4k", "min", "x16"):
        m = step_metrics(f)
        print("   %-6s gradino: pre-ringing %.1e (%.0f dB), overshoot %.1e (%.1f%%), post-ringing max %.1e, ritardo del 50%% %.2f ms" % (f, m["pre"], 20 * np.log10(m["pre"] + 1e-30), m["over"], m["over"] * 100, m["post"], m["delay_ms"]))
        if f.startswith("lin") or f == "x16": check("%s fase lineare: pre-ringing ~ post-ringing (simmetria)" % f, 0.5 < m["pre"] / m["post"] < 2.0, "rapporto %.2f" % (m["pre"] / m["post"]))
        else: check("fase minima: risposta causale che parte al fronte (niente pre-ringing per costruzione), ritardo < 0.2 ms", m["pre"] < 1e-6 and m["delay_ms"] < 0.2, "ritardo %.2f ms; prezzo: overshoot %.0f%%, post-ringing %.1f%%" % (m["delay_ms"], m["over"] * 100, m["post"] * 100))
    # quadra/triangolare in regime: confronto col modello lineare esatto
    for name in ("quadra 2205 Hz", "triangolare 2205 Hz"):
        x = signals(3.0)[name]; yr, _ = reference(x); ye = engine(x, bits=32)[:len(yr)]
        check("%s: forma d'onda == modello lineare esatto" % name, np.abs(ye - yr[:len(ye)]).max() * 2 ** 31 < 3, "errore max %.2f LSB32" % (np.abs(ye - yr[:len(ye)]).max() * 2 ** 31))

# ---------------------------------------------------------------------------------------------- toni
def coherent(f, n):  # frequenza coerente: k cicli esatti in n campioni d'ingresso
    k = max(1, int(round(f * n / FS))); return k, k * FS / n
def tone_run(f, dbfs, filt="lin", drift=0, ratio=1.0, eq="off", gain=-4.0, N=1 << 16):
    k, fc = coherent(f, N); t = np.arange(N + 4096)
    fin = fc / ratio if drift else fc                       # con ASRC la frequenza in uscita e' fin*ratio: la scelgo coerente con la finestra
    x = dither16(10 ** (dbfs / 20) * np.sin(2 * np.pi * fin * t / FS))
    y = engine(x, filt, drift, ratio, eq, gain, bits=32, tag="t")
    L = 8; seg = y[4096 * L: 4096 * L + N * L]; X = np.abs(np.fft.rfft(seg)) * 2 / len(seg)
    return k, X
def spur_excess(X, k, fmax_hz=19500.0, N=1 << 16):
    """massimo eccesso (dB) di una riga sopra il pavimento di rumore locale (mediana mobile), esclusa la fondamentale.
    Per solo rumore gaussiano l'eccesso massimo atteso e' ~12 dB; una riga vera lo supera di molto."""
    from scipy.ndimage import median_filter
    bin_hz = FS / N; hi = int(fmax_hz / bin_hz); Y = X.copy(); Y[0] = Y[1]        # il bin DC (media del segmento) non e' un campione di rumore
    fl = median_filter(Y[:hi], size=401, mode="reflect") + 1e-30
    ex = Y[:hi] / fl; ex[max(0, k - 6):k + 7] = 0; ex[:6] = 0
    j = int(np.argmax(ex)); return 20 * np.log10(ex[j]), j * bin_hz, 20 * np.log10(np.median(fl))
def t_tones():
    freqs = [50, 100, 1000, 3000, 5000, 8000, 10000, 15000, 18000, 19500]
    for dbfs, lim_lv in ((-1, 0.005), (-20, 0.005), (-60, 0.01), (-80, 0.05)):
        lv = []; ex = []; fl = []
        for f in freqs:
            k, X = tone_run(f, dbfs); lv.append(20 * np.log10(X[k]) - (dbfs - 4.0)); e, fh, fdb = spur_excess(X, k); ex.append((e, fh)); fl.append(fdb)
        e, fh = max(ex)
        check("tono %+d dBFS, 10 frequenze 50 Hz-19.5 kHz" % dbfs, max(abs(np.array(lv))) < lim_lv and e < 17,
              "livello: errore max %.4f dB; righe spurie: max %.1f dB sopra il rumore (a %.0f Hz; solo-rumore ~12 dB); pavimento %.0f dBFS/bin" % (max(abs(np.array(lv))), e, fh, np.mean(fl)))
    for ratio in (1.0001, 0.9999):
        w = []
        for f in (1000, 10000, 18000):
            k, X = tone_run(f, -1, drift=1, ratio=ratio); w.append(spur_excess(X, k)[0])
        check("tono -1 dBFS con ASRC (rapporto %.4f): righe spurie" % ratio, max(w) < 17, "max %.1f dB sopra il rumore (1, 10, 18 kHz)" % max(w))

# ---------------------------------------------------------------------------------------------- IMD
def t_imd():
    N = 1 << 17; t = np.arange(N + 4096)
    def run(parts, drift=0, ratio=1.0):
        x = dither16(sum(a * np.sin(2 * np.pi * coherent(f, N)[1] / (ratio if drift else 1.0) * t / FS) for f, a in parts)); y = engine(x, "lin", drift, ratio, bits=32)
        seg = y[4096 * 8:4096 * 8 + N * 8]; return np.abs(np.fft.rfft(seg)) * 2 / len(seg)
    for drift, ratio in ((0, 1.0), (1, 1.0001)):
        X = run([(60, 0.4), (7000, 0.1)], drift, ratio); k1, k2 = coherent(60, N)[0], coherent(7000, N)[0]
        side = np.sqrt(sum(X[k2 + s * k1] ** 2 for n_ in (1, 2, 3, 4) for s in (n_, -n_))) / X[k2]
        check("IMD SMPTE 60 Hz + 7 kHz (4:1)%s" % (" con ASRC" if drift else ""), 20 * np.log10(side) < -100, "%.1f dB" % (20 * np.log10(side)))
        X = run([(19000, 0.25), (20000, 0.25)], drift, ratio); k1, k2 = coherent(19000, N)[0], coherent(20000, N)[0]
        prods = {"f2-f1 (1 kHz)": X[k2 - k1], "2f1-f2 (18 kHz)": X[2 * k1 - k2], "2f2-f1 (21 kHz)": X[2 * k2 - k1]}
        worst = max(prods.values()) / X[k1]
        check("IMD CCIF 19 + 20 kHz%s" % (" con ASRC" if drift else ""), 20 * np.log10(worst) < -100, ", ".join("%s %.1f dBc" % (k, 20 * np.log10(v / X[k1])) for k, v in prods.items()))

# ---------------------------------------------------------------------------------------------- picchi intersample
def true_peak_db(x):
    return 20 * np.log10(np.abs(sg.resample_poly(np.asarray(x, np.float64) / 32768.0, 8, 1, window=("kaiser", 12.0))).max())
def t_peaks():
    n = FS * 6; t = np.arange(n); cases = {}; G = -6.0                          # = default del motore
    cases["onda fs/4 (+3.01 dB intersample)"] = np.where((t % 4) < 2, 32767, -32767).astype(np.int16)
    for per in (5, 7): cases["quadra fondo scala, periodo %d (%.0f Hz)" % (per, FS / per)] = np.where((t % per) < per / 2.0, 32767, -32767).astype(np.int16)
    b_, a_ = sg.butter(2, 0.5)
    for drive in (2, 4):
        z = sg.lfilter(b_, a_, RNG.normal(size=n)); cases["rumore clippato, drive %d (master loud)" % drive] = np.round(np.clip(drive * z / z.std() / 3, -1, 1) * 32767).astype(np.int16)
    for name, x in cases.items():
        tp = true_peak_db(x); y = engine(x, bits=32, gain=G); pk = 20 * np.log10(np.abs(y[2048:-20000]).max())
        check("%s: true peak %+.2f dBTP -> uscita %+.2f dBFS (gain %.0f dB)" % (name, tp, pk, G), pk < -0.05, "margine %.2f dB" % (-pk))
    z = sg.lfilter(b_, a_, RNG.normal(size=n)); x = np.round(np.clip(16 * z / z.std() / 3, -1, 1) * 32767).astype(np.int16)
    y = engine(x, bits=32, gain=G - 6); pk = 20 * np.log10(np.abs(y[2048:-20000]).max()) - (G - 6)
    print("   (informativo) rumore clippato estremo drive 16: true peak %+.2f dBTP, uscita a gain 0 dB %+.2f -> con -6 dB resta %.2f dB %s" % (true_peak_db(x), pk, pk + G, "SOPRA fondo scala: il motore clippa e lo conta" if pk + G > 0 else "sotto"))

# ---------------------------------------------------------------------------------------------- EQ
def t_eq():
    for f in (30, 65, 1000, 2800, 10000, 16000):
        k, fc = coherent(f, 1 << 16)
        e = float(subprocess.run([ENG, "eqmag", repr(fc)], capture_output=True, text=True).stdout)   # risposta analitica dei coefficienti alla frequenza REALE
        kk, X = tone_run(f, -20, eq="amir", gain=0.0); k0, X0 = tone_run(f, -20, eq="off", gain=0.0)
        boost = float(subprocess.run([ENG, "misc", FILT["lin"]], capture_output=True, text=True).stdout.split("boost massimo ")[1].split(" dB")[0])
        g = 20 * np.log10(X[kk] / X0[k0]) + boost                                                   # il gain automatico toglie 'boost' dB: lo ripristino
        check("EQ amir @ %5.2f Hz: motore vs risposta analitica dei coefficienti" % fc, abs(g - e) < 0.01, "misurato %+.3f dB, analitico %+.3f dB" % (g, e))

TESTS = {"golden": t_golden, "noise": t_noise, "shapes": t_shapes, "tones": t_tones, "imd": t_imd, "peaks": t_peaks, "eq": t_eq}
if __name__ == "__main__":
    sel = sys.argv[1] if len(sys.argv) > 1 else "all"
    for k, fn in TESTS.items():
        if sel in ("all", k): print("\n### %s" % k, flush=True); fn()
    print("\nRISULTATO: %d/%d prove superate" % (sum(results), len(results))); sys.exit(0 if all(results) else 1)
