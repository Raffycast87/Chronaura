#!/usr/bin/env python3
"""Stress DSD256 candidates through the real CAF x8/x16 -> halfband -> modulator -> DoP256 path.

The C++ runner is built separately for the target VM42 ISA (SSE4.2, no AVX/FMA).
This script is an offline test driver; it does not require ALSA or audio hardware.
"""
from __future__ import annotations
import argparse, json, math, os, re, subprocess, sys, time
from pathlib import Path
import numpy as np
from scipy import signal as sg

ROOT = Path(__file__).resolve().parents[1]
RUNNER = ROOT / "experiments" / "dsd_signal_lab"
FS0 = 44100
FS_DSD = 11289600
PROFILES = ["ca.ref.05", "ca.temporal.07", "ca.dynamic.05", "ca.multistage.32", "ca.feedback.05"]


def read_caf(path: Path):
    import struct
    with path.open("rb") as f:
        if f.read(4) != b"CAF1": raise ValueError(f"bad CAF header: {path}")
        version, L, T, fs_in, phase, _ = struct.unpack("<6I", f.read(24))
        P = np.frombuffer(f.read(), dtype="<f8").copy().reshape(L, T)
    if version != 1 or fs_in != FS0: raise ValueError(f"unexpected CAF metadata: {path}")
    return P, L, T, fs_in, phase


def shaped_noise(n: int, alpha: float, seed: int, rms: float = 0.14):
    rng = np.random.default_rng(seed)
    z = rng.normal(size=n)
    X = np.fft.rfft(z)
    f = np.fft.rfftfreq(n, 1.0 / FS0)
    floor = 25.0 if alpha >= 1.8 else 1.0
    shaped = X / np.maximum(f, floor) ** (alpha / 2.0)
    shaped[f > 20000.0] = 0.0
    shaped[0] = 0.0
    y = np.fft.irfft(shaped, n)
    y *= rms / max(float(np.sqrt(np.mean(y * y))), 1e-15)
    return np.clip(y, -0.48, 0.48)


