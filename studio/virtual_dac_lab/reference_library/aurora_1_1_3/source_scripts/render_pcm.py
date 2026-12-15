#!/usr/bin/env python3
"""Render 44.1-kHz audio through an AURORA virtual DAC signature to 705.6-kHz PCM_32.

Profiles are software proxies, not exact DAC replicas. No per-file loudness normalization is applied.
"""
from pathlib import Path
import argparse, json, sys
import numpy as np
import pandas as pd
import soundfile as sf
from scipy.signal import upfirdn
ROOT=Path(__file__).resolve().parents[1]
CAT=json.loads((ROOT/'data/profile_catalog.json').read_text(encoding='utf-8'))
PROFILES={p['profile_id']:p for p in CAT['profiles']}

def load_kernel(pid):
    if pid not in PROFILES: raise KeyError(f'Unknown profile: {pid}')
    p=PROFILES[pid]
    h=pd.read_csv(ROOT/p['coefficients_csv'])['coefficient_float64'].to_numpy(np.float64)
    if len(h)!=p['kernel_taps'] or not np.all(np.isfinite(h)): raise ValueError(f'Bad kernel file for {pid}')
    return h,p

def render(x,h,up=16,align=None,headroom_db=3.0):
    """Offline zero-phase-aligned rendering: keep full pre/post impulse shape within file edges."""
    x=np.asarray(x,dtype=np.float64)
    if x.ndim==1: x=x[:,None]
    n=len(x); out=[]
    if align is None: align=int(np.argmax(np.abs(h)))
    gain=10.0**(-headroom_db/20.0)
    for ch in range(x.shape[1]):
        full=upfirdn(h,x[:,ch],up=up)
        need=n*up
        if len(full)<align+need: full=np.pad(full,(0,align+need-len(full)))
        y=full[align:align+need]*gain
        out.append(y)
    y=np.column_stack(out)
    peak=float(np.max(np.abs(y))) if y.size else 0.0
    if peak>1.0: raise ValueError(f'Output would clip ({peak:.6f}); rerender with more --headroom-db')
    return y,peak

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('input',type=Path,nargs='?'); ap.add_argument('--profile',required=False,choices=sorted(PROFILES))
    ap.add_argument('--list',action='store_true',help='List all available profile IDs and provenance classes')
    ap.add_argument('-o','--output',type=Path); ap.add_argument('--headroom-db',type=float,default=3.0)
    args=ap.parse_args()
    if args.list:
        for p in CAT['profiles']: print(f"{p['profile_id']:42s} {p['provenance_class']}")
        return 0
    if args.input is None: ap.error('input audio file is required unless --list is used')
    if not args.profile: ap.error('--profile is required unless --list is used')
    x,sr=sf.read(args.input,dtype='float64',always_2d=True)
    if sr!=CAT['sample_rate_in_hz']:
        ap.error(f'Profile library is calibrated for 44,100 Hz source files; received {sr} Hz. Convert explicitly to 44.1 kHz first.')
    if x.shape[1] not in (1,2): ap.error('Only mono or stereo inputs are supported.')
    h,p=load_kernel(args.profile)
    align=int(p['peak_tap'])
    y,peak=render(x,h,CAT['upsample_factor'],align,args.headroom_db)
    target=args.output or args.input.with_name(args.input.stem+f'__AURORA_{args.profile}_705k6.wav')
    target.parent.mkdir(parents=True,exist_ok=True)
    sf.write(target,y,CAT['sample_rate_out_hz'],subtype='PCM_32',format='WAV')
    report={'input':str(args.input),'output':str(target),'profile_id':args.profile,'input_rate_hz':sr,
            'output_rate_hz':CAT['sample_rate_out_hz'],'output_subtype':'PCM_32','channels':x.shape[1],
            'frames_in':len(x),'frames_out':len(y),'duration_s':len(y)/CAT['sample_rate_out_hz'],
            'common_headroom_db':args.headroom_db,'peak_after_headroom':peak,'kernel_taps':len(h),
            'provenance_class':p['provenance_class'],'limitations':p['limitations']}
    target.with_suffix('.render_report.json').write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf-8')
    print(json.dumps(report,indent=2,ensure_ascii=False))
    return 0
if __name__=='__main__': raise SystemExit(main())
