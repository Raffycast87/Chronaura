from __future__ import annotations
from pathlib import Path
import json,struct,math
from ..domain.store import load_json,atomic_json
from ..domain.manifest import verify_manifest
from .common import now,digest,new_id

def validate_candidate(p,workspace:Path):
    cid=p["candidate_id"]; result={"schema":"chronaura-validation-report/1","candidate_id":cid,"created_at":now(),"checks":[],"runtime_eligible":False}
    found=None;kind=None
    for k in ("filters","eq","modulators","e30"):
        base=workspace/"candidates"/k
        if base.is_dir():
            if k=="modulators":
                candidate=base/cid
                if candidate.is_dir(): found=candidate;kind=k;break
            else:
                candidate=base/cid
                if candidate.is_dir(): found=candidate;kind=k;break
    if not found: raise ValueError("candidate_id non trovato")
    manifest=load_json(found/"manifest.json",None)
    if manifest:
        check=verify_manifest(found,manifest);result["checks"].append({"id":"manifest_sha256","passed":check["passed"],"errors":check["errors"]})
    else: result["checks"].append({"id":"manifest_present","passed":False,"errors":["manifest assente"]})
    meta=load_json(found/"candidate.json",None)
    if kind=="filters" and meta:
        try:
            import numpy as np
        except ImportError as exc:
            raise RuntimeError("la validazione numerica FIR richiede NumPy") from exc
        caf=found/meta.get("file","")
        ok=caf.is_file() and digest(caf)==meta.get("sha256")
        result["checks"].append({"id":"caf_sha256","passed":ok})
        result["checks"].append({"id":"designer_stopband_verification","passed":meta.get("verification_pass") is True})
        if ok:
            raw=caf.read_bytes();hdr=len(raw)>=28 and raw[:4]==b"CAF1"
            if hdr:
                v,L,T,fs,ph,res=struct.unpack("<6I",raw[4:28]); size=len(raw)==28+L*T*8
                mat=np.frombuffer(raw[28:],dtype="<f8") if size else np.array([])
                finite=bool(mat.size and np.isfinite(mat).all())
                result["checks"].extend([{"id":"caf_header","passed":hdr and v==1 and L in (4,8,16) and T>0 and size},{"id":"caf_finite_coefficients","passed":finite}])
                if finite:
                    P=mat.reshape(L,T);phase_gain=P.sum(axis=1)
                    result["checks"].append({"id":"polyphase_dc_gain","passed":bool(np.max(np.abs(phase_gain-1.0))<=1e-5),"min":float(phase_gain.min()),"max":float(phase_gain.max())})
    elif kind=="eq" and meta:
        artifact=found/meta.get("caeq_file","");ok=artifact.is_file() and digest(artifact)==meta.get("caeq_sha256")
        result["checks"].append({"id":"caeq_sha256","passed":ok})
    elif kind=="modulators":
        candidate_meta=load_json(found/"candidate.json",{})
        spec=load_json(found/candidate_meta.get("file",""),{})
        result["checks"].append({"id":"modulator_spec_only","passed":spec.get("executable") is False and spec.get("runtime_eligible") is False and candidate_meta.get("runtime_eligible") is False})
        if candidate_meta.get("file"):
            spec_path=found/candidate_meta["file"]
            result["checks"].append({"id":"modulator_spec_sha256","passed":spec_path.is_file() and digest(spec_path)==candidate_meta.get("sha256")})
    elif kind=="e30" and meta:
        artifact=found/meta.get("file","");ok=artifact.is_file() and digest(artifact)==meta.get("sha256")
        result["checks"].append({"id":"e30_candidate_sha256","passed":ok})
    result["passed"]=bool(result["checks"]) and all(x.get("passed") is True for x in result["checks"])
    result["qualification_state"]="NUMERIC_CANDIDATE_ONLY" if result["passed"] else "FAILED_OR_INCOMPLETE"
    result["runtime_eligible"]=False
    result["warning"]="Il PASS numerico non è approvazione hardware/runtime. Qualifica VM42, benchmark, test C++/SSE2 e promozione del proprietario restano separati."
    path=workspace/"reports"/(new_id("validation")+".json");atomic_json(path,result);result["report_path"]=str(path.relative_to(workspace))
    return result
