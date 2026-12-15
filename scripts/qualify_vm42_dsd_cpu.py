#!/usr/bin/env python3
"""Run the DSD x8/x16 profile throughput matrix and identify exact target CPU.

A non-VM42 host is reported as reference-only; it can never produce VM42 GO.
"""
from __future__ import annotations
import argparse, json, os, platform, re, subprocess, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROFILES = ["ca.ref.05", "ca.temporal.07", "ca.dynamic.05", "ca.multistage.32", "ca.feedback.05"]

def cpu_text():
    try: return Path('/proc/cpuinfo').read_text(errors='replace')
    except OSError: return ''

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--runner', default=str(ROOT.parent.parent/'chronaura-build-next'/'chronaura_bench_dsd_pipeline_rt'))
    ap.add_argument('--output', default=str(ROOT/'dsp-evolution/lab_results/vm42_dsd_cpu_qualification_latest.json'))
    ap.add_argument('--budget', type=float, default=0.85, help='maximum single-core realtime share')
    args=ap.parse_args()
    runner=Path(args.runner).resolve()
    if not runner.is_file(): raise SystemExit(f'benchmark runner missing: {runner}')
    info=cpu_text()
    model='unknown'
    for line in info.splitlines():
        if line.lower().startswith('model name'):
            model=line.split(':',1)[1].strip(); break
    flags=''
    for line in info.splitlines():
        if line.lower().startswith('flags'):
            flags=line.split(':',1)[1].strip().split(); break
    exact_vm42=('2957U' in model or '2957u' in model)
    start=time.time()
    proc=subprocess.run([str(runner)], text=True, capture_output=True, timeout=600)
    elapsed=time.time()-start
    if proc.returncode:
        raise SystemExit(f'benchmark failed ({proc.returncode}):\n{proc.stdout}\n{proc.stderr}')
    rows=[]
    pat=re.compile(r'rate=(\d+) profile=(.*?)\s+RT=([0-9.]+)x one-core-RT-share=\s*([0-9.]+)% digest=([0-9a-fA-F]+)')
    for line in proc.stdout.splitlines():
        m=pat.search(line)
        if m:
            rows.append({'input_rate_hz':int(m.group(1)),'profile':m.group(2),'realtime_factor':float(m.group(3)),
                         'one_core_rt_share_pct':float(m.group(4)),'digest':m.group(5)})
    expected={(r,p) for r in (352800,705600) for p in PROFILES}
    observed={(x['input_rate_hz'],x['profile']) for x in rows}
    complete=observed==expected
    budget_pass=complete and all(x['realtime_factor'] <= args.budget for x in rows)
    isa_pass=('sse2' in flags)  # CPU may expose AVX; the project binary is separately checked for SSE2-only codegen
    status='VM42_PRELIMINARY_PASS' if exact_vm42 and isa_pass and budget_pass else ('VM42_CPU_BUDGET_FAIL' if exact_vm42 and not budget_pass else ('VM42_ISA_FAIL' if exact_vm42 and not isa_pass else 'REFERENCE_HOST_ONLY'))
    report={'schema':'chronaura-vm42-dsd-cpu-qualification/1','timestamp_utc':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),
            'status':status,'host':{'platform':platform.platform(),'machine':platform.machine(),'cpu_model':model,
            'logical_cpus':os.cpu_count(),'sse2':'sse2' in flags,'sse41':'sse4_1' in flags,'sse42':'sse4_2' in flags,
            'avx':'avx' in flags,'avx2':'avx2' in flags,'fma':'fma' in flags},
            'target_requirement':'Intel Celeron 2957U (Haswell), x86-64, SSE2 baseline; no AVX/AVX2/FMA codegen',
            'exact_vm42_host':exact_vm42,'budget_single_core_realtime_factor_max':args.budget,
            'matrix_complete':complete,'matrix_expected_runs':len(expected),'matrix_observed_runs':len(rows),
            'host_has_sse2':isa_pass,'binary_isa_policy':'x86-64/SSE2 baseline; AVX/AVX2/FMA codegen disabled and verified by tools/check_vm42_isa.sh','budget_pass':budget_pass,'wall_time_s':elapsed,'runs':rows,
            'limitations':['Short benchmark matrix; not an endurance or scheduler-jitter certification.',
            'Only an exact Celeron 2957U host can produce VM42_PRELIMINARY_PASS.',
            'Final GO also requires sustained playback with actual ALSA backend, target kernel and device load.']}
    Path(args.output).write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps({'status':status,'cpu_model':model,'matrix':len(rows),'budget_pass':budget_pass,'report':args.output},indent=2))
    print(proc.stdout)
    return 0 if complete else 2
if __name__=='__main__': raise SystemExit(main())
