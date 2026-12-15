from __future__ import annotations
from pathlib import Path
import json, csv, math
from ..domain.store import atomic_json,load_json
from .common import now,digest,new_id,write_candidate_manifest,export_candidate

def audit_e30(p,workspace:Path,reference_root:Path):
    anchors=[(44100,20000.0,"AK4493 short-delay sharp roll-off, 44.1 kHz"),(192000,35200.0,"AK4493 slow roll-off, 192 kHz")]
    fs=p["output_sample_rate_hz"]; rows=[]
    for anchor_fs,edge,source in anchors:
        rows.append({"source_anchor_fs_hz":anchor_fs,"source_passband_edge_hz":edge,"estimated_passband_edge_hz":edge*fs/anchor_fs,
          "calculation":"edge * output_fs / source_fs","source":source,"evidence_class":"datasheet-derived normalized passband extrapolation"})
    report={"schema":"chronaura-e30-audit/1","target":"Topping E30 original / AK4493","output_sample_rate_hz":fs,
      "rows":rows,"physical_measurement":False,"unit_specific_transfer_known":False,
      "not_known":["complex analog transfer H_E30(f) for the individual unit","phase response","analog-only magnitude at the requested output rate","factory internal coefficient arrays"],
      "conclusion":"Questa estrapolazione riguarda soltanto l'ancoraggio del filtro digitale da datasheet; non è una misura dell'uscita analogica del singolo E30 e non abilita compensazione automatica.","created_at":now()}
    out=workspace/"reports"/(new_id("e30-audit")+".json");atomic_json(out,report)
    return {**report,"report_path":str(out.relative_to(workspace))}

def design_e30_compensation(p,workspace:Path):
    # This path is intentionally fail-closed until all metadata/provenance conditions are explicit.
    def safe_file(rel):
        q=(workspace/rel).resolve()
        if workspace.resolve() not in q.parents or not q.is_file(): raise ValueError("file non trovato dentro workspace")
        return q
    csv_path=safe_file(p["response_csv"]); meta_path=safe_file(p["metadata_json"])
    meta=json.loads(meta_path.read_text(encoding="utf-8"))
    required=(meta.get("response_scope")=="analog_only_magnitude" and meta.get("target_chain_sample_rate_hz")==705600
      and bool(meta.get("source_url")) and bool(meta.get("digitization_method")) and meta.get("curve_reviewed_by_human") is True)
    if not required: raise ValueError("compensazione rifiutata: metadata deve provare analog_only_magnitude, 705600 Hz, source_url, digitization_method e curve_reviewed_by_human=true")
    try:
        import numpy as np
        import pandas as pd
        from scipy.signal import firwin2
    except ImportError as e: raise RuntimeError("E30 compensation richiede numpy, pandas e scipy nell'ambiente offline") from e
    df=pd.read_csv(csv_path)
    if not {"frequency_hz","gain_db"}.issubset(df.columns): raise ValueError("CSV richiede frequency_hz,gain_db")
    df=df[["frequency_hz","gain_db"]].replace([np.inf,-np.inf],np.nan).dropna().sort_values("frequency_hz").groupby("frequency_hz",as_index=False).mean()
    f=df.frequency_hz.to_numpy(float); g=df.gain_db.to_numpy(float)
    if len(f)<10 or f[0]<0 or f[-1]<20000 or np.any(np.diff(f)<=0): raise ValueError("servono almeno 10 frequenze uniche e copertura fino a 20 kHz")
    g=g-np.interp(1000.0,f,g); boost=p.get("max_boost_db",1.0)
    corr=np.clip(-g,-boost,boost); start,end=18000.0,22050.0
    weights=np.ones_like(f); ramp=(f>start)&(f<end); weights[ramp]=(end-f[ramp])/(end-start); weights[f>=end]=0; corr*=weights
    grid=np.unique(np.concatenate(([0.0],np.linspace(10,20000,1600),[start,end,705600/2])))
    cdb=np.interp(grid,f,corr,left=corr[0],right=0.0);cdb[grid>=end]=0.0
    taps=p["taps"]; h=firwin2(taps,grid,10**(cdb/20),fs=705600,window=("kaiser",8.6));h/=np.sum(h)
    cid=new_id("e30-comp"); folder=workspace/"candidates/e30"/cid;folder.mkdir(parents=True,exist_ok=False)
    out=folder/(cid+".csv");pd.DataFrame({"tap":np.arange(len(h)),"coefficient":h}).to_csv(out,index=False,float_format="%.12g")
    report={"schema":"chronaura-e30-compensation/1","candidate_id":cid,"file":out.name,"sha256":digest(out),"taps":len(h),"sample_rate_hz":705600,
      "max_boost_db":boost,"phase_correction":"none; magnitude-only linear-phase FIR","state":"RESEARCH_ONLY","runtime_eligible":False,
      "provenance":{"response_csv":p["response_csv"],"metadata_json":p["metadata_json"]},
      "warning":"Non attivare automaticamente su E30; richiede audit della curva, simulazione e misura indipendente del singolo DAC."}
    atomic_json(folder/"candidate.json",report)
    write_candidate_manifest(folder,cid=cid,ctype="e30-compensation",artifact=out,params={"sample_rate_hz":705600,"taps":taps,"max_boost_db":boost},sample_rate=705600,numeric_format="CSV FIR coefficient table",provenance=report["provenance"],validation={"state":"RESEARCH_ONLY","physical_measurement_provenance_gate":True,"runtime_eligible":False})
    report["manifest_sha256"]=digest(folder/"manifest.json")
    report["export"]=export_candidate(folder,cid,[out.name,"candidate.json","manifest.json"],workspace)
    return report
