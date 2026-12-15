from __future__ import annotations
from pathlib import Path
import subprocess, sys, json
from ..domain.store import atomic_json, load_json
from .common import now, digest, new_id, write_candidate_manifest, export_candidate

def design_filter(p,workspace:Path,project:Path):
    cid=new_id("filter"); folder=workspace/"candidates/filters"/cid; folder.mkdir(parents=True,exist_ok=False)
    L,T,fs=p["oversampling"],p["taps_per_phase"],p["sample_rate"]; phase=p["phase"]
    name=f"candidate_x{L}_{'lin' if phase=='linear' else 'min'}_{L*T}_{fs}.caf"; caf=folder/name
    tool=project/"tools"/"design_filter.py"
    cmd=[sys.executable,str(tool),"design","--L",str(L),"--taps-per-phase",str(T),"--fs-in",str(fs),"--atten",str(p["attenuation_db"]),"--phase",phase,"-o",str(caf)]
    proc=subprocess.run(cmd,cwd=str(project),capture_output=True,text=True,timeout=240,check=False)
    if proc.returncode: raise RuntimeError("generazione CAF fallita: "+(proc.stderr or proc.stdout)[-3000:])
    verify=subprocess.run([sys.executable,str(tool),"verify",str(caf),"--min-atten",str(p["min_stopband_db"])],cwd=str(project),capture_output=True,text=True,timeout=240,check=False)
    report=load_json(Path(str(caf)+".json"),{})
    meta={"schema":"1.0","candidate_id":cid,"kind":"fir-caf","display_name":p.get("display_name") or f"Lab x{L} {phase} {L*T}",
      "file":name,"oversampling":L,"taps_per_phase":T,"total_taps":L*T,"sample_rate":fs,"phase":phase,
      "attenuation_target_db":p["attenuation_db"],"min_stopband_required_db":p["min_stopband_db"],"report":report,
      "sha256":digest(caf),"size_bytes":caf.stat().st_size,"verification_pass":verify.returncode==0,
      "verification_output":(verify.stdout or verify.stderr)[-3000:],"created_at":now(),"runtime_eligible":False,
      "state":"MODEL_VALIDATED" if verify.returncode==0 else "MODEL_DRAFT",
      "promotion_note":"La verifica numerica non è una qualifica hardware. Nessuna modifica al catalogo runtime."}
    atomic_json(folder/"candidate.json",meta)
    report_path=Path(str(caf)+".json")
    if report_path.exists(): (folder/"design-report.json").write_bytes(report_path.read_bytes())
    manifest=write_candidate_manifest(folder,cid=cid,ctype="fir-caf",artifact=caf,params={k:p[k] for k in ("oversampling","taps_per_phase","sample_rate","attenuation_db","min_stopband_db","phase")},sample_rate=fs,numeric_format="CAF1/polyphase/float64-le",provenance={"method":"sinc-kaiser + optional cepstral minimum phase","source":"ChronAura FIR Designer","source_curve_id":None},validation={"numerical_verification_pass":verify.returncode==0,"report":report},)
    export=export_candidate(folder,cid,[name,"candidate.json","manifest.json"]+( ["design-report.json"] if (folder/"design-report.json").exists() else []),workspace)
    return {**meta,"manifest_sha256":digest(folder/"manifest.json"),"export":export,"worker_stdout":proc.stdout[-1000:]}
