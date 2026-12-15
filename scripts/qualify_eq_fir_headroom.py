#!/usr/bin/env python3
"""Conservative small-signal-independent BIBO bound for the built-in Amir EQ + CAF.

The EQ bound is the product of per-biquad impulse-response L1 norms. Each
biquad's finite impulse sum is augmented by a pole-residue geometric tail bound.
The FIR bound is max phase L1 from the coefficient audit. This is intentionally
pessimistic and is not a music-crest-factor estimate or a limiter recommendation.
"""
from __future__ import annotations
import argparse, json, math
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[1]

def highpass(f, q, fs):
    w=2*math.pi*f/fs; al=math.sin(w)/(2*q); c=math.cos(w); a0=1+al
    return ((1+c)/2/a0, -(1+c)/a0, (1+c)/2/a0, -2*c/a0, (1-al)/a0)

def peaking(f, gdb, q, fs):
    A=10**(gdb/40); w=2*math.pi*f/fs; al=math.sin(w)/(2*q); c=math.cos(w); a0=1+al/A
    return ((1+al*A)/a0, -2*c/a0, (1-al*A)/a0, -2*c/a0, (1-al/A)/a0)

def highshelf(f, gdb, S, fs):
    A=10**(gdb/40); w=2*math.pi*f/fs; sw=math.sin(w); cw=math.cos(w)
    al=sw/2*math.sqrt((A+1/A)*(1/S-1)+2); sq=2*math.sqrt(A)*al
    a0=(A+1)-(A-1)*cw+sq
    return (A*((A+1)+(A-1)*cw+sq)/a0, -2*A*((A-1)+(A+1)*cw)/a0,
            A*((A+1)+(A-1)*cw-sq)/a0, 2*((A-1)-(A+1)*cw)/a0,
            ((A+1)-(A-1)*cw-sq)/a0)

def biquad_l1_bound(coeff, n=100000):
    b0,b1,b2,a1,a2=coeff
    roots=np.roots([1.0,a1,a2])
    radii=np.abs(roots)
    if not np.all(np.isfinite(radii)) or np.max(radii)>=1.0:
        raise ValueError(f"unstable biquad poles: {roots}")
    h=np.empty(n+1,dtype=np.float64)
    h[0]=b0; h[1]=b1-a1*h[0]; h[2]=b2-a1*h[1]-a2*h[0]
    for k in range(3,n+1): h[k]=-a1*h[k-1]-a2*h[k-2]
    r1,r2=complex(roots[0]),complex(roots[1])
    if abs(r1-r2)<1e-10 or abs(r1)<1e-15 or abs(r2)<1e-15:
        raise ValueError("near-repeated/zero pole needs interval-certified fallback")
    h2,h3=complex(h[2]),complex(h[3])
    c1=(h3-h2*r2)/(r1*r1*(r1-r2))
    c2=(h2-c1*r1*r1)/(r2*r2)
    tail=(abs(c1)*abs(r1)**(n+1)/(1-abs(r1)) +
          abs(c2)*abs(r2)**(n+1)/(1-abs(r2)))
    finite=float(np.sum(np.abs(h),dtype=np.float64))
    # Numerical summation inflation; this is an engineering bound, not formal interval arithmetic.
    bound=(finite+tail)*(1.0+1e-9)+1e-15
    return {"finite_l1":finite,"tail_upper_bound":float(tail),"l1_bound":bound,
            "pole_radii":[float(x) for x in radii],"impulse_samples":n+1}

def max_boost_db(sections, fs):
    freqs=np.geomspace(20,20000,200001)
    w=2*np.pi*freqs/fs
    mag=np.ones_like(freqs)
    for b0,b1,b2,a1,a2 in sections:
        nr=b0+b1*np.cos(w)+b2*np.cos(2*w); ni=-(b1*np.sin(w)+b2*np.sin(2*w))
        dr=1+a1*np.cos(w)+a2*np.cos(2*w); di=-(a1*np.sin(w)+a2*np.sin(2*w))
        mag*=np.sqrt((nr*nr+ni*ni)/(dr*dr+di*di))
    return float(np.max(20*np.log10(mag)))

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--caf-json',default='dsp-evolution/lab_results/phase5_caf_spectral_qualification_2026-11-16.json'); ap.add_argument('--output',default='dsp-evolution/lab_results/phase5_eq_fir_headroom_bound_2026-11-16.json'); args=ap.parse_args()
    caf=json.loads((ROOT/args.caf_json).read_text(encoding='utf-8'))
    fs=44100
    sections=[highpass(30,.707,fs),peaking(65,1.5,.8,fs),peaking(2800,2.5,1.2,fs),highshelf(12000,-.8,1.0,fs)]
    eq_parts=[biquad_l1_bound(x) for x in sections]
    eq_l1=math.prod(x['l1_bound'] for x in eq_parts)
    peak_boost=max_boost_db(sections,fs)
    results=[]
    for f in caf['filters']:
        phase_l1=float(f['max_phase_l1'])
        combined=eq_l1*phase_l1
        required=-20*math.log10(combined)
        current_effective=-6.0-peak_boost
        results.append({"caf":f['file'],"max_phase_l1":phase_l1,"eq_l1_bound":eq_l1,
                        "combined_eq_fir_l1_bound":combined,"worst_case_peak_at_0dbfs_input_and_current_default_gain":combined*10**(current_effective/20),
                        "required_effective_gain_db_for_absolute_peak_le_0dbfs":required,
                        "current_default_effective_gain_db":current_effective,
                        "absolute_bound_passes_current_default":current_effective<=required})
    report={"schema":"chronaura-eq-fir-headroom-bound/1","sample_rate_hz":fs,
            "eq_profile":"q-acoustics-3020i-asr-amir","eq_sections":eq_parts,"eq_cascade_l1_bound":eq_l1,
            "eq_peak_frequency_boost_db":peak_boost,"manual_gain_default_db":-6.0,
            "method":"product of stable biquad impulse L1 bounds times maximum polyphase FIR phase L1",
            "results":results,"all_absolute_default_bounds_pass":all(x['absolute_bound_passes_current_default'] for x in results),
            "limitations":["The cascade-product L1 bound is deliberately very conservative.","Tail bound uses floating-point pole/residue evaluation with a 1e-9 inflation, not interval arithmetic.","This proves a worst-case bounded-input peak inequality only to the stated numerical method; it is not a perceptual/music crest-factor estimate.","Current Auto-headroom compensates peak frequency-response boost, not the absolute BIBO bound.","Do not automatically apply the BIBO-required gain; doing so would impose severe attenuation. Use the bound as a safety disclosure and retain peak/clip telemetry."]}
    out=ROOT/args.output; out.parent.mkdir(parents=True,exist_ok=True); out.write_text(json.dumps(report,indent=2)+"\n",encoding='utf-8')
    print(json.dumps(report,indent=2))
    return 0
if __name__=='__main__': raise SystemExit(main())
