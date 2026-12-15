#!/usr/bin/env python3
"""Verifica completa di ChronAura SENZA hardware (richiede g++, python3, numpy, scipy).
   python3 tools/selftest.py          (circa 3 minuti)
   python3 tools/selftest.py --full   (aggiunge tools/signal_battery.py e tools/fault_tests.py, circa 15 minuti)
Prova: filtri, immagini spettrali, ASRC, simulazione deriva, headroom/dither, e il motore REALE
(thread, prefill, deriva, spegnimento) contro una scheda audio simulata con clock divergenti.
NON prova ALSA vero ne' il tuo hardware: quello si controlla con 'chronaura --list' e il primo avvio."""
import glob, json, os, re, signal, subprocess, sys, time
os.chdir(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
def flat(s):
    """schema 2 (annidato) -> chiavi usate da questi test"""
    if not s or s.get("schema") != 2: return s or {}
    d, c, p = s["dsp"], s["capture"], s["playback"]
    return {"state": s["engine"]["state"], "locked": d["drift"]["locked"], "clips": d["gain"]["clips"], "out_xruns": p["errors"]["xruns"], "underruns": p["errors"]["input_underruns"],
            "cap_xruns": c["errors"]["xruns"], "cap_timeouts": c["errors"]["timeouts"], "overflows": c["errors"]["overflows"], "fill_avg_ms": d["drift"]["fill_avg_ms"], "ratio_ppm": d["drift"]["ratio_ppm"],
            "cpu_pct": d["cpu_pct"], "max_gap_ms": d["max_gap_ms"], "playback": p["device"], "capture": c["device"], "gain_db": d["gain"]["effective_db"]}

PY = sys.executable; ok_all = []
def run(cmd, env=None, timeout=280): return subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=timeout)
def check(name, ok, info=""):
    ok_all.append(bool(ok)); print("[%s] %s%s" % ("PASS" if ok else "FAIL", name, "  " + info if info else ""), flush=True)

r = run(["make", "-C", "src", "clean"]); r = run(["make", "-C", "src", "test", "fake"])
check("compilazione (test_dsp + motore con scheda simulata, zero warning)", r.returncode == 0 and "warning" not in r.stderr, r.stderr[-300:] if r.returncode else "")

for f in sorted(glob.glob("filters/*.caf")):
    r = run([PY, "tools/design_filter.py", "verify", f, "--min-atten", "125"])
    m = re.search(r"stopband da .*?: (-?[\d.]+) dB", r.stdout); rp = re.search(r"ripple 0-20 kHz\s*: ([\d.]+) dB", r.stdout)
    check("filtro %s" % os.path.basename(f), r.returncode == 0, "stopband %s dB, ripple %s dB" % (m.group(1) if m else "?", rp.group(1) if rp else "?"))

r = run([PY, "tools/verify_dsp.py"]); check("immagini spettrali su tono 19 kHz (x8, x16, fase minima; con e senza ASRC)", r.returncode == 0, r.stdout.strip().splitlines()[0][-70:] if r.stdout else r.stderr[-200:])

r = run(["./tests/test_dsp", "asrc", "1.0001"]); errs = [float(x) for x in re.findall(r"Hz:\s+(-?[\d.]+) dB", r.stdout)]
check("ASRC: errore di interpolazione < -150 dB fino a 20 kHz", errs and max(errs) < -150, "peggiore %.1f dB" % max(errs) if errs else "")

for ppm in (200, -300):
    r = run(["./tests/test_dsp", "loop", "filters/x8_lin_1024.caf", str(ppm), "300", "30"])
    mean = float(re.search(r"media ([+-][\d.]+) ppm", r.stdout).group(1)); sd = float(re.search(r"dev.std ([\d.]+)", r.stdout).group(1)); und = int(re.search(r"underrun (\d+)", r.stdout).group(1))
    check("deriva simulata %+d ppm: il controllo converge" % ppm, abs(mean - ppm) < 15 and und == 0, "media %+.1f ppm, dev.std %.1f ppm, underrun %d" % (mean, sd, und))

r = run(["./tests/test_dsp", "misc", "filters/x8_lin_1024.caf"])
check("headroom: onda quadra fs/4 a fondo scala senza clip", "clip 0," in r.stdout, re.search(r"picco [\d.]+ FS", r.stdout).group(0))
check("dither TPDF: silenzio entro +-2 LSB24", "oltre +-2 LSB24: 0" in r.stdout)

env = dict(os.environ, FAKE_CAP_PPM="120", FAKE_PLAY_PPM="-80", FAKE_TONE_HZ="1000", FAKE_OUT="/dev/null")
conf = "/tmp/ca_selftest.conf"; st = "/tmp/ca_selftest_status.json"
open(conf, "w").write("capture_device=fake_cap\nplayback_device=fake_dac\nfilter=%s\nstatus_file=%s\ndrift_tau_s=8\ncpu_dsp=-1\ncpu_capture=-1\nrt_dsp=0\nrt_capture=0\nwait_devices_sec=2\n" % (os.path.abspath("filters/x8_lin_1024.caf"), st))
if os.path.exists(st): os.remove(st)
p = subprocess.Popen(["./src/chronaura_fake", "--config", conf], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env)
time.sleep(32)
try: s = flat(json.load(open(st)))
except Exception as e: s = {}
p.send_signal(signal.SIGTERM); out = p.communicate(timeout=15)[0]
check("motore reale (2 thread, clock +200 ppm di scarto): agganciato, nessun clip", s.get("locked") and s.get("clips") == 0 and s.get("state") == "running",
      "livello %.0f ms, correzione %+.0f ppm, CPU %.1f%%, gap max %.1f ms" % (s.get("fill_avg_ms", 0), s.get("ratio_ppm", 0), s.get("cpu_pct", 0), s.get("max_gap_ms", 0)))
check("motore reale: spegnimento pulito con fade-out e drain (exit 0)", p.returncode == 0 and "arresto pulito" in out, "")
x = re.search(r"xrun uscita (\d+)", out); check("motore reale: nessun xrun in uscita", x and int(x.group(1)) == 0, "(un xrun isolato puo' venire dal jitter del sandbox)" if x and int(x.group(1)) else "")

if "--full" in sys.argv:       # batteria completa di segnali + guasti simulati (altri ~12 minuti)
    for name, cmd in (("canale di controllo del motore (ack, validazione, scambi a caldo, continuita' dell'audio)", [PY, "tools/control_tests.py"]),
                      ("console web (API, autenticazione, kernel, filtri, UI in Node)", [PY, "tools/web_tests.py"]),
                      ("batteria di segnali (rumori colorati, quadre, triangolari, toni, IMD, picchi, EQ, riferimento float64)", [PY, "tools/signal_battery.py", "all"]),
                      ("guasti hardware simulati (busy, frequenza rifiutata, S/PDIF perso, DAC scollegato, scritture parziali, xrun)", [PY, "tools/fault_tests.py", "all"])):
        r = subprocess.run(cmd, capture_output=True, text=True); last = [l for l in r.stdout.splitlines() if l.startswith("RISULTATO")]
        check(name, r.returncode == 0, last[-1] if last else r.stderr[-200:])
print("\nRISULTATO: %d/%d prove superate" % (sum(ok_all), len(ok_all))); sys.exit(0 if all(ok_all) else 1)
