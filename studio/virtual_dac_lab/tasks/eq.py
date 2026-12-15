from __future__ import annotations
from pathlib import Path
import json
from ..domain.store import atomic_json
from ..domain.eq_designer import parse_measurement,parse_target,fit_eq,validate_bands,serialize_caeq,coeff_response_db
from .common import now,digest,new_id,write_candidate_manifest,export_candidate

def design_eq(p,workspace:Path):
    measurement=parse_measurement(p["measurement_text"]); target=parse_target(p.get("target_text",""))
    bands,report=fit_eq(measurement,target,p["sample_rate"],p["max_bands"])
    cid=new_id("eq"); folder=workspace/"candidates/eq"/cid; folder.mkdir(parents=True,exist_ok=False)
    name=cid+".caeq"; artifact=folder/name
    artifact.write_bytes(serialize_caeq(p.get("name","ChronAura EQ"),p["sample_rate"],bands,p.get("source_label","offline measurement")))
    meta={"schema":"chronaura-eq-candidate/1","candidate_id":cid,"kind":"parametric-eq","name":p.get("name","ChronAura EQ"),
      "sample_rate":p["sample_rate"],"bands":bands,"report":report,"caeq_file":name,"caeq_sha256":digest(artifact),
      "caeq_size_bytes":artifact.stat().st_size,"created_at":now(),"runtime_eligible":False,"phase_available":False,
      "state":"MODEL_DRAFT","provenance":{"source_label":p.get("source_label","offline measurement"),"measurement_points":len(measurement)},
      "warning":"Fit su magnitudine. Non ricostruisce fase, risposta impulsiva, stanza o risposta analogica."}
    atomic_json(folder/"candidate.json",meta)
    manifest=write_candidate_manifest(folder,cid=cid,ctype="parametric-eq",artifact=artifact,params={"sample_rate":p["sample_rate"],"bands":bands},sample_rate=p["sample_rate"],numeric_format="CAEQ text/binary-safe UTF-8",provenance=meta["provenance"],validation={"fit_rmse_db":report.get("rmse_db"),"peak_error_db":report.get("peak_error_db"),"numeric_fit_only":True})
    export=export_candidate(folder,cid,[name,"candidate.json","manifest.json"],workspace)
    return {**meta,"manifest_sha256":digest(folder/"manifest.json"),"export":export}


def design_eq_manual(p,workspace:Path):
    """Create a CAEQ candidate from explicit manual bands; remains offline/quarantined."""
    bands=validate_bands(p["bands"],p["sample_rate"])
    cid=new_id("eq"); folder=workspace/"candidates/eq"/cid; folder.mkdir(parents=True,exist_ok=False)
    name=cid+".caeq"; artifact=folder/name
    artifact.write_bytes(serialize_caeq(p.get("name","ChronAura EQ"),p["sample_rate"],bands,p.get("source_label","Studio Manual EQ")))
    fs=float(p["sample_rate"])
    f_min, f_max = 20.0, min(20000.0, fs*0.45)
    curve_f=[f_min*((f_max/f_min)**(i/120.0)) for i in range(121)]
    curve_db=[sum(coeff_response_db(b["coefficients"],freq,fs) for b in bands) for freq in curve_f]
    meta={"schema":"chronaura-eq-candidate/1","candidate_id":cid,"kind":"parametric-eq","name":p.get("name","ChronAura EQ"),
      "sample_rate":p["sample_rate"],"bands":bands,"report":{"mode":"manual-parametric","sample_rate":p["sample_rate"],
      "band_count":len(bands),"response_curve":{"frequency_hz":curve_f,"magnitude_db":curve_db},
      "peak_boost_db":max(curve_db),"peak_cut_db":min(curve_db),
      "note":"Curva digitale analitica della cascata biquad CAEQ; non è una misura acustica, non include fase/ambiente/risposta analogica."},
      "caeq_file":name,"caeq_sha256":digest(artifact),"caeq_size_bytes":artifact.stat().st_size,"created_at":now(),
      "runtime_eligible":False,"phase_available":False,"state":"MODEL_DRAFT",
      "provenance":{"source_label":p.get("source_label","Studio Manual EQ"),"measurement_points":0},
      "warning":"Candidato manuale offline. Non viene applicato al motore; importazione e qualifica restano gate separati."}
    atomic_json(folder/"candidate.json",meta)
    manifest=write_candidate_manifest(folder,cid=cid,ctype="parametric-eq",artifact=artifact,
      params={"sample_rate":p["sample_rate"],"bands":[{k:b[k] for k in ("type","f","gain_db","q")} for b in bands]},
      sample_rate=p["sample_rate"],numeric_format="CAEQ text/binary-safe UTF-8",provenance=meta["provenance"],
      validation={"manual_bands":len(bands),"numeric_stability_checked":True,"runtime_eligible":False})
    export=export_candidate(folder,cid,[name,"candidate.json","manifest.json"],workspace)
    return {**meta,"manifest_sha256":digest(folder/"manifest.json"),"export":export}
