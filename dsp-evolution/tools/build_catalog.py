#!/usr/bin/env python3
"""Genera filters/catalog.json: caratteristiche MISURATE di ogni filtro .caf, legate allo sha256 del file.
La Web UI mostra queste metriche solo se lo sha256 del file installato coincide: se il file cambia, le metriche diventano N/D.

Headroom consigliato (metodo, dichiarato anche nel catalogo):
  - limite assoluto: norma L1 delle fasi (nessun segnale entro +-FS puo' superarlo; irrealistico per audio)
  - picco 'master loud': massimo, misurato con il MOTORE REALE, fra onde quadre a fondo scala di molti periodi e rumore clippato (drive 2 e 4)
  - picco 'estremo': rumore clippato duro (drive 16), indicato a parte
  - consigliato = -(picco master loud + 0.5 dB di margine), arrotondato per eccesso a 0.5 dB, separatamente per EQ spento e acceso.
Segnali di TEST, non musica: la verifica con musica vera si fa in ascolto con i picchi massimi (peak-hold) e il contatore di clip della UI."""
import hashlib, json, os, sys, time
import numpy as np
from scipy import signal as sg
os.chdir(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, "tools"); sys.argv = sys.argv[:1]
import design_filter as df, signal_battery as sb

GAIN = -12.0                      # gain di misura (evita il clip del quantizzatore, poi si riporta a 0 dB)
def peaks_for(path, eq):
    sb.FILT["_c"] = path; res = {}
    sq = []
    for per in list(range(4, 25)) + [32, 48, 64]:
        t = np.arange(sb.FS); x = np.where((t % per) < per / 2.0, 32767, -32767).astype(np.int16)
        y = sb.engine(x, "_c", bits=32, gain=GAIN, eq=eq, eq_auto=0); sq.append(20 * np.log10(np.abs(y[4096:-20000]).max()) - GAIN)
    b_, a_ = sg.butter(2, 0.5); nz = {}
    for drive in (2, 4, 16):
        z = sg.lfilter(b_, a_, np.random.default_rng(5).normal(size=sb.FS * 3)); x = np.round(np.clip(drive * z / z.std() / 3, -1, 1) * 32767).astype(np.int16)
        y = sb.engine(x, "_c", bits=32, gain=GAIN, eq=eq, eq_auto=0); nz[drive] = 20 * np.log10(np.abs(y[4096:-20000]).max()) - GAIN
    loud = max(max(sq), nz[2], nz[4])
    return dict(square_worst_db=round(max(sq), 2), noise_drive2_db=round(nz[2], 2), noise_drive4_db=round(nz[4], 2), loud_masters_db=round(loud, 2), extreme_db=round(nz[16], 2),
                recommended_effective_gain_db=-float(np.ceil((loud + 0.5) / 0.5) * 0.5))

def step_metrics(h, L, fs_in):
    fso = fs_in * L; xs = np.zeros(3000 * L); xs[500 * L::L] = 1.0; st = np.convolve(xs, h)[:2900 * L]; st /= st[2400 * L - 200:2400 * L + 200].mean()
    c = int(np.argmax(st > 0.5)); pre = np.abs(st[c - int(0.004 * fso):c - int(0.0003 * fso)]).max(); post = np.abs(st[c + int(0.0003 * fso):c + int(0.004 * fso)] - 1).max()
    return dict(overshoot_pct=round(float((st[:c + int(0.001 * fso)].max() - 1) * 100), 1), pre_ringing_db=round(float(20 * np.log10(pre + 1e-30)), 1), post_ringing_db=round(float(20 * np.log10(post + 1e-30)), 1))

cat = {"generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "gain_measure_db": GAIN, "filters": {},
       "method": __doc__.split("Headroom consigliato (metodo, dichiarato anche nel catalogo):")[1].strip()}
for fn in sorted(os.listdir("filters")):
    if not fn.endswith(".caf"): continue
    path = os.path.join("filters", fn); raw = open(path, "rb").read(); P, L, T, fs_in, ph = df.read_caf(path); h = P.T.reshape(-1)
    meas = df.measure(h, L, fs_in); idx = np.arange(len(h)); delay = float((idx * h ** 2).sum() / (h ** 2).sum() / (fs_in * L) * 1e3)
    cat["filters"][fn] = dict(sha256=hashlib.sha256(raw).hexdigest(), size=len(raw), oversampling=L, taps_per_phase=T, total_taps=L * T, phase="minima" if ph else "lineare",
        fs_in=fs_in, fs_out=fs_in * L, delay_ms=round(delay, 3), delay_src="calcolato dai coefficienti (baricentro dell'energia)",
        design=dict(stopband_peak_db=round(meas["stopband_peak_db"], 1), stopband_from_hz=meas["stopband_from_hz"], ripple_db_0_20k=round(meas["ripple_db"], 5), gain_at_20k_db=round(meas["gain_at_20k_db"], 4), src="calcolato dai coefficienti (FFT 2^20)"),
        step=dict(step_metrics(h, L, fs_in), src="modello esatto del filtro (coincide col motore a 0.5 LSB32), gradino a 44.1 kHz"),
        peak=dict(l1_bound_db=round(float(20 * np.log10(np.abs(P).sum(axis=1).max())), 2), eq_off=peaks_for(path, "off"), eq_amir=peaks_for(path, "amir"), src="MISURATO con il motore su segnali di test sintetici"))
    print("%-20s ritardo %.3f ms | stopband %.1f dB | consigliato: EQ off %.1f dB, EQ amir %.1f dB (effettivi)" % (fn, delay, meas["stopband_peak_db"], cat["filters"][fn]["peak"]["eq_off"]["recommended_effective_gain_db"], cat["filters"][fn]["peak"]["eq_amir"]["recommended_effective_gain_db"]), flush=True)
json.dump(cat, open("filters/catalog.json", "w"), indent=1, ensure_ascii=False)
print("scritto filters/catalog.json")
