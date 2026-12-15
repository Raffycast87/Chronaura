#!/usr/bin/env python3
"""Deterministic numeric A/B comparison for ChronAura rendered PCM WAV files.
Reports hashes, metadata, alignment, RMS/peak, residual and correlation; no perceptual verdict.
"""
import argparse, hashlib, json, math, struct, wave
from pathlib import Path

def load(path):
    with wave.open(str(path),'rb') as w:
        meta={'channels':w.getnchannels(),'width_bytes':w.getsampwidth(),'rate':w.getframerate(),'frames':w.getnframes()}
        raw=w.readframes(meta['frames'])
    if meta['channels']!=2 or meta['width_bytes']!=4: raise ValueError(f'{path}: atteso WAV PCM32 stereo')
    if len(raw)!=meta['frames']*8: raise ValueError(f'{path}: payload troncato')
    vals=[x[0] for x in struct.iter_unpack('<i',raw)]
    return meta,raw,vals

def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('a',type=Path);ap.add_argument('b',type=Path);ap.add_argument('--output',type=Path,required=True);args=ap.parse_args()
    ma,ra,a=load(args.a);mb,rb,b=load(args.b)
    compatible=ma['channels']==mb['channels'] and ma['width_bytes']==mb['width_bytes'] and ma['rate']==mb['rate']
    n=min(len(a),len(b));res=[(b[i]-a[i])/2147483648.0 for i in range(n)]
    ar=[x/2147483648.0 for x in a[:n]];br=[x/2147483648.0 for x in b[:n]]
    rms=lambda x: math.sqrt(sum(v*v for v in x)/len(x)) if x else 0.0
    dot=sum(x*y for x,y in zip(ar,br));den=math.sqrt(sum(x*x for x in ar)*sum(y*y for y in br));corr=dot/den if den else None
    result={'schema':'chronaura-playback-ab-numeric/1','file_a':str(args.a),'file_b':str(args.b),'sha256_a':hashlib.sha256(ra).hexdigest(),'sha256_b':hashlib.sha256(rb).hexdigest(),'metadata_a':ma,'metadata_b':mb,'compatible_format':compatible,'equal_length':len(a)==len(b),'compared_samples':n,'rms_a_fs':rms(ar),'rms_b_fs':rms(br),'peak_a_fs':max((abs(x) for x in ar),default=0),'peak_b_fs':max((abs(x) for x in br),default=0),'residual_rms_fs':rms(res),'residual_peak_fs':max((abs(x) for x in res),default=0),'correlation':corr,'bit_identical':ra==rb,'interpretation':'Misure numeriche allineate dall’inizio; nessuna conclusione percettiva o ABX. Verificare stesso master, stessa lunghezza e stessa latenza prima di interpretare il residual.'}
    result['status']='PASS' if compatible and n>0 else 'FAIL';args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n',encoding='utf-8');print(json.dumps(result,indent=2,ensure_ascii=False));return 0 if result['status']=='PASS' else 2
if __name__=='__main__':raise SystemExit(main())
