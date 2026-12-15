"""Offline modulator specification authoring; no coefficient synthesis or runtime kernel."""
from __future__ import annotations
from pathlib import Path
from ..domain.store import atomic_json
from .common import now,digest,new_id,write_candidate_manifest,export_candidate

def save_spec(p,workspace:Path):
    cid=new_id("modspec"); folder=workspace/"candidates/modulators"/cid; folder.mkdir(parents=True,exist_ok=False)
    path=folder/(cid+".json")
    spec={"schema":"chronaura-modulator-spec/1","candidate_id":cid,"label":p["label"].strip(),"topology":p["topology"],
      "order":int(p.get("order",5)),"oversampling":p.get("oversampling",[8,16]),"quantizer_bits":1,
      "ntf_coefficients":[float(x) for x in p.get("ntf_coefficients",[])],"notes":p.get("notes",""),"created_at":now(),
      "state":"SPEC_ONLY","executable":False,"runtime_eligible":False,
      "required_before_runtime":["NTF poles/stability","state bounds and overload","limit-cycle/DC input tests","long-run deterministic scalar reference","SSE2 equivalence","x8/x16 regression","target CPU deadline and p99","C++ static kernel review","hardware and listening validation"],
      "warning":"Specifica descrittiva: non contiene codice eseguibile. Il motore non carica JSON come modulatore e non genera coefficienti durante playback."}
    atomic_json(path,spec)
    candidate_meta={"candidate_id":cid,"kind":"modulator-spec","label":spec["label"],"state":"SPEC_ONLY","runtime_eligible":False,"file":path.name,"sha256":digest(path),"created_at":spec["created_at"]}
    atomic_json(folder/"candidate.json",candidate_meta)
    manifest=write_candidate_manifest(folder,cid=cid,ctype="modulator-spec",artifact=path,params={"topology":spec["topology"],"order":spec["order"],"oversampling":spec["oversampling"],"quantizer_bits":1},sample_rate=None,numeric_format="JSON descriptive spec; not executable",provenance={"source":"ChronAura Virtual DAC Lab offline specification"},validation={"executable":False,"runtime_eligible":False,"formal_modulator_qualification":False})
    export=export_candidate(folder,cid,[path.name,"candidate.json","manifest.json"],workspace)
    return {**spec,"sha256":digest(path),"manifest_sha256":digest(folder/"manifest.json"),"export":export}
