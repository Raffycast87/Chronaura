#!/usr/bin/env python3
"""Long-form 20 kHz-limited white/pink/brown noise soak for ChronAura DSD256."""
from __future__ import annotations
import argparse, json, subprocess, tempfile, time
from pathlib import Path
import numpy as np
import dsd_signal_stress_lab as lab

ROOT = Path(__file__).resolve().parents[1]
PROFILES = lab.PROFILES
NOISES = [("white", 0.0, 71), ("pink", 1.0, 72), ("brown", 2.0, 73)]

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--seconds-per-noise',type=float,default=2.0)
    ap.add_argument('--gain',type=float,default=-6.0)
    ap.add_argument('--rates',default='352800,705600')
    ap.add_argument('--profiles',default=','.join(PROFILES))
    ap.add_argument('--work',default='/tmp/chronaura_dsd_noise_endurance')
    ap.add_argument('--runner',default=str(ROOT/'experiments'/'dsd_signal_lab'))
    args=ap.parse_args()
    work=Path(args.work); work.mkdir(parents=True,exist_ok=True)
    runner=Path(args.runner).resolve()
    if not runner.exists(): raise SystemExit(f'missing runner: {runner}')
    n=int(round(args.seconds_per_noise*lab.FS0))
    guard=int(round(0.020*lab.FS0))
    mono_len=3*n+2*guard
    stereo=np.zeros((mono_len,2),dtype=np.float64)
    marks=[]; pos=0
    for name,alpha,seed in NOISES:
        stereo[pos:pos+n,0]=lab.shaped_noise(n,alpha,seed,rms=0.20)
        stereo[pos:pos+n,1]=lab.shaped_noise(n,alpha,seed+100,rms=0.20)
        marks.append({'name':name,'start':pos,'end':pos+n})
        pos+=n+guard
    stereo=np.clip(np.rint(stereo*32768.0),-32768,32767)/32768.0
    results=[]
    profiles=[x.strip() for x in args.profiles.split(',') if x.strip()]
    for rate in [int(x) for x in args.rates.split(',')]:
        mult=8 if rate==352800 else 16 if rate==705600 else None
        if mult is None: raise SystemExit(f'unsupported rate: {rate}')
        caf=ROOT/'filters'/('x8_lin_1024.caf' if mult==8 else 'x16_lin_2048.caf')
        up,meta=lab.caf_upsample(stereo,caf)
        up*=10**(args.gain/20.0)
        inraw=work/f'noise_{rate}.f64'; up.astype('<f8',copy=False).tofile(inraw)
        for profile in profiles:
            dop=work/f'{profile}_{mult}x.dop'
            t0=time.perf_counter()
            p=subprocess.run([str(runner),str(rate),profile,str(inraw),str(dop)],capture_output=True,text=True)
            wall=time.perf_counter()-t0
            raw=None; fault=None
            for line in p.stdout.splitlines():
                if line.startswith('RESULT '): raw={k:v for k,v in (z.split('=',1) for z in line.split()[1:])}
            for line in p.stderr.splitlines():
                if line.startswith('FAULT '): fault=line
            row={'profile':profile,'oversampling':mult,'gain_db':args.gain,'return_code':p.returncode,'wall_s':wall,'fault':fault}
            if raw:
                left,right,marker_ok=lab.decode_dop(dop)
                row.update({'audio_s':float(raw['audio_s']),'elapsed_s':float(raw['elapsed_s']),
                            'realtime_factor':float(raw['realtime_factor']),'max_quantizer_v':float(raw['max_v']),
                            'dop_marker_ok':marker_ok,'dop_bytes':int(raw['dop_bytes'])})
                metrics={}
                for m in marks:
                    nm=lab.noise_metrics(left,{'start':m['start'],'end':m['end']})
                    nr=lab.noise_metrics(right,{'start':m['start'],'end':m['end']})
                    metrics[m['name']]={'left':nm,'right':nr}
                row['noise_metrics']=metrics
                print(f"[PASS] {profile:22s} {mult:2d}x: {row['audio_s']:.2f}s audio, {row['elapsed_s']:.2f}s compute, RT={row['realtime_factor']:.3f}x, max-v={row['max_quantizer_v']:.4f}, DoP={marker_ok}",flush=True)
            else:
                row['stderr']=p.stderr.strip()
                print(f"[FAULT] {profile} {mult}x: {fault or p.stderr.strip()}",flush=True)
            results.append(row)
            dop.unlink(missing_ok=True)
        inraw.unlink(missing_ok=True)
    report={'title':'ChronAura DSD256 20 kHz noise endurance','duration_per_noise_s':args.seconds_per_noise,
            'guard_s':0.020,'gain_db':args.gain,'source_rate':lab.FS0,'dsd_rate':lab.FS_DSD,
            'noise_types':['white','pink','brown'],'rms_input':0.20,'seeded':True,'runs':results,
            'note':'Offline CAF float64 convolution plus Dsd256DoPStreamEncoder. Timing excludes CAF convolution, ASRC drift, EQ, ALSA and hardware.'}
    out=work/'dsd_noise_endurance_results.json'
    out.write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    print('JSON:',out)
    return 0 if all(r['return_code']==0 and r.get('dop_marker_ok') for r in results) else 2

if __name__=='__main__': raise SystemExit(main())