def harmonic_wave(n: int, kind: str, f0: float = 1000.0, peak: float = 0.5):
    t = np.arange(n, dtype=np.float64) / FS0
    y = np.zeros(n, dtype=np.float64)
    max_h = int(20000.0 // f0)
    if kind == "square":
        for h in range(1, max_h + 1, 2): y += np.sin(2*np.pi*f0*h*t) / h
    elif kind == "triangle":
        for j, h in enumerate(range(1, max_h + 1, 2)):
            y += ((-1.0) ** j) * np.sin(2*np.pi*f0*h*t) / (h*h)
    elif kind == "saw":
        for h in range(1, max_h + 1): y += ((-1.0) ** (h+1)) * np.sin(2*np.pi*f0*h*t) / h
    else: raise ValueError(kind)
    y *= peak / max(float(np.max(np.abs(y))), 1e-15)
    return y


def make_segments(duration: float):
    n = int(round(duration * FS0))
    t = np.arange(n, dtype=np.float64) / FS0
    rng = np.random.default_rng(20261106)
    items = []
    def add(name, x, tone_hz=None, tone_amp=None, expected_mean=None, stress=False):
        x = np.asarray(x, dtype=np.float64)
        if len(x) != n: raise ValueError((name, len(x), n))
        items.append({"name": name, "x": x, "tone_hz": tone_hz, "tone_amp": tone_amp,
                      "expected_mean": expected_mean, "stress": stress})
    add("silence", np.zeros(n))
    add("DC +0.10", np.full(n, 0.10), expected_mean=0.10)
    add("DC -0.10", np.full(n, -0.10), expected_mean=-0.10)
    add("sine 1kHz -60dBFS", 10**(-60/20)*np.sin(2*np.pi*1000*t), 1000.0, 10**(-60/20))
    add("sine 1kHz -20dBFS", 0.1*np.sin(2*np.pi*1000*t), 1000.0, 0.1)
    add("sine 1kHz -6dBFS", 10**(-6/20)*np.sin(2*np.pi*1000*t), 1000.0, 10**(-6/20))
    add("sine 19kHz -6dBFS", 10**(-6/20)*np.sin(2*np.pi*19000*t), 19000.0, 10**(-6/20))
    add("sine 20kHz -1dBFS", 10**(-1/20)*np.sin(2*np.pi*20000*t), 20000.0, 10**(-1/20))
    add("two-tone 19+20kHz", 0.24*np.sin(2*np.pi*19000*t)+0.24*np.sin(2*np.pi*20000*t))
    add("SMPTE 60Hz+7kHz", 0.32*np.sin(2*np.pi*60*t)+0.16*np.sin(2*np.pi*7000*t))
    freqs = np.geomspace(30.0, 19000.0, 31)
    phases = rng.uniform(0.0, 2*np.pi, len(freqs))
    multi = np.sum(np.sin(2*np.pi*freqs[:,None]*t[None,:]+phases[:,None]), axis=0)
    multi *= 0.48 / max(float(np.max(np.abs(multi))), 1e-15)
    add("multitone 31 componenti", multi)
    add("rumore bianco 20kHz LP", shaped_noise(n, 0.0, 31))
    add("rumore rosa 20kHz LP", shaped_noise(n, 1.0, 32))
    add("rumore marrone 20kHz LP", shaped_noise(n, 2.0, 33))
    add("triangolare 1kHz", harmonic_wave(n, "triangle"))
    add("quadra band-limited 1kHz", harmonic_wave(n, "square"))
    add("dente di sega band-limited 1kHz", harmonic_wave(n, "saw"))
    impulse = np.zeros(n)
    impulse[::max(1, FS0//20)] = 0.48
    add("treno impulsi 20Hz", impulse)
    burst = np.zeros(n)
    on = (t >= 0.015) & (t < 0.065)
    burst[on] = 0.48*np.sin(2*np.pi*10000*t[on])
    add("burst 10kHz", burst)
    sweep = sg.chirp(t, f0=20.0, f1=20000.0, t1=duration, method="logarithmic") * 0.48
    add("sweep log 20Hz-20kHz", sweep)
    add("sine 1kHz 0dBFS", 0.999*np.sin(2*np.pi*1000*t), 1000.0, 0.999, stress=True)
    add("quadra band-limited 0dBFS", harmonic_wave(n, "square", peak=0.999), stress=True)
    return items


def build_sequence(segments, duration, guard):
    n = int(round(duration * FS0)); g = int(round(guard * FS0))
    total = len(segments)*n + max(0, len(segments)-1)*g
    mono = np.zeros(total, dtype=np.float64)
    marks=[]; pos=0
    for s in segments:
        mono[pos:pos+n] = s["x"]
        marks.append({"name":s["name"], "start":pos, "end":pos+n,
                      "tone_hz":s["tone_hz"], "tone_amp":s["tone_amp"],
                      "expected_mean":s["expected_mean"], "stress":s["stress"]})
        pos += n + g
    # Distinct, decorrelated right channel catches accidental stereo state sharing.
    right = 0.83*np.roll(mono, 19)
    return np.column_stack((mono, right)), marks


def caf_upsample(stereo: np.ndarray, caf: Path):
    P, L, T, _, phase = read_caf(caf)
    n = len(stereo)
    out = np.empty((n*L, 2), dtype=np.float64)
    for ch in range(2):
        for p in range(L):
            out[p::L, ch] = sg.fftconvolve(stereo[:,ch], P[p], mode="full")[:n]
    return out, {"L":L,"T":T,"phase":phase}


def run_one(profile, rate, src, output, runner=RUNNER):
    cmd=[str(runner), str(rate), profile, str(src), str(output)]
    t0=time.perf_counter()
    p=subprocess.run(cmd, text=True, capture_output=True)
    wall=time.perf_counter()-t0
    result=None
    for line in p.stdout.splitlines():
        if line.startswith("RESULT "):
            result={k:v for k,v in (part.split("=",1) for part in line.split()[1:])}
    fault=None
    for line in p.stderr.splitlines():
        if line.startswith("FAULT "):
            fault={}
            for key,pat in (("frame",r"frame=(\d+)"),("total",r"of (\d+)"),("elapsed_ms",r"elapsed_ms=([0-9.eE+-]+)"),("max_v",r"max_v=([0-9.eE+-]+)"),("max_state",r"max_state=([0-9.eE+-]+)"),("lookahead_ms",r"lookahead_ms=([0-9.eE+-]+)")):
                mm=re.search(pat,line)
                if mm:fault[key]=mm.group(1)
            mm=re.search(r"reason=(.*)$",line)
            fault["reason"]=mm.group(1) if mm else line
    return p.returncode, result, fault, p.stderr.strip(), wall


def decode_dop(path):
    raw=np.fromfile(path,dtype=np.uint8)
    if raw.size % 8: raise ValueError("DoP buffer not aligned to stereo frame")
    frames=raw.reshape(-1,8)
    # In-memory S32_LE layout: pad, DSD low, DSD high, marker per channel.
    left=np.unpackbits(frames[:,[2,1]],axis=1,bitorder="big").reshape(-1)
    right=np.unpackbits(frames[:,[6,5]],axis=1,bitorder="big").reshape(-1)
    markers=frames[:,3]
    expected=np.where((np.arange(len(markers))&1)==0,0x05,0xFA).astype(np.uint8)
    marker_ok=bool(np.array_equal(markers,expected) and np.all(frames[:,7]==markers) and np.all(frames[:,0]==0) and np.all(frames[:,4]==0))
    return left,right,marker_ok


def segment_slice(mark, channel_len, trim_s=0.006):
    # The trim absorbs CAF/halfband group delay and the 1.5 ms adaptive look-ahead.
    lo=int((mark["start"]/FS0+trim_s)*FS_DSD)
    hi=int((mark["end"]/FS0-trim_s)*FS_DSD)
    return max(0,lo),min(channel_len,hi)


def lockin_amplitude(bits, mark, f, trim_s=0.006):
    lo,hi=segment_slice(mark,len(bits),trim_s)
    if hi-lo < 4096:return None
    y=(bits[lo:hi].astype(np.float64)*2.0-1.0)
    # Magnitude is phase independent, so the exact FIR/look-ahead delay need not be known.
    n=np.arange(lo,hi,dtype=np.float64)-mark["start"]*256.0
    w=2*np.pi*f*n/FS_DSD
    c=2.0*np.mean(y*np.cos(w)); s=2.0*np.mean(y*np.sin(w))
    return float(math.hypot(c,s))


def noise_metrics(bits, mark):
    lo,hi=segment_slice(mark,len(bits),trim_s=0.008)
    if hi-lo < 131072: return None
    y=bits[lo:hi].astype(np.float64)*2.0-1.0
    f,p=sg.welch(y,fs=FS_DSD,window="hann",nperseg=131072,noverlap=65536,detrend="constant",scaling="density")
    df=f[1]-f[0]
    inband=(f>=20)&(f<=20000)
    hf=(f>=100000)&(f<=5000000)
    ib=float(np.sum(p[inband])*df); ob=float(np.sum(p[hf])*df)
    peak_idx=np.where(inband)[0][np.argmax(p[inband])]
    spur=float(10*np.log10(p[peak_idx]+1e-300))
    return {"inband_noise_power":ib,"hf_noise_power":ob,"hf_to_inband_db":10*np.log10(ob/max(ib,1e-300)),"max_inband_psd_db_per_hz":spur}


def analyze_output(output, marks, base_peak, profile, rate, gain_db):
    left,right,marker_ok=decode_dop(output)
    result={"dop_marker_ok":marker_ok,"left_density":float(np.mean(left)),"right_density":float(np.mean(right)),
            "max_input_peak":base_peak,"segments":{}}
    scale=0.5*(10**(gain_db/20.0))*(10**(-1.8/20) if profile=="ca.multistage.32" else 1.0)
    for m in marks:
        lo,hi=segment_slice(m,len(left))
        if hi<=lo:continue
        dens_l=float(np.mean(left[lo:hi].astype(np.float64)*2-1))
        dens_r=float(np.mean(right[lo:hi].astype(np.float64)*2-1))
        item={"mean_l":dens_l,"mean_r":dens_r}
        if m["expected_mean"] is not None:
            item["expected_mean_l"] = float(m["expected_mean"]*scale)
            item["dc_error_l"] = float(dens_l-m["expected_mean"]*scale)
        if m["tone_hz"] is not None:
            a=lockin_amplitude(left,m,m["tone_hz"])
            item["measured_tone_amplitude_l"]=a
            item["expected_tone_amplitude"]=float(m["tone_amp"]*scale)
            if a is not None:item["tone_error_pct"]=100.0*(a/(m["tone_amp"]*scale)-1.0)
        if m["name"] in ("rumore bianco 20kHz LP","rumore rosa 20kHz LP","rumore marrone 20kHz LP","silence"):
            nm=noise_metrics(left,m)
            if nm:item.update(nm)
        result["segments"][m["name"]]=item
    result["right_left_density_delta"]=result["right_density"]-result["left_density"]
    return result


def fmt(x, nd=3): return "n.d." if x is None else f"{x:.{nd}f}"


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--duration",type=float,default=0.25,help="durata di ogni segmento a 44.1 kHz")
    ap.add_argument("--guard",type=float,default=0.015,help="silenzio fra segmenti")
    ap.add_argument("--work",default="/tmp/chronaura_dsd_signal_lab")
    ap.add_argument("--profiles",default=",".join(PROFILES))
    ap.add_argument("--rates",default="352800,705600")
    ap.add_argument("--gains",default="-6,0",help="guadagni DSP pre-encoder in dB; default reale -6 dB + stress 0 dB")
    ap.add_argument("--keep-raw",action="store_true")
    ap.add_argument("--runner",default=str(RUNNER),help="percorso dell'eseguibile C++ di laboratorio")
    args=ap.parse_args()
    work=Path(args.work); work.mkdir(parents=True,exist_ok=True)
    runner_path=Path(args.runner).resolve()
    if not runner_path.exists():raise SystemExit(f"missing runner {runner_path}; build it first")
    profiles=args.profiles.split(","); rates=[int(x) for x in args.rates.split(",")]
    gains=[float(x) for x in args.gains.split(",")]
    segments=make_segments(args.duration)
    base,marks=build_sequence(segments,args.duration,args.guard)
    # ALSA capture is signed 16-bit PCM; reproduce the actual input quantization
    # before the float64 CAF convolution done by Dsp::process_double().
    base=np.clip(np.rint(base*32768.0),-32768,32767)/32768.0
    summaries=[]; failures=[]
    for rate in rates:
        mult=8 if rate==352800 else 16 if rate==705600 else None
        if mult is None:raise SystemExit(f"unsupported rate: {rate}")
        caf=ROOT/"filters"/("x8_lin_1024.caf" if mult==8 else "x16_lin_2048.caf")
        up,meta=caf_upsample(base,caf)
        for gain_db in gains:
            gain=10**(gain_db/20.0)
            up_gain=up*gain
            peak=float(np.max(np.abs(up_gain)))
            inraw=work/f"input_{rate}_g{gain_db:+.1f}.f64"
            up_gain.astype("<f8",copy=False).tofile(inraw)
            print(f"\n=== CAF {mult}x ({rate} Hz), gain DSP {gain_db:+.1f} dB, {len(up_gain)} frames; peak {peak:.6f}; CAF {meta['T']} taps/phase ===",flush=True)
            for profile in profiles:
                dop=work/f"{profile}_{mult}x_g{gain_db:+.1f}.dop"
                code,raw,fault,stderr,wall=run_one(profile,rate,inraw,dop,runner_path)
                segment_peaks={m["name"]:float(np.max(np.abs(up_gain[m["start"]*mult:m["end"]*mult]))) for m in marks}
                row={"profile":profile,"oversampling":mult,"input_rate":rate,"gain_db":gain_db,"input_peak":peak,"segment_input_peaks":segment_peaks,"wall_s":wall,"exit_code":code,"run":raw,"fault":fault,"max_state":(float(raw["max_state"]) if raw and "max_state" in raw else (float(fault["max_state"]) if fault and "max_state" in fault else None))}
                expected_fault=False
                if fault:
                    try:
                        fault_frame=int(fault.get("frame","-1"))
                        expected_start=next(m["start"] for m in marks if m["name"]=="quadra band-limited 0dBFS")*mult
                        expected_fault=(gain_db>=-0.01 and fault_frame>=expected_start-2048)
                    except Exception:expected_fault=False
                    row["fault_expected_peak_guard"]=expected_fault
                    row["fault_message"]=fault.get("reason",stderr)
                    if not expected_fault:failures.append(row)
                    # Even when the deliberately-last full-scale square trips the guard,
                    # analyse all completed blocks preceding it.
                    if dop.exists() and dop.stat().st_size >= 8:
                        partial=analyze_output(dop,marks,peak,profile,rate,gain_db)
                        done=int(fault.get("frame","0"))
                        audio_s=done/rate
                        elapsed_s=float(fault.get("elapsed_ms","0"))/1000.0
                        row["partial_analysis"]=partial
                        row["partial_run"]={"processed_input_frames":done,"audio_s":audio_s,"elapsed_s":elapsed_s,
                                             "realtime_factor":elapsed_s/max(audio_s,1e-15),"max_v":fault.get("max_v")}
                    if expected_fault and row.get("partial_run"):
                        pr=row["partial_run"]
                        print(f"[EXPECTED GUARD] {profile:22s} {mult:2d}x gain {gain_db:+.1f} dB: {pr['elapsed_s']:.3f}s/{pr['audio_s']:.3f}s = {pr['realtime_factor']:.3f}x RT; pre-fault max-v {pr['max_v']}; DoP markers={row['partial_analysis']['dop_marker_ok']}",flush=True)
                    else:
                        print(f"[UNEXPECTED FAULT] {profile:22s} {mult:2d}x gain {gain_db:+.1f} dB frame={fault.get('frame')} reason={fault.get('reason')}",flush=True)
                elif code==0:
                    analysis=analyze_output(dop,marks,peak,profile,rate,gain_db)
                    row["analysis"]=analysis
                    print(f"[PASS] {profile:22s} {mult:2d}x gain {gain_db:+.1f} dB: {raw['elapsed_s']} s processing / {raw['audio_s']} s audio = {raw['realtime_factor']}x RT; max-v {raw['max_v']}; DoP markers={analysis['dop_marker_ok']}",flush=True)
                    for key in ("silence",):
                        sm=analysis["segments"].get(key,{})
                        if "hf_to_inband_db" in sm: print(f"    silence DSD PSD: HF/IB {sm['hf_to_inband_db']:.1f} dB; max inband PSD {sm['max_inband_psd_db_per_hz']:.1f} dB/Hz")
                    for key in ("rumore bianco 20kHz LP","rumore rosa 20kHz LP","rumore marrone 20kHz LP"):
                        sm=analysis["segments"].get(key,{})
                        if sm: print(f"    {key:27s}: densita media firmata {sm['mean_l']:.6f}; HF/IB includes wanted audio")
                    tone=analysis["segments"].get("sine 1kHz -6dBFS",{})
                    if "tone_error_pct" in tone: print(f"    1 kHz -6 dBFS amplitude deviation: {tone['tone_error_pct']:+.3f}%")
                else:
                    failures.append(row); print(f"[FAIL] {profile} {mult}x gain {gain_db:+.1f} dB code={code} {stderr}",flush=True)
                summaries.append(row)
                if dop.exists() and (not args.keep_raw):dop.unlink()
            if not args.keep_raw:inraw.unlink(missing_ok=True)
    report={"title":"ChronAura DSD256 signal stress laboratory","date":time.strftime("%Y-%m-%dT%H:%M:%SZ",time.gmtime()),"host_note":"Offline software host; timings are not VM42 certification.",
            "pcm_source_rate":FS0,"dsd_rate":FS_DSD,"duration_per_segment_s":args.duration,"guard_s":args.guard,"gain_db_sweep":gains,
            "segments":[{k:v for k,v in m.items() if k!="x"} for m in marks],"runs":summaries,"unexpected_failures":failures,"source_sha256":{},"caf_sha256":{},"qualification_scope":"C++ DSD256 DoP modulator/halfband/packing with offline float64 CAF convolution; no native audio device"}
    import hashlib, platform
    def sha256_file(path):
        h=hashlib.sha256()
        with Path(path).open("rb") as f:
            for chunk in iter(lambda:f.read(1<<20),b""):h.update(chunk)
        return h.hexdigest()
    report["host"]={"platform":platform.platform(),"machine":platform.machine()}
    report["source_sha256"]={str(p.relative_to(ROOT)):sha256_file(p) for p in [ROOT/"tools/dsd_signal_stress_lab.py",ROOT/"experiments/dsd_signal_lab.cpp",ROOT/"src/dsd_stream.hpp",ROOT/"src/dsd_modulator_profiles.hpp",ROOT/"src/dsd_modulators_stereo_sse2.hpp"]}
    report["caf_sha256"]={p.name:sha256_file(p) for p in [ROOT/"filters/x8_lin_1024.caf",ROOT/"filters/x16_lin_2048.caf"]}
    json_path=work/"dsd_signal_stress_results.json"
    json_path.write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding="utf-8")
    md_path=work/"dsd_signal_stress_batch.md"
    lines=["# ChronAura – stress test DSD256 con segnali standard", "", "## Metodo", "",
           f"- Ingresso audio sintetico: 44,1 kHz S16_LE quantizzato; ogni segmento {args.duration:.3f} s, guardia {args.guard:.3f} s.",
           f"- Guadagni DSP applicati dopo il CAF e prima dell'encoder: {', '.join(f'{g:+.1f} dB' for g in gains)} (il default ChronAura è -6 dB).",
           "- Due catene effettive: CAF lineare x8 (352,8 kHz) + halfband x32; CAF lineare x16 (705,6 kHz) + halfband x16.",
           "- Uscita effettiva: 11,2896 MHz, 1 bit per canale, DoP256 S32_LE (marker e padding verificati).",
           "- Profili: temporale 07, dinamico 05, multistadio 32 e feedback 05 (ID canonici).",
           "- Segnali: silenzio, DC ±0,1, sinusoidi a -60/-20/-6 dBFS, 19/20 kHz, CCIF 19+20 kHz, SMPTE 60 Hz+7 kHz, multitone 31 componenti, rumore bianco/rosa/marrone limitato a 20 kHz, triangolare/quadra/dente di sega band-limited, treno impulsi, burst 10 kHz, sweep logaritmico e prove di picco a 0 dBFS.",
           "- Il file CAF è applicato in polyphase in float64; il motore DSD di ChronAura esegue poi il proprio halfband, modulatore e packing DoP.",
           "- Non è stata usata ALSA né alcuna periferica fisica. Il tempo include process_block + scrittura del DoP su file; è un throughput software, non una misura Celeron.", "",
           "## Risultati per combinazione", "", "| Profilo | Upsampling | Esito | Tempo / audio | Fattore RT | max quantizer-v | Note |", "|---|---:|---|---:|---:|---:|---|"]
    for r in summaries:
        mult=r["oversampling"]
        if r["run"]:
            run=r["run"]; note="DoP marker OK" if r.get("analysis",{}).get("dop_marker_ok") else "DoP marker non verificato"
            lines.append(f"| {r['profile']} | {mult}x | {r['gain_db']:+.1f} dB | PASS | {float(run['elapsed_s']):.3f} s / {float(run['audio_s']):.3f} s | {float(run['realtime_factor']):.3f}x | {float(run['max_v']):.5g} | {note} |")
        elif r.get("fault_expected_peak_guard"):
            pr=r.get("partial_run",{})
            lines.append(f"| {r['profile']} | {mult}x | {r['gain_db']:+.1f} dB | GUARDIA PICCHI | {pr.get('elapsed_s',0):.3f} s / {pr.get('audio_s',0):.3f} s | {pr.get('realtime_factor',0):.3f}x | {pr.get('max_v','n.d.')} | arresto previsto durante quadra 0 dBFS; dati precedenti analizzati |")
        else:
            lines.append(f"| {r['profile']} | {mult}x | {r['gain_db']:+.1f} dB | FAIL | — | — | — | {r.get('fault_message','errore')[:90]} |")
    lines += ["", "## Indicatori spettrali e di livello", "", "| Profilo | Rate | Gain | DSD silence HF/IB | Errore ampiezza 1 kHz (-6 dBFS sorgente) | Errore DC +0,10 |", "|---|---:|---:|---:|---:|---:|"]
    for r in summaries:
        a=r.get("analysis",r.get("partial_analysis",{})); seg=a.get("segments",{})
        def v(name,key):
            z=seg.get(name,{})
            return "n.d." if key not in z else f"{z[key]:.3f}"
        lines.append(f"| {r['profile']} | {r['oversampling']}x | {r['gain_db']:+.1f} dB | {v('silence','hf_to_inband_db')} dB | {v('sine 1kHz -6dBFS','tone_error_pct')}% | {v('DC +0.10','dc_error_l')} |")
    lines += ["", "## Limiti di interpretazione", "",
              "1. I segnali testano i cinque modulatori candidati su entrambe le catene x8/x16. I profili non sono dichiarati equivalenti: i valori assoluti di rumore dipendono dalla rispettiva NTF e dalla sequenza 1-bit.",
              "2. La colonna max quantizer-v è l'escursione massima osservata dell'ingresso del quantizzatore quando il profilo espone la diagnostica; per il profilo multistadio è raccolta con la macro diagnostica attiva solo in questo eseguibile di laboratorio.",
              "3. Il test 0 dBFS quadra è deliberatamente una prova limite. Un arresto in quel tratto segnala il bisogno di headroom/true-peak prima dell'encoder, non necessariamente un difetto con segnale musicale correttamente attenuato.",
              "4. I dati temporali di questo host non predicono direttamente il VM42. Per stimare la fattibilità reale servono i medesimi test compilati e misurati sul Celeron 2957U; fino ad allora si può soltanto fare una previsione basata su throughput e ISA.",
              "5. La suite non è ancora una certificazione di rumore audio pesato, THD+N o IMD con filtro di ricostruzione analogico. Le metriche spettrali qui mostrate sono PSD del bitstream e servono soprattutto a individuare instabilità/idle tones e distribuzione del noise shaping.",
              "", "## Combinazioni che hanno avuto fault non attesi", ""]
    if failures:
        for r in failures: lines.append(f"- {r['profile']} {r['oversampling']}x: {r.get('fault_message','errore')}")
    else: lines.append("Nessun fault non atteso rilevato.")
    md_path.write_text("\n".join(lines)+"\n",encoding="utf-8")
    print(f"\nReport Markdown: {md_path}\nRisultati JSON: {json_path}",flush=True)
    if failures: return 2
    return 0

if __name__=="__main__": raise SystemExit(main())
