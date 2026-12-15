#!/usr/bin/env python3
"""Test del canale di controllo del motore (status.json schema 2 + file di controllo con conferma), con scheda audio simulata.
   Verifica: campi dello stato e loro valori, ogni comando con la sua conferma (ack), valori non validi rifiutati, filtro che richiede
   riavvio rifiutato, protezione dai replay, e continuita' dell'audio durante le modifiche a caldo.   python3 tools/control_tests.py"""
import json, os, signal, subprocess, sys, time
import numpy as np
os.chdir(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
RUN = "/tmp/ca_ct"; ST = RUN + "/status.json"; CT = RUN + "/control"; OUT = "/dev/shm/ca_ctl.raw"; CONF = RUN + "/test.conf"
res = []
def check(n, ok, info=""): res.append(bool(ok)); print("[%s] %s%s" % ("PASS" if ok else "FAIL", n, "  " + info if info else ""), flush=True)
def status():
    try: return json.load(open(ST))
    except Exception: return None
def wait_status(pred, timeout=8.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        s = status()
        if s and pred(s): return s
        time.sleep(0.15)
    return status()
_seq = [int(time.time() * 1000)]
EVENTS = []; T0 = [0.0]
def send(cmd, value="", seq=None, timeout=6.0):
    if seq is None: _seq[0] += 1; seq = _seq[0]
    EVENTS.append((time.time() - T0[0], "%s=%s" % (cmd, value)))
    tmp = CT + ".tmp"; open(tmp, "w").write("seq=%d\ncmd=%s\nvalue=%s\n" % (seq, cmd, value)); os.replace(tmp, CT)
    s = wait_status(lambda s: s["control"]["last_ack"]["seq"] == seq, timeout)
    return s["control"]["last_ack"] if s and s["control"]["last_ack"]["seq"] == seq else None
def g(s, *path):
    for p in path: s = s[p]
    return s

os.makedirs(RUN, exist_ok=True)
for f in (ST, CT): 
    if os.path.exists(f): os.remove(f)
open(CONF, "w").write("capture_device=fake_cap\nplayback_device=fake_dac\nfilter=%s\nstatus_file=%s\ndrift_tau_s=8\ncpu_dsp=-1\ncpu_capture=-1\nrt_dsp=0\nrt_capture=0\nwait_devices_sec=3\ngain_db=-6\neq=off\n" % (os.path.abspath("filters/x8_lin_1024.caf"), ST))
env = dict(os.environ, FAKE_CAP_PPM="60", FAKE_PLAY_PPM="-40", FAKE_TONE_HZ="1000", FAKE_OUT=OUT)
T0[0] = time.time()
p = subprocess.Popen(["./src/chronaura_fake", "--config", CONF], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env)
try:
    s = wait_status(lambda s: s["engine"]["state"] == "running" and s["dsp"]["drift"]["locked"], 40)
    t_start = time.time()
    # ------------------------------------------------------------------ stato: campi e valori
    cap, pl, d = s["capture"], s["playback"], s["dsp"]
    check("stato schema 2: sezioni presenti", all(k in s for k in ("engine", "capture", "dsp", "playback", "latency", "alsa_last_error", "control", "startup")) and s["schema"] == 2)
    check("ingresso: formato negoziato e dispositivo", cap["negotiated"]["rate"] == 44100 and cap["negotiated"]["format"] == "S16_LE" and cap["negotiated"]["channels"] == 2 and cap["device"] == "fake_cap", str(cap["negotiated"]))
    check("uscita: formato negoziato e dispositivo", pl["negotiated"]["rate"] == 352800 and pl["negotiated"]["format"] == "S32_LE" and pl["device"] == "fake_dac", str(pl["negotiated"]))
    pk = cap["measured"]["peak_dbfs"]
    check("picco d'INGRESSO misurato sui campioni catturati: -6.02 dBFS per canale (tono 0.5 FS)", all(abs(x + 6.02) < 0.15 for x in pk), "L %.2f R %.2f dBFS" % tuple(pk))
    po = pl["measured"]["peak_dbfs"]
    check("picco d'USCITA sui campioni quantizzati: ~-12 dBFS (ingresso -6 + gain -6)", all(abs(x + 12.0) < 0.6 for x in po), "L %.2f R %.2f dBFS" % tuple(po))
    check("flusso attivo != dispositivo presente: segnale presente, nessun silenzio digitale", cap["measured"]["digital_silence"] is False and cap["measured"]["last_signal_age_s"] is not None and cap["measured"]["last_signal_age_s"] < 1.5)
    check("guadagno: configurato = manuale = effettivo = -6 dB, fattore lineare 0.5012", g(d, "gain", "configured_db") == -6 and g(d, "gain", "effective_db") == -6 and abs(g(d, "gain", "linear") - 0.50119) < 1e-4)
    check("filtro: nome, 8x, 128 tap/fase, 1024 totali, lineare, ritardo ~1.45 ms (calcolato)", d["filter"]["name"] == "x8_lin_1024.caf" and d["filter"]["oversampling"] == 8 and d["filter"]["taps_per_phase"] == 128 and d["filter"]["phase"] == "lineare" and abs(d["filter"]["delay_ms"] - 1.448) < 0.01, str(d["filter"]["delay_ms"]))
    e = d["eq"]
    check("EQ: profilo caricato ma NON attivo; 4 bande; curva a 96 punti calcolata dai coefficienti; posizione dichiarata", e["loaded"] and not e["active"] and len(e["bands"]) == 4 and len(e["curve"]["db"]) == 96 and "prima del sovracampionamento" in e["position"])
    i = np.argmin(abs(np.array(e["curve"]["f_hz"]) - 2800)); check("EQ: la curva caricata ha il picco di +2.5 dB a 2.8 kHz", abs(e["curve"]["db"][i] - 2.5) < 0.2, "%.2f dB a %.0f Hz" % (e["curve"]["db"][i], e["curve"]["f_hz"][i]))
    check("latenza: componenti misurate (anello, coda DAC) e calcolata (filtro)", s["latency"]["ring_ms"] > 100 and s["latency"]["dac_queue_ms"] is not None and s["latency"]["total_ms"] > 200, str(s["latency"]))
    # ------------------------------------------------------------------ comandi a caldo
    a = send("gain_db", "-3"); s = wait_status(lambda s: abs(g(s, "dsp", "gain", "effective_db") + 3) < 0.01, 4); time.sleep(1.2); s = status()
    check("gain -3 dB: conferma + gain effettivo + picco d'uscita sale di 3 dB", a and a["ok"] and abs(g(s, "dsp", "gain", "effective_db") + 3) < 0.01 and all(abs(x + 9.0) < 0.6 for x in g(s, "playback", "measured", "peak_dbfs")), "ack: %s | peak out %s" % (a and a["message"], g(s, "playback", "measured", "peak_dbfs")))
    a = send("eq", "amir"); time.sleep(1.2); s = status()
    check("EQ attivato: conferma, active=true, gain effettivo -3 - 2.5 = -5.5 dB (auto-headroom SI SOMMA al manuale)", a and a["ok"] and g(s, "dsp", "eq", "active") and abs(g(s, "dsp", "gain", "effective_db") + 5.5) < 0.02 and abs(g(s, "dsp", "gain", "eq_auto_db") + 2.5) < 0.02, "eff %.2f, auto %.2f" % (g(s, "dsp", "gain", "effective_db"), g(s, "dsp", "gain", "eq_auto_db")))
    a = send("eq_auto", "off"); time.sleep(1.0); s = status()
    check("compensazione automatica disattivata: gain effettivo torna -3.0 dB con EQ ancora attivo", a and a["ok"] and g(s, "dsp", "eq", "active") and abs(g(s, "dsp", "gain", "effective_db") + 3.0) < 0.02)
    a = send("eq_auto", "on"); a2 = send("eq", "off"); time.sleep(1.0); s = status()
    check("EQ disattivato: active=false, gain effettivo -3.0", a2 and a2["ok"] and not g(s, "dsp", "eq", "active") and abs(g(s, "dsp", "gain", "effective_db") + 3.0) < 0.02)
    a = send("filter", "x8_lin_4096.caf"); time.sleep(1.2); s = status()
    check("filtro x8_lin_4096: scambio a caldo, nome/tap/ritardo aggiornati nello stato", a and a["ok"] and g(s, "dsp", "filter", "name") == "x8_lin_4096.caf" and g(s, "dsp", "filter", "taps_per_phase") == 512 and abs(g(s, "dsp", "filter", "delay_ms") - 5.8) < 0.1, "%s, %d tap/fase, %.2f ms" % (g(s, "dsp", "filter", "name"), g(s, "dsp", "filter", "taps_per_phase"), g(s, "dsp", "filter", "delay_ms")))
    a = send("filter", "x8_min_1024.caf"); time.sleep(1.2); s = status()
    check("filtro x8_min_1024: fase minima, ritardo < 0.5 ms", a and a["ok"] and g(s, "dsp", "filter", "phase") == "minima" and g(s, "dsp", "filter", "delay_ms") < 0.5, "%s, %.3f ms" % (g(s, "dsp", "filter", "phase"), g(s, "dsp", "filter", "delay_ms")))
    a = send("filter", "x8_lin_1024.caf"); time.sleep(1.0)
    a = send("filter", "x16_lin_2048.caf"); s = status()
    check("filtro 16x (cambia la frequenza d'uscita): RIFIUTATO con 'restart_required' e il filtro in uso non cambia", a and not a["ok"] and a["code"] == "restart_required" and g(s, "dsp", "filter", "name") == "x8_lin_1024.caf", a and a["message"][:95])
    # ------------------------------------------------------------------ valori non validi
    bad = [("gain_db", "3"), ("gain_db", "-30"), ("gain_db", "abc"), ("gain_db", "nan"), ("gain_db", ""), ("eq", "foo"), ("eq_auto", "maybe"), ("filter", "../../etc/passwd"), ("filter", "a/b.caf"), ("filter", "x.wav"), ("filter", ".caf"), ("filter", "x8..caf"), ("reboot", "1")]
    rej = []; before = status()["dsp"]["gain"]["manual_db"]
    for c, v in bad:
        a = send(c, v); rej.append((c, v, a and not a["ok"] and a["code"] in ("invalid", "unknown")))
    check("13 valori/comandi non validi: tutti rifiutati dal motore (anche se il telecomando fosse aggirato)", all(r[2] for r in rej) and status()["dsp"]["gain"]["manual_db"] == before, "; ".join("%s=%r" % (c, v) for c, v, ok in rej if not ok) or "nessuna eccezione")
    a = send("filter", "inesistente.caf"); check("filtro inesistente: errore di caricamento esplicito", a and not a["ok"] and a["code"] == "load_failed", a and a["message"])
    # replay: stesso seq con valore diverso non deve essere riapplicato
    s0 = status(); sq = s0["control"]["last_ack"]["seq"]; tmp = CT + ".tmp"; open(tmp, "w").write("seq=%d\ncmd=gain_db\nvalue=-12\n" % sq); os.replace(tmp, CT); time.sleep(1.0)
    check("replay (stesso seq) ignorato", status()["dsp"]["gain"]["manual_db"] == before)
    # azzeramento picchi massimi
    a = send("hold_reset"); s = status(); time.sleep(1.0); s2 = status()
    check("azzeramento picchi massimi: conferma e i massimi ripartono dal segnale corrente", a and a["ok"] and max(g(s2, "dsp", "gain", "hold_out_dbfs")) < -5, "hold uscita %s" % g(s2, "dsp", "gain", "hold_out_dbfs"))
    # ------------------------------------------------------------------ nessun errore generato dalle modifiche
    s = status(); err = s["capture"]["errors"]["xruns"] + s["playback"]["errors"]["xruns"] + s["playback"]["errors"]["input_underruns"]
    check("nessun xrun / underrun durante tutte le modifiche a caldo, nessun clip", err == 0 and g(s, "dsp", "gain", "clips") == 0, "xrun+underrun %d, clip %d" % (err, g(s, "dsp", "gain", "clips")))
finally:
    p.send_signal(signal.SIGTERM)
    try: out = p.communicate(timeout=20)[0]
    except subprocess.TimeoutExpired: p.kill(); out = ""
check("arresto pulito dopo i comandi (exit 0)", p.returncode == 0 and "arresto pulito" in out)

# ---------------------------------------------------------------------- continuita' dell'audio sul flusso realmente consegnato
BADW = []
fs = 352800.0; x = np.memmap(OUT, dtype=np.int32, mode="r").reshape(-1, 2)[:, 0].astype(np.float64) / 2 ** 31
w = int(0.005 * fs); n = (len(x) - 1) // w; bad_hi = bad_lo = 0; worst_hi = worst_lo = 0.0
d = np.abs(np.diff(x[:n * w + 1]))
# Per y = f(t)*A*sin(wt) la derivata contiene anche f'(t)*A*sin: vicino a inizio/fine di una dissolvenza (ampiezza locale << A) il rapporto
# "salto / pendenza del tono a quell'ampiezza" supera 1 PER COSTRUZIONE (~0.008/x per la smoothstep di 40 ms), senza alcuna discontinuita'.
# Quindi: tono udibile (>= -30 dBFS) soglia stretta 1.08x; code di dissolvenza soglia 1.6x (il vecchio difetto da avvio a freddo dava 6x).
for k in range(int(8 * fs) // w, n):
    seg = x[k * w:(k + 1) * w + 1]; A = np.abs(seg).max()
    if A < 3e-4: continue                                    # finestre in silenzio
    r = d[k * w:(k + 1) * w].max() / (2 * np.pi * 1000 / fs * A)
    if A >= 0.03: worst_hi = max(worst_hi, r); bad_hi += r > 1.08
    else: worst_lo = max(worst_lo, r); bad_lo += r > 1.6
    if (A >= 0.03 and r > 1.08) or (A < 0.03 and r > 1.6): BADW.append((k * w / fs, r, A))
check("continuita' dell'audio durante gain/EQ/filtro/azzeramenti: nessun salto oltre la pendenza del tono", bad_hi == 0 and bad_lo == 0,
      "tono udibile (>=-30 dBFS): max %.3fx (soglia 1.08); code di dissolvenza: max %.2fx (soglia 1.6, include il termine analitico della dissolvenza)" % (worst_hi, worst_lo))
if BADW:
    print("   finestre oltre 1.08x (tempo file s, rapporto, ampiezza FS):", [(round(t, 2), round(r, 2), round(a, 4)) for t, r, a in BADW[:8]])
    print("   comandi (tempo dal lancio s):", [(round(t, 1), c) for t, c in EVENTS])
else: os.remove(OUT)
print("\nRISULTATO: %d/%d prove superate" % (sum(res), len(res))); sys.exit(0 if all(res) else 1)
