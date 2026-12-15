#!/usr/bin/env python3
"""Run the real C++ DSP Sandbox stimulus matrix and attach reproducibility hashes."""
from __future__ import annotations
import argparse, hashlib, json, platform, subprocess
from datetime import datetime, timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
CAFS=["x8_lin_1024.caf","x8_min_1024.caf","x8_lin_4096.caf","x16_lin_2048.caf","x16_min_2048.caf"]
SOURCES=["dsp-evolution/tests/phase5_cpp_sandbox.cpp","dsp-evolution/src/dsp.hpp","dsp-evolution/src/dsd.hpp","dsp-evolution/src/eq.hpp"]
def sha(path:Path)->str:
    h=hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''):h.update(chunk)
    return h.hexdigest()
def cpu_facts()->dict:
    text=Path('/proc/cpuinfo').read_text(errors='replace') if Path('/proc/cpuinfo').exists() else ''
    model=next((x.split(':',1)[1].strip() for x in text.splitlines() if x.lower().startswith('model name')),platform.processor() or 'unknown')
    flags=set(next((x.split(':',1)[1].split() for x in text.splitlines() if x.lower().startswith('flags')),[]))
    return {'model':model,'architecture':platform.machine(),'isa_flags':{k:(v in flags) for k,v in {'sse2':'sse2','ssse3':'ssse3','sse4_1':'sse4_1','sse4_2':'sse4_2','avx':'avx','avx2':'avx2','fma':'fma'}.items()}}
def main()->int:
    ap=argparse.ArgumentParser();ap.add_argument('--binary',type=Path,default=ROOT/'.phase5-work-build/chronaura_phase5_cpp_sandbox');ap.add_argument('--output',type=Path,default=ROOT/'dsp-evolution/lab_results/phase5_cpp_sandbox_runtime_2026-11-17.json');args=ap.parse_args()
    if not args.binary.is_file():raise SystemExit(f'C++ Sandbox binary not found: {args.binary}')
    args.output.parent.mkdir(parents=True,exist_ok=True)
    tmp=args.output.with_suffix('.raw.json')
    filters=[ROOT/'dsp-evolution/filters'/n for n in CAFS]
    cmd=[str(args.binary),str(tmp),*[str(p) for p in filters]]
    proc=subprocess.run(cmd,cwd=ROOT,text=True,capture_output=True)
    if proc.returncode:raise SystemExit((proc.stdout+'\n'+proc.stderr)[-6000:])
    data=json.loads(tmp.read_text(encoding='utf-8'));tmp.unlink(missing_ok=True)
    data.update({'generated_at':datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00','Z'),
                 'host':cpu_facts(),'source_sha256':{s:sha(ROOT/s) for s in SOURCES if (ROOT/s).is_file()},
                 'caf_sha256':{p.name:sha(p) for p in filters},
                 'qualification_scope':'real C++ DSP Sandbox only; no native device or VM42 claim'})
    data['pass']=bool(data.get('pass')) and all(r.get('pass') for r in data.get('rows',[]))
    args.output.write_text(json.dumps(data,indent=2,ensure_ascii=False,allow_nan=False)+'\n',encoding='utf-8')
    print(f"PASS={data['pass']} rows={len(data['rows'])} output={args.output}")
    return 0 if data['pass'] else 1
if __name__=='__main__':raise SystemExit(main())
