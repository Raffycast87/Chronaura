#!/usr/bin/env python3
"""Offline EQ measurement parser and conservative parametric-EQ fitter.

No audio I/O, no hardware correction claims. Inputs are magnitude-only measurement
exports; phase/impulse response are deliberately not inferred.
"""
from __future__ import annotations
import csv
import io
import math
import re
from typing import Iterable

MAX_POINTS = 20000


def parse_measurement(text: str) -> list[tuple[float, float]]:
    if not isinstance(text, str) or len(text.encode("utf-8")) > 1_500_000:
        raise ValueError("file misura assente o superiore a 1,5 MB")
    rows: list[tuple[float, float]] = []
    for raw in text.replace("\ufeff", "").splitlines():
        line = raw.strip()
        if not line or line.startswith(("#", ";", "*", "//")):
            continue
        # REW/FRD exports commonly use whitespace, comma or semicolon delimiters.
        parts = re.split(r"[\s,;\t]+", line)
        vals = []
        for part in parts:
            try:
                value = float(part.replace(",", "."))
                if math.isfinite(value): vals.append(value)
            except ValueError:
                continue
            if len(vals) == 2: break
        if len(vals) < 2:
            continue
        freq, db = vals
        if 1.0 <= freq <= 96000.0 and -120.0 <= db <= 60.0:
            rows.append((freq, db))
        if len(rows) > MAX_POINTS:
            raise ValueError(f"misura troppo grande: massimo {MAX_POINTS} punti")
    if len(rows) < 8:
        raise ValueError("servono almeno 8 punti frequenza/dB validi; usare CSV, FRD o export REW a due colonne")
    rows.sort(key=lambda x: x[0])
    # Collapse duplicate frequencies deterministically.
    merged: list[tuple[float, float]] = []
    i = 0
    while i < len(rows):
        f = rows[i][0]; vals = []
        while i < len(rows) and abs(rows[i][0] - f) <= max(1e-9, f * 1e-8):
            vals.append(rows[i][1]); i += 1
        merged.append((f, sum(vals) / len(vals)))
    if len(merged) < 8:
        raise ValueError("frequenze duplicate: meno di 8 punti distinti")
    return merged


def parse_target(text: str) -> list[tuple[float, float]]:
    if not text.strip():
        return [(20.0, 0.0), (20000.0, 0.0)]
    pts = parse_loose_points(text, min_points=2, max_points=100)
    pts.sort(key=lambda p: p[0])
    if pts[0][0] > 20 or pts[-1][0] < 20000:
        raise ValueError("la curva target deve coprire almeno 20 Hz–20 kHz")
    return pts


def parse_loose_points(text: str, min_points=2, max_points=100):
    pts=[]
    for line in text.splitlines():
        line=line.strip()
        if not line or line.startswith("#"): continue
        p=re.split(r"[\s,;\t]+", line)
        if len(p)<2: continue
        try: f=float(p[0]); db=float(p[1])
        except ValueError: continue
        if not (math.isfinite(f) and math.isfinite(db) and 1<=f<=96000 and -24<=db<=24):
            raise ValueError("punto target fuori range (freq 1..96000 Hz, dB -24..24)")
        pts.append((f,db))
        if len(pts)>max_points: raise ValueError(f"massimo {max_points} punti target")
    if len(pts)<min_points: raise ValueError(f"servono almeno {min_points} punti target")
    if len({x[0] for x in pts}) != len(pts): raise ValueError("frequenze target duplicate")
    return pts


def interp_log(points: list[tuple[float,float]], f: float) -> float:
    if f <= points[0][0]: return points[0][1]
    if f >= points[-1][0]: return points[-1][1]
    lo, hi = 0, len(points)-1
    while hi-lo>1:
        mid=(lo+hi)//2
        if points[mid][0] <= f: lo=mid
        else: hi=mid
    x0,y0=points[lo]; x1,y1=points[hi]
    t=(math.log(f)-math.log(x0))/(math.log(x1)-math.log(x0))
    return y0+(y1-y0)*t


def _coeff(kind: str, f: float, gain: float, q: float, fs: float):
    w=2*math.pi*f/fs; sw=math.sin(w); cw=math.cos(w)
    if kind == "peaking":
        A=10**(gain/40); alpha=sw/(2*q); a0=1+alpha/A
        return ((1+alpha*A)/a0, -2*cw/a0, (1-alpha*A)/a0,
                -2*cw/a0, (1-alpha/A)/a0)
    if kind == "highpass":
        alpha=sw/(2*q); a0=1+alpha
        return ((1+cw)/2/a0, -(1+cw)/a0, (1+cw)/2/a0,
                -2*cw/a0, (1-alpha)/a0)
    if kind == "highshelf":
        A=10**(gain/40); alpha=sw/2*math.sqrt(max(0,(A+1/A)*(1/q-1)+2)); sq=2*math.sqrt(A)*alpha
        a0=(A+1)-(A-1)*cw+sq
        return (A*((A+1)+(A-1)*cw+sq)/a0, -2*A*((A-1)+(A+1)*cw)/a0,
                A*((A+1)+(A-1)*cw-sq)/a0, 2*((A-1)-(A+1)*cw)/a0,
                ((A+1)-(A-1)*cw-sq)/a0)
    raise ValueError("tipo filtro non supportato")


def coeff_response_db(c, f: float, fs: float) -> float:
    b0,b1,b2,a1,a2=c; w=2*math.pi*f/fs
    nr=b0+b1*math.cos(w)+b2*math.cos(2*w); ni=-(b1*math.sin(w)+b2*math.sin(2*w))
    dr=1+a1*math.cos(w)+a2*math.cos(2*w); di=-(a1*math.sin(w)+a2*math.sin(2*w))
    den=dr*dr+di*di
    if den <= 1e-24: return 0.0
    return 20*math.log10(max(1e-12,math.sqrt((nr*nr+ni*ni)/den)))


