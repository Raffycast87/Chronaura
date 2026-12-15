from __future__ import annotations
from pathlib import Path
import struct, json
from ..domain.store import load_json
from .common import now,digest,new_id
from ..domain.store import atomic_json

def _read_caf(path):
    try:
        import numpy as np
    except ImportError as exc:
        raise RuntimeError("CAF renderer richiede NumPy") from exc
    raw=path.read_bytes()
    if len(raw)<28 or raw[:4]!=b"CAF1": raise ValueError("CAF magic/header non valido")
    ver,L,T,fs,phase,res=struct.unpack("<6I",raw[4:28])
    if ver!=1 or L not in (4,8,16) or T<1 or len(raw)!=28+L*T*8: raise ValueError("CAF header/size non valido")
    P=np.frombuffer(raw[28:],dtype="<f8").copy().reshape(L,T)
    if not np.isfinite(P).all(): raise ValueError("coefficiente CAF non finito")
    return P.T.reshape(-1),L,T,fs,phase

def render_wav(p,workspace:Path):
    try:
        import numpy as np
        import soundfile as sf
        from scipy.signal import upfirdn
    except ImportError as e: raise RuntimeError("renderer richiede soundfile e scipy") from e
    candidates=workspace/"candidates/filters"; folder=next((x for x in candidates.iterdir() if x.name==p["candidate_id"]),None)
    if not folder: raise ValueError("candidato FIR non trovato")
    meta=load_json(folder/"candidate.json",None)
    if not meta or meta.get("kind")!="fir-caf": raise ValueError("candidate.json FIR non valido")
    caf=folder/meta["file"]
    if digest(caf)!=meta.get("sha256"): raise ValueError("hash CAF non valido")
    h,L,T,fs,phase=_read_caf(caf)
    workspace=workspace.resolve()
    input_path=(workspace/p["input_relative_path"]).resolve()
    if workspace not in input_path.parents or not input_path.is_file(): raise ValueError("input WAV deve essere dentro workspace")
    x,sr=sf.read(str(input_path),dtype="float64",always_2d=True)
    if sr!=fs: raise ValueError(f"input {sr} Hz ma CAF progettato per {fs} Hz")
    if x.shape[1] not in (1,2) or len(x)==0: raise ValueError("renderer supporta WAV mono/stereo non vuoti")
    peak_in=float(np.max(np.abs(x))); gain=10**(-p.get("headroom_db",3.0)/20)
    out=np.column_stack([upfirdn(h,x[:,c],up=L)*gain for c in range(x.shape[1])])
    peak_out=float(np.max(np.abs(out)))
    if not np.isfinite(out).all(): raise ValueError("renderer ha prodotto valori non finiti")
    cid=new_id("render"); outpath=workspace/"renders"/(cid+".wav");sf.write(str(outpath),out,fs*L,subtype="PCM_32")
    report={"schema":"chronaura-virtual-render/1","render_id":cid,"input":str(input_path.relative_to(workspace)),"output":str(outpath.relative_to(workspace)),
      "input_rate_hz":sr,"output_rate_hz":sr*L,"channels":x.shape[1],"input_frames":len(x),"output_frames":len(out),
      "filter_candidate_id":p["candidate_id"],"filter_sha256":meta["sha256"],"headroom_db":p.get("headroom_db",3.0),
      "peak_input":peak_in,"peak_output":peak_out,"sha256_output":digest(outpath),"created_at":now(),
      "physical_dac_validation":False,"warning":"Render digitale offline con FIR candidato. Non simula clock, rumore, stadio analogico o risposta fisica del DAC."}
    atomic_json(workspace/"reports"/(cid+".json"),report);return report
