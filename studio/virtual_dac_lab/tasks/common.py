from __future__ import annotations
from pathlib import Path
from datetime import datetime, timezone
import hashlib, json, re, uuid, zipfile, os
from ..domain.store import atomic_json, load_json
from ..domain.manifest import build_manifest

def now(): return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00","Z")
def digest(path:Path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for b in iter(lambda:f.read(1024*1024),b""): h.update(b)
    return h.hexdigest()
def new_id(prefix): return f"{prefix}-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:8]}"
def write_candidate_manifest(folder:Path, *, cid:str, ctype:str, artifact:Path, params:dict, sample_rate:int|None, numeric_format:str, provenance:dict, validation:dict):
    manifest=build_manifest(component_id=cid,component_type=ctype,version="0.1.0",artifact=artifact,parameters=params,
       sample_rate_hz=sample_rate,numeric_format=numeric_format,provenance=provenance,validation=validation,
       compatibility={"architecture":"x86_64","minimum_isa":"SSE2","optional_isa":["SSSE3","SSE4.1","SSE4.2"],"avx":False,"avx2":False,"fma":False,"target_fingerprint":None})
    metadata=folder/"candidate.json"
    if metadata.is_file():
        manifest["metadata"]={"filename":"candidate.json","sha256":digest(metadata),"size_bytes":metadata.stat().st_size}
    atomic_json(folder/"manifest.json",manifest)
    return manifest

def export_candidate(folder:Path,cid:str,artifact_names:list[str],workspace:Path):
    out=workspace/"exports"/(cid+".zip")
    tmp=out.with_suffix(".zip.tmp")
    with zipfile.ZipFile(tmp,"w",zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for name in artifact_names:
            p=folder/name
            if p.is_file(): z.write(p,arcname=name)
    os.replace(tmp,out)
    return {"filename":out.name,"sha256":digest(out),"size_bytes":out.stat().st_size}
