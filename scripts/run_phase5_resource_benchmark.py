#!/usr/bin/env python3
"""Run repeated C++ phase-5 resource matrix and attach host/source provenance."""
from __future__ import annotations
import argparse,hashlib,json,platform,subprocess
from collections import defaultdict
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
SOURCES=['dsp-evolution/experiments/bench_phase5_resources.cpp','dsp-evolution/src/dsp.hpp','dsp-evolution/src/dsd_stream.hpp','dsp-evolution/src/dsd_modulator_profiles.hpp','dsp-evolution/src/adaptive_stereo_sse2.hpp','dsp-evolution/src/dsd_modulators_stereo_sse2.hpp']
CAFS=sorted(p for p in (ROOT/'dsp-evolution/filters').glob('*.caf') if p.is_file())
def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for c in iter(lambda:f.read(1<<20),b''):h.update(c)
 return h.hexdigest()
def facts():
 t=Path('/proc/cpuinfo').read_text(errors='replace') if Path('/proc/cpuinfo').exists() else ''
 model=next((x.split(':',1)[1].strip() for x in t.splitlines() if x.lower().startswith('model name')),platform.processor() or 'unknown')
 flags=set(next((x.split(':',1)[1].split() for x in t.splitlines() if x.lower().startswith('flags')),[]))
 return {'model':model,'architecture':platform.machine(),'isa_flags':{k:k in flags for k in ['sse2','ssse3','sse4_1','sse4_2','avx','avx2','fma']}}
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--binary',type=Path,default=ROOT/'.phase5-work-build/chronaura_phase5_resource_bench');ap.add_argument('--iterations',type=int,default=64);ap.add_argument('--warmup',type=int,default=8);ap.add_argument('--repeats',type=int,default=3);ap.add_argument('--output',type=Path,default=ROOT/'dsp-evolution/lab_results/phase5_resource_benchmark_latest.json');a=ap.parse_args()
 if not a.binary.is_file():raise SystemExit(f'benchmark binary not found: {a.binary}')
 a.output.parent.mkdir(parents=True,exist_ok=True);all_rows=[];base=None
 for repeat in range(1,max(1,a.repeats)+1):
  raw=a.output.with_name(a.output.stem+f'.repeat{repeat}.raw.json')
  p=subprocess.run([str(a.binary),'--iterations',str(a.iterations),'--warmup',str(a.warmup),'--output',str(raw)],cwd=ROOT,text=True,capture_output=True)
  if p.returncode:raise SystemExit((p.stdout+'\n'+p.stderr)[-6000:])
  d=json.loads(raw.read_text());raw.unlink(missing_ok=True)
  if base is None:base={k:v for k,v in d.items() if k!='rows'}
  for row in d['rows']:
   row['repeat_index']=repeat
   row['deadline_pass_p99_and_max']=row['total']['p99_ms']<=row['block_budget_ms'] and row['total']['max_ms']<=row['block_budget_ms']
   all_rows.append(row)
 groups=defaultdict(list)
 for r in all_rows:groups[(r['kind'],r['caf'],r['profile'],r['eq'])].append(r)
 aggregates=[]
 for key,rs in sorted(groups.items()):
  budget=rs[0]['block_budget_ms'];failed=[r for r in rs if not r['deadline_pass_p99_and_max']]
  aggregates.append({'kind':key[0],'caf':key[1],'profile':key[2],'eq':key[3],'trial_count':len(rs),'block_budget_ms':budget,
    'p50_ms_min':min(r['total']['p50_ms'] for r in rs),'p50_ms_max':max(r['total']['p50_ms'] for r in rs),
    'p95_ms_worst':max(r['total']['p95_ms'] for r in rs),'p99_ms_worst':max(r['total']['p99_ms'] for r in rs),
    'max_ms_worst':max(r['total']['max_ms'] for r in rs),'cpu_p99_ms_worst':max(r['cpu_total']['p99_ms'] for r in rs),'cpu_max_ms_worst':max(r['cpu_total']['max_ms'] for r in rs),'cpu_load_p99_pct_worst':max(r['single_core_cpu_p99_pct'] for r in rs),'failed_repeats':len(failed),'deadline_pass_all_repeats':not failed})
 over=[r for r in aggregates if not r['deadline_pass_all_repeats']]
 result={**(base or {}),'schema':'chronaura-phase5-resource-benchmark/2','generated_at':datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00','Z'),
   'host_facts':facts(),'source_sha256':{s:sha(ROOT/s) for s in SOURCES if (ROOT/s).is_file()},'caf_sha256':{p.name:sha(p) for p in CAFS},
   'iterations_per_repeat':a.iterations,'warmup_per_repeat':a.warmup,'repeat_count':max(1,a.repeats),'rows':all_rows,'aggregates':aggregates,
   'over_budget_combinations':over,'all_rows_within_block_budget':not over,
   'qualification_scope':'host-specific repeated synthetic C++ Sandbox timing; per-repeat p50/p95/p99/max and worst-across-repeats aggregation; not VM42 or native audio certification',
   'state':'complete','release_qualified':False}
 a.output.write_text(json.dumps(result,indent=2,allow_nan=False)+'\n')
 print(f"trials={result['repeat_count']} combinations={len(aggregates)} rows={len(all_rows)} over_budget={len(over)} output={a.output}")
 return 0
if __name__=='__main__':raise SystemExit(main())
