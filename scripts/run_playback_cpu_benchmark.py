#!/usr/bin/env python3
"""Run one-second C++ EQ-bypass playback benchmark and attach host/source provenance."""
import argparse,hashlib,json,platform,subprocess,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--binary',type=Path,default=ROOT/'.playback-build/chronaura_bench_playback_eq_bypass');ap.add_argument('--filter',type=Path,default=ROOT/'dsp-evolution/filters/x8_lin_1024.caf');ap.add_argument('--output',type=Path,default=ROOT/'dsp-evolution/lab_results/phase5_playback_cpu_benchmark_latest.json');a=ap.parse_args()
 if not a.binary.is_file():raise SystemExit(f'benchmark binary missing: {a.binary}')
 a.output.parent.mkdir(parents=True,exist_ok=True)
 with tempfile.TemporaryDirectory(prefix='chronaura-cpu-bench-') as td:
  raw=Path(td)/'raw.json';p=subprocess.run([str(a.binary),str(a.filter),str(raw)],capture_output=True,text=True)
  if p.returncode:raise SystemExit(p.stdout+'\n'+p.stderr)
  d=json.loads(raw.read_text())
 d.update({'generated_at':__import__('datetime').datetime.now(__import__('datetime').timezone.utc).isoformat(),'host':{'platform':platform.platform(),'processor':platform.processor(),'machine':platform.machine()},'filter_sha256':sha(a.filter),'source_sha256':{x:sha(ROOT/x) for x in ['dsp-evolution/src/dsp.hpp','dsp-evolution/tools/playback_wav_renderer.cpp','dsp-evolution/experiments/bench_playback_eq_bypass.cpp']},'status':'PASS' if d.get('output_bit_identical') else 'FAIL'})
 a.output.write_text(json.dumps(d,indent=2)+'\n');print(json.dumps(d,indent=2));return 0 if d['status']=='PASS' else 2
if __name__=='__main__':raise SystemExit(main())