def validate_bands(bands, fs):
    """Validate the exact CAEQ1 band subset supported by the C++ Engine."""
    if not isinstance(bands, list) or not 1 <= len(bands) <= 12:
        raise ValueError("servono da 1 a 12 bande parametriche")
    if isinstance(fs, bool) or not isinstance(fs, (int, float)) or not math.isfinite(float(fs)) or fs <= 0:
        raise ValueError("sample rate EQ non valido")
    out=[]
    for index, b in enumerate(bands, 1):
        if not isinstance(b, dict):
            raise ValueError(f"banda EQ {index}: oggetto non valido")
        kind=b.get("type", "peaking")
        if not isinstance(kind, str) or kind not in ("peaking", "highpass", "highshelf"):
            raise ValueError("tipi CAEQ1 supportati: peaking, highpass, highshelf")
        values=[]
        for key, default in (("f", None), ("gain_db", 0.0), ("q", 0.707)):
            raw=b.get(key, default)
            if isinstance(raw, bool) or not isinstance(raw, (int, float)):
                raise ValueError(f"banda EQ {index}: {key} deve essere numerico")
            value=float(raw)
            if not math.isfinite(value):
                raise ValueError(f"banda EQ {index}: {key} deve essere finito")
            values.append(value)
        f,gain,q=values
        if not 10 <= f <= min(20000.0, float(fs)*0.45) or not 0.25 <= q <= 8.0 or not -12.0 <= gain <= 12.0:
            raise ValueError(f"banda EQ {index} fuori range: freq 10..min(20k,0,45fs), gain ±12 dB, Q/S 0,25..8")
        if kind == "highpass" and abs(gain) > 1e-12:
            raise ValueError("highpass non usa gain_db: impostare 0 dB")
        c=_coeff(kind,f,gain,q,float(fs))
        if not all(math.isfinite(x) for x in c):
            raise ValueError(f"banda EQ {index}: coefficienti biquad non finiti")
        _,_,_,a1,a2=c
        if not (abs(a2)<1 and 1+a1+a2>0 and 1-a1+a2>0):
            raise ValueError(f"banda EQ {index}: biquad instabile, poli fuori dal cerchio unitario")
        out.append({"type":kind,"f":f,"gain_db":gain,"q":q,"coefficients":list(c)})
    return out


def fit_eq(measurement, target, fs=44100, max_bands=6):
    """Greedy bounded PEQ fit. Returns approximation, never a measurement correction guarantee."""
    freqs=[f for f,_ in measurement if 20<=f<=20000]
    if len(freqs)<8: raise ValueError("misura insufficiente nella banda 20 Hz–20 kHz")
    measured=[interp_log(measurement,f) for f in freqs]
    wanted=[interp_log(target,f) for f in freqs]
    residual=[t-m for t,m in zip(wanted,measured)]
    bands=[]
    for _ in range(max_bands):
        idx=max(range(len(freqs)),key=lambda i: abs(residual[i]))
        peak=residual[idx]
        if abs(peak)<0.6: break
        center=freqs[idx]
        # Estimate half-amplitude width to choose a reasonable Q.
        half=abs(peak)*0.5
        left=idx; right=idx
        while left>0 and abs(residual[left])>=half: left-=1
        while right<len(freqs)-1 and abs(residual[right])>=half: right+=1
        width=max(0.03, math.log2(freqs[right]/freqs[left]))
        q=max(0.35,min(6.0,1.0/width))
        gain=max(-9.0,min(9.0,peak))
        band={"type":"peaking","f":center,"gain_db":gain,"q":q}
        c=_coeff("peaking",center,gain,q,fs)
        # Apply the proposed section to residual and keep it only if squared error falls.
        delta=[coeff_response_db(c,f,fs) for f in freqs]
        new=[r-d for r,d in zip(residual,delta)]
        before=sum(x*x for x in residual); after=sum(x*x for x in new)
        if after >= before*0.995: break
        bands.append(band); residual=new
    valid=validate_bands(bands,fs)
    pred=[]
    for i,f in enumerate(freqs): pred.append(wanted[i]-residual[i])
    rmse=math.sqrt(sum((p-t)**2 for p,t in zip(pred,wanted))/len(pred))
    peak_error=max(abs(p-t) for p,t in zip(pred,wanted))
    return valid, {"frequency_hz":freqs,"measured_db":measured,"target_db":wanted,"predicted_db":pred,
                   "residual_db":residual,"rmse_db":rmse,"peak_error_db":peak_error,
                   "points":len(freqs),"note":"Modello digitale biquad su magnitudine importata; non ricostruisce fase, risposta impulsiva o ambiente."}


def serialize_caeq(name: str, fs: int, bands: list[dict], provenance: str) -> bytes:
    # Metadata is plain text, never executable; strip line breaks to prevent key injection.
    clean_name = re.sub(r"[\r\n]+", " ", str(name)).strip()[:80]
    clean_source = re.sub(r"[\r\n]+", " ", str(provenance)).strip()[:180]
    lines=["CHRON AURA EQ".replace(" ",""),"version=1",f"name={clean_name}",f"sample_rate={fs}",f"source={clean_source}"]
    for b in bands:
        lines.append("band={},{:.9g},{:.9g},{:.9g}".format(b["type"],b["f"],b["gain_db"],b["q"]))
    return ("\n".join(lines)+"\n").encode("utf-8")
