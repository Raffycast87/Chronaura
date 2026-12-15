#!/usr/bin/env python3
"""Run the five DSD profiles at x8/x16 through the streaming DoP256 soak runner."""
from __future__ import annotations
import argparse, json, platform, re, subprocess, time
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
PROFILES=['ca.ref.05','ca.temporal.07','ca.dynamic.05','ca.multistage.32','ca.feedback.05']
RATES=[352800,705600]
PAT=re.compile(r'RESULT profile=(\S+) input_rate=(\d+) audio_s=([0-9.]+) wall_s=([0-9.]+) realtime_factor=([0-9.]+) frames=(\d+) dop_frames=(\d+) max_v=([0-9.]+) max_state=([0-9.]+) lookahead_ms=([0-9.]+) dop_marker_check=(PASS)')

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--runner',required=True)
    ap.add_argument('--seconds',type=float,default=30.0)
    ap.add_argument('--reference-seconds',type=float,default=120.0)
    ap.add_argument('--output',default=str(ROOT/'dsp-evolution/lab_results/dsd_nonlinear_endurance_soak_latest.json'))
    ap.add_argument('--timeout',type=int,default=1800)
    args=ap.parse_args()
    runner=Path(args.runner).resolve()
    if not runner.is_file(): raise SystemExit(f'missing runner: {runner}')
    if args.seconds<=0 or args.reference_seconds<=0: raise SystemExit('durations must be positive')
    report={'schema':'chronaura-dsd-nonlinear-endurance-soak/1','timestamp_utc':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),
            'host':{'platform':platform.platform(),'machine':platform.machine()},'runs':[],'unexpected_faults':[],
            'durations':{'default_seconds':args.seconds,'reference_seconds':args.reference_seconds},
            'qualification_scope':'streaming Dsd256DoPStreamEncoder: halfband cascade + stereo modulator + DoP256 pack; no ALSA'}
    out=Path(args.output); out.parent.mkdir(parents=True,exist_ok=True)
    for rate in RATES:
        for profile in PROFILES:
            seconds=args.reference_seconds if profile=='ca.ref.05' else args.seconds
            cmd=[str(runner),str(rate),profile,str(seconds)]
            proc=subprocess.run(cmd,text=True,capture_output=True,timeout=args.timeout)
            m=PAT.search(proc.stdout)
            if proc.returncode or not m:
                item={'profile':profile,'input_rate_hz':rate,'audio_duration_s':seconds,'status':'FAIL','returncode':proc.returncode,
                      'stdout':proc.stdout[-4000:],'stderr':proc.stderr[-4000:]}
                report['unexpected_faults'].append(item)
            else:
                g=m.groups()
                item={'profile':g[0],'input_rate_hz':int(g[1]),'audio_duration_s':float(g[2]),'host_wall_s':float(g[3]),
                      'realtime_factor':float(g[4]),'input_frames':int(g[5]),'dop_frames':int(g[6]),
                      'max_quantizer_v':float(g[7]),'max_internal_state':float(g[8]),'lookahead_ms':float(g[9]),
                      'dop_marker_check':g[10],'faults':0,'status':'PASS'}
                report['runs'].append(item)
            out.write_text(json.dumps(report,indent=2),encoding='utf-8')
            print(json.dumps(item),flush=True)
    report['summary']={'expected_runs':10,'completed_runs':len(report['runs']),'pass':sum(x['status']=='PASS' for x in report['runs']),
                       'unexpected_faults':len(report['unexpected_faults'])}
    out.write_text(json.dumps(report,indent=2),encoding='utf-8')
    return 0 if report['summary']['pass']==10 and not report['unexpected_faults'] else 2
if __name__=='__main__': raise SystemExit(main())
