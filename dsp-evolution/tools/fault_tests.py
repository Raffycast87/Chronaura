#!/usr/bin/env python3
"""Guasti hardware SIMULATI sul motore reale (scheda audio simulata con tests/fake_alsa):
   busy all'avvio, frequenza rifiutata dal DAC, perdita dell'aggancio S/PDIF, DAC scollegato,
   scritture parziali, overrun di cattura.   python3 tools/fault_tests.py [scenario]"""
import json, os, re, signal, subprocess, sys, time
import numpy as np
os.chdir(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
def flat(s):
    """schema 2 (annidato) -> chiavi usate da questi test"""
    if not s or s.get("schema") != 2: return s or {}
    d, c, p = s["dsp"], s["capture"], s["playback"]
    return {"state": s["engine"]["state"], "locked": d["drift"]["locked"], "clips": d["gain"]["clips"], "out_xruns": p["errors"]["xruns"], "underruns": p["errors"]["input_underruns"],
            "cap_xruns": c["errors"]["xruns"], "cap_timeouts": c["errors"]["timeouts"], "overflows": c["errors"]["overflows"], "fill_avg_ms": d["drift"]["fill_avg_ms"], "ratio_ppm": d["drift"]["ratio_ppm"],
            "cpu_pct": d["cpu_pct"], "max_gap_ms": d["max_gap_ms"], "playback": p["device"], "capture": c["device"], "gain_db": d["gain"]["effective_db"]}

res = []
def check(n, ok, info=""): res.append(bool(ok)); print("[%s] %s%s" % ("PASS" if ok else "FAIL", n, "  " + info if info else ""), flush=True)
CONF = "/tmp/ca_fault.conf"; ST = "/tmp/ca_fault_status.json"
def broadband_snr(seg, fs, f0=1000.0, guard=100.0):
    """SNR a banda larga 20 Hz-20 kHz escludendo +-100 Hz attorno al tono: non dipende dall'ondeggiamento lento del pitch
    (bande laterali FM a pochi Hz) che il controllo di deriva produce per costruzione. Finestra Blackman-Harris."""
    from scipy.signal import windows
    X = np.abs(np.fft.rfft(seg * windows.blackmanharris(len(seg)))) ** 2; f = np.fft.rfftfreq(len(seg), 1 / fs); k = np.argmax(X)
    near = np.abs(f - f[k]) < guard; b = (f > 20) & (f < 20000)
    return 10 * np.log10(X[near].sum() / X[b & ~near].sum())
def run(env_extra, seconds, wait=3, term=True, out="/dev/null", extra="", scan=False):
    open(CONF, "w").write(("" if scan else "capture_device=fake_cap\nplayback_device=fake_dac\n") + "filter=%s\nstatus_file=%s\ndrift_tau_s=8\ncpu_dsp=-1\ncpu_capture=-1\nrt_dsp=0\nrt_capture=0\nwait_devices_sec=%d\n%s" % (os.path.abspath("filters/x8_lin_1024.caf"), ST, wait, extra))
    if os.path.exists(ST): os.remove(ST)
    env = dict(os.environ, FAKE_CAP_PPM="60", FAKE_PLAY_PPM="-40", FAKE_TONE_HZ="1000", FAKE_OUT=out); env.update({k: str(v) for k, v in env_extra.items()})
    log_path = "/tmp/ca_fault_engine_" + str(os.getpid()) + ".log"
    log_file = open(log_path, "w")
    p = subprocess.Popen(["./src/chronaura_fake", "--config", CONF], stdout=log_file, stderr=subprocess.STDOUT, text=True, env=env)
    t0 = time.time(); last = {}
    while time.time() - t0 < seconds and p.poll() is None:
        time.sleep(0.5)
        try: last = flat(json.load(open(ST)))
        except Exception: pass
    if p.poll() is None and term: p.send_signal(signal.SIGTERM)
    try: p.wait(timeout=20)
    except subprocess.TimeoutExpired: p.kill(); p.wait()
    log_file.close()
    o = open(log_path, errors="replace").read()
    return p.returncode, o, last

def s_busy():
    rc, o, st = run({"FAKE_BUSY": 3}, 12, wait=10)
    check("DAC occupato (-EBUSY) per 3 tentativi: riprova da solo e parte", "dispositivi non pronti" in o and "avvio dell'audio" in o and rc == 0, "exit %s; %d avvisi" % (rc, o.count("non pronti")))
def s_rate():
    rc, o, st = run({"FAKE_RATE_MAX": 192000}, 8, wait=3)
    check("DAC che rifiuta 352.8 kHz: errore chiaro, nessun pitch sbagliato, exit 2", rc == 2 and "352800 Hz non supportata" in o, "exit %s" % rc)
def s_unplug():
    rc, o, st = run({"FAKE_UNPLUG_AT": 6}, 14)
    check("DAC scollegato a 6 s (-ENODEV): errore esplicito, exit 2 (systemd lo rilancia)", rc == 2 and "DAC scollegato" in o and "arresto ANOMALO" in o, "exit %s" % rc)
def s_short():
    # Breve ma misurabile: evita il lungo soak che rende il fake driver inutilmente lento.
    rc, o, st = run({"FAKE_SHORT_WRITE": 777}, 4, out="/dev/shm/ca_short.raw", wait=3)
    x = np.memmap("/dev/shm/ca_short.raw", dtype=np.int32, mode="r").reshape(-1, 2)[:, 0].astype(np.float64) / 2 ** 31; fs = 352800
    seg = x[int(0.7 * fs):int(3.8 * fs)]
    d = np.abs(np.diff(seg)).max() / (2 * np.pi * 1000 / fs * 0.5 * 10 ** (-6 / 20))
    sinad = broadband_snr(seg, fs)
    check("scritture parziali (il driver scrive 777 frame per volta): audio continuo e pulito", rc == 0 and st.get("out_xruns") == 0 and d < 1.05 and sinad > 85, "exit %s, xrun %s, salto max %.4fx, SINAD %.1f dB" % (rc, st.get("out_xruns"), d, sinad))
    os.remove("/dev/shm/ca_short.raw")
def s_capxrun():
    rc, o, st = run({"FAKE_CAP_XRUN_AT": 6}, 16)
    check("overrun di cattura: contato, recuperato, il motore continua", rc == 0 and st.get("cap_xruns", 0) >= 1 and st.get("state") in ("running", "prebuffer"), "exit %s, cap_xruns %s, stato %s" % (rc, st.get("cap_xruns"), st.get("state")))
def s_stall():
    rc, o, st = run({"FAKE_CAP_STALL_AT": 8, "FAKE_CAP_STALL_DUR": 3}, 26, out="/dev/shm/ca_stall.raw")
    x = np.memmap("/dev/shm/ca_stall.raw", dtype=np.int32, mode="r").reshape(-1, 2)[:, 0].astype(np.float64) / 2 ** 31; fs = 352800
    a = np.abs(x); quiet = a < 1e-4; idx = np.where(quiet)[0]; idx = idx[idx > fs * 4]; gaps = []
    if len(idx):
        for r in np.split(idx, np.where(np.diff(idx) > fs * 0.002)[0] + 1):
            if len(r) > fs * 0.05: gaps.append((r[0] / fs, len(r) / fs))
    slope = 2 * np.pi * 1000 / fs * 0.5 * 10 ** (-6 / 20); mask = np.ones(len(x) - 1, bool)
    for t, dd in gaps: mask[max(0, int((t - 0.1) * fs)):int((t + dd + 0.1) * fs)] = False
    mask[:int(4 * fs)] = False; dmax = np.abs(np.diff(x))[mask].max() / slope
    ok = rc == 0 and "ingresso a secco" in o and o.count("avvio dell'audio") >= 2 and st.get("out_xruns") == 0 and len(gaps) >= 1 and dmax < 1.05
    check("S/PDIF perde l'aggancio per 3 s: silenzio, nessun xrun del DAC, ripresa con fade-in senza click", ok,
          "exit %s; silenzio %s; xrun DAC %s; salto max fuori dal silenzio %.2fx; stato finale %s" % (rc, ", ".join("%.1fs per %.2fs" % g for g in gaps), st.get("out_xruns"), dmax, st.get("state")))
    os.remove("/dev/shm/ca_stall.raw")


CARDS_A = """ 0 [PCH            ]: HDA-Intel - HDA Intel PCH
                      HDA Intel PCH at 0xf7e30000 irq 27
 2 [E30            ]: USB-Audio - E30
                      Topping E30 at usb-0000:00:14.0-2, high speed
 5 [HD             ]: USB-Audio - Sound Blaster X-Fi HD
                      Creative Technology Ltd Sound Blaster X-Fi HD at usb-0000:00:14.0-3, high speed
"""
CARDS_B = """ 0 [PCH            ]: HDA-Intel - HDA Intel PCH
                      HDA Intel PCH at 0xf7e30000 irq 27
 1 [E30            ]: USB-Audio - E30
                      Topping E30 at usb-0000:00:1d.0-1.4, high speed
 4 [HD             ]: USB-Audio - Sound Blaster X-Fi HD
                      Creative Technology Ltd Sound Blaster X-Fi HD at usb-0000:00:1d.0-1.2, high speed
"""
CARDS_NOE30 = CARDS_A.replace(CARDS_A[CARDS_A.index(" 2 [E30"):CARDS_A.index(" 5 [HD")], "")
def listdev(cards):
    open("/tmp/ca_cards", "w").write(cards)
    open(CONF, "w").write("filter=%s\n" % os.path.abspath("filters/x8_lin_1024.caf"))
    o = subprocess.run(["./src/chronaura_fake", "--config", CONF, "--list"], capture_output=True, text=True, env=dict(os.environ, CHRONAURA_CARDS_FILE="/tmp/ca_cards")).stdout
    g = lambda k: (lambda m: None if (not m or m.group(1).startswith("(")) else m.group(1))(re.search(k + r"\s+-> (\S+)", o)); return (g("cattura"), g("uscita"), o)   # "(non trovata)" = nessun percorso
def start_with_cards(cards, seconds=7, delay_cards=None, wait=15):
    open("/tmp/ca_cards", "w").write(cards if delay_cards is None else delay_cards[0])
    open(CONF, "w").write("filter=%s\nstatus_file=%s\ncpu_dsp=-1\ncpu_capture=-1\nrt_dsp=0\nrt_capture=0\nwait_devices_sec=%d\n" % (os.path.abspath("filters/x8_lin_1024.caf"), ST, wait))
    p = subprocess.Popen(["./src/chronaura_fake", "--config", CONF], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=dict(os.environ, CHRONAURA_CARDS_FILE="/tmp/ca_cards", FAKE_OUT="/dev/null"))
    t0 = time.time(); swapped = False
    while time.time() - t0 < seconds and p.poll() is None:
        time.sleep(0.3)
        if delay_cards and not swapped and time.time() - t0 > delay_cards[1]: open("/tmp/ca_cards", "w").write(cards); swapped = True
    if p.poll() is None: p.send_signal(signal.SIGTERM)
    return p.wait(timeout=20), p.stdout.read()
def s_ports():
    a = listdev(CARDS_A); b = listdev(CARDS_B); c = listdev(CARDS_NOE30)
    check("cambio porta USB: stesse schede ritrovate per nome (indici e percorso USB diversi)", a[:2] == b[:2] == ("hw:CARD=HD,DEV=1", "hw:CARD=E30,DEV=0"), "prima %s, dopo %s" % (a[:2], b[:2]))
    check("'HDA Intel PCH' (scheda interna) non viene scambiata per la X-Fi HD", "PCH" not in (a[0] or ""), "cattura -> %s" % a[0])
    check("E30 scollegato: --list lo dice invece di inventare un percorso", c[1] is None and "non trovata" in c[2], c[2].strip().splitlines()[-1][:90])
    for name, cards in (("porta A", CARDS_A), ("porta B (dopo aver cambiato porta)", CARDS_B)):
        rc, o = start_with_cards(cards)
        check("avvio completo con le schede sulla %s" % name, rc == 0 and "uscita   hw:CARD=E30,DEV=0" in o and "avvio dell'audio" in o, "exit %s" % rc)
def s_hotplug():
    rc, o = start_with_cards(CARDS_A, seconds=14, delay_cards=(CARDS_NOE30, 4.0))
    check("E30 collegato DOPO l'avvio del motore (a 4 s): lo trova da solo e parte", rc == 0 and "nessuna scheda corrisponde a 'E30'" in o and "uscita   hw:CARD=E30,DEV=0" in o and "avvio dell'audio" in o,
          "exit %s; avvisi di attesa %d" % (rc, o.count("non pronti")))

def s_cards():       # elenchi di schede realistici (indirizzo hex della scheda madre con "e30" dentro, webcam "HD Pro", suffissi _1, id generici)
    exp = {"normale": ("hw:CARD=HD,DEV=1", "hw:CARD=E30,DEV=0"), "porte_scambiate": ("hw:CARD=HD,DEV=1", "hw:CARD=E30,DEV=0"),
           "suffissi_webcam": ("hw:CARD=HD_1,DEV=1", "hw:CARD=E30_1,DEV=0"), "senza_e30": ("hw:CARD=HD,DEV=1", None),
           "id_generici": ("hw:CARD=XFiHD,DEV=1", "hw:CARD=Audio,DEV=0"), "vuoto": (None, None)}
    for name, (c, p) in exp.items():
        o = subprocess.run(["./src/chronaura_fake", "--list"], capture_output=True, text=True, env=dict(os.environ, CHRONAURA_CARDS_FILE="tests/cards/%s.txt" % name)).stdout
        gc = re.search(r"cattura\s+-> (\S+)", o).group(1); gp = re.search(r"uscita\s+-> (\S+)", o).group(1)
        gc = None if gc.startswith("(") else gc; gp = None if gp.startswith("(") else gp
        check("elenco schede '%s': cattura=%s uscita=%s (mai la scheda madre PCH)" % (name, c, p), (gc, gp) == (c, p), "ottenuto %s / %s" % (gc, gp))
def s_replug():      # cio' che fa systemd: il motore esce con 2 allo scollegamento, viene rilanciato e trova le schede su indici diversi
    rc1, o1, _ = run({"FAKE_UNPLUG_AT": 5, "CHRONAURA_CARDS_FILE": "tests/cards/normale.txt"}, 12, scan=True)
    rc2, o2, st = run({"CHRONAURA_CARDS_FILE": "tests/cards/porte_scambiate.txt"}, 12, scan=True)
    check("scollegamento USB, riavvio, porte scambiate: exit 2 poi ripartenza sul nuovo percorso", rc1 == 2 and "avvio dell'audio" in o2 and rc2 == 0 and "PCH" not in o2, "1a esecuzione exit %s, 2a exit %s, uscita %s" % (rc1, rc2, st.get("playback")))

S = {"cards": s_cards, "ports": s_ports, "hotplug": s_hotplug, "replug": s_replug, "busy": s_busy, "rate": s_rate, "unplug": s_unplug, "short": s_short, "capxrun": s_capxrun, "stall": s_stall}
if __name__ == "__main__":
    sel = sys.argv[1] if len(sys.argv) > 1 else "all"
    for k, fn in S.items():
        if sel in ("all", k): fn()
    print("\nRISULTATO: %d/%d prove superate" % (sum(res), len(res))); sys.exit(0 if all(res) else 1)
