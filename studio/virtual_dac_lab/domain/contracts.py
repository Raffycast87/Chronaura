"""Strict JSON contracts shared by Studio and the offline Lab Worker."""
from __future__ import annotations
import math, re

JOB_KINDS = {
    "fir.design", "eq.design", "eq.manual", "modulator.spec", "dither.stimulus",
    "reference.register", "reference.digitize", "e30.audit", "e30.compensation",
    "render.wav", "render.cpp.wav", "validation.run"
}

ALLOWED_FIELDS = {
 "fir.design": {"oversampling","taps_per_phase","sample_rate","attenuation_db","phase","min_stopband_db","display_name"},
 "eq.design": {"name","measurement_text","target_text","sample_rate","max_bands","source_label"},
 "eq.manual": {"name","bands","sample_rate","source_label"},
 "modulator.spec": {"label","topology","order","oversampling","quantizer_bits","ntf_coefficients","notes"},
 "dither.stimulus": {"distribution","samples","seed"},
 "reference.register": {"relative_path","source_url","publisher","author","figure","domain","notes"},
 "reference.digitize": {"source_id","plot_box_px","x_min","x_max","y_min","y_max","x_unit","y_unit","x_scale","curve_rgb","tolerance"},
 "e30.audit": {"output_sample_rate_hz"},
 "e30.compensation": {"response_csv","metadata_json","max_boost_db","taps"},
 "render.wav": {"input_relative_path","candidate_id","headroom_db"},
 "render.cpp.wav": {"input_relative_path","candidate_id","headroom_db","eq","bits","dither"},
 "validation.run": {"candidate_id"},
}

def _finite_number(value, name, low, high):
    if isinstance(value, bool) or not isinstance(value, (int,float)) or not math.isfinite(float(value)) or not low <= float(value) <= high:
        raise ValueError(f"{name} deve essere finito e compreso tra {low} e {high}")
    return float(value)

def _integer(value, name, default, low, high, allowed=None):
    if value is None:
        value = default
    if type(value) is not int:
        raise ValueError(f"{name} deve essere un intero JSON")
    if not low <= value <= high or (allowed is not None and value not in allowed):
        raise ValueError(f"{name} fuori dal dominio consentito")
    return value

def validate_job(kind: str, payload: dict) -> dict:
    if kind not in JOB_KINDS: raise ValueError("tipo job non ammesso")
    if not isinstance(payload, dict): raise ValueError("payload deve essere un oggetto JSON")
    extra=set(payload)-ALLOWED_FIELDS[kind]
    if extra: raise ValueError("campi non ammessi: "+", ".join(sorted(extra)))
    p=dict(payload)
    if kind == "fir.design":
        L=_integer(p.get("oversampling"),"oversampling",8,2,16,(2,4,8,16)); T=_integer(p.get("taps_per_phase"),"taps_per_phase",128,64,512,(64,128,256,512)); fs=_integer(p.get("sample_rate"),"sample_rate",44100,44100,48000,(44100,48000))
        _finite_number(p.get("attenuation_db",140),"attenuation_db",80,180)
        _finite_number(p.get("min_stopband_db",120),"min_stopband_db",60,160)
        if p.get("phase","linear") not in ("linear","minimum"): raise ValueError("phase non valida")
        if len(str(p.get("display_name","")))>80: raise ValueError("display_name troppo lungo")
        p.update(oversampling=L,taps_per_phase=T,sample_rate=fs,attenuation_db=float(p.get("attenuation_db",140)),min_stopband_db=float(p.get("min_stopband_db",120)),phase=p.get("phase","linear"))
    elif kind == "eq.design":
        if not isinstance(p.get("measurement_text"),str) or len(p["measurement_text"].encode("utf-8"))>1_500_000: raise ValueError("measurement_text assente o troppo grande")
        if len(str(p.get("name","ChronAura EQ")))>80: raise ValueError("nome EQ troppo lungo")
        fs=_integer(p.get("sample_rate"),"sample_rate",44100,44100,192000,(44100,48000,88200,96000,176400,192000)); bands=_integer(p.get("max_bands"),"max_bands",6,1,12)
        p.update(sample_rate=fs,max_bands=bands)
    elif kind == "eq.manual":
        if not isinstance(p.get("name", "ChronAura EQ"), str) or not 3 <= len(p.get("name", "ChronAura EQ").strip()) <= 80:
            raise ValueError("name EQ deve contenere 3..80 caratteri")
        fs=_integer(p.get("sample_rate"),"sample_rate",44100,44100,192000,(44100,48000,88200,96000,176400,192000))
        bands=p.get("bands")
        if not isinstance(bands,list) or not 1 <= len(bands) <= 12:
            raise ValueError("EQ manuale: servono da 1 a 12 bande abilitate")
        if len(str(p.get("source_label","Studio Manual EQ"))) > 180:
            raise ValueError("source_label troppo lungo")
        # Numeric/type/stability checks are shared with CAEQ generation.
        from .eq_designer import validate_bands
        p["bands"] = [{k:b.get(k) for k in ("type","f","gain_db","q")} for b in bands if isinstance(b,dict)]
        if len(p["bands"]) != len(bands):
            raise ValueError("ogni banda EQ deve essere un oggetto")
        validate_bands(p["bands"], fs)
        p.update(sample_rate=fs, name=p.get("name", "ChronAura EQ").strip(), source_label=str(p.get("source_label", "Studio Manual EQ")))
    elif kind == "modulator.spec":
        if not isinstance(p.get("label"),str) or not 3<=len(p["label"].strip())<=64: raise ValueError("label deve essere 3..64 caratteri")
        if p.get("topology") not in ("error-feedback","cascade-mash","adaptive","ntf-iir","custom"): raise ValueError("topologia non valida")
        order=_integer(p.get("order"),"order",5,1,9); q=_integer(p.get("quantizer_bits"),"quantizer_bits",1,1,1)
        rates=p.get("oversampling",[8,16]); coeffs=p.get("ntf_coefficients",[])
        if not 1<=order<=9 or q!=1: raise ValueError("ordine 1..9 e quantizzatore 1-bit richiesti")
        if not isinstance(rates,list) or not rates or any(x not in (8,16) for x in rates) or len(set(rates))!=len(rates): raise ValueError("oversampling deve contenere x8 e/o x16")
        if not isinstance(coeffs,list) or len(coeffs)>64 or any(isinstance(x,bool) or not isinstance(x,(int,float)) or not math.isfinite(float(x)) for x in coeffs): raise ValueError("NTF coefficienti non validi")
        if len(str(p.get("notes","")))>4000: raise ValueError("notes troppo lunghe")
    elif kind == "dither.stimulus":
        if p.get("distribution","tpdf") not in ("tpdf","rectangular","none"): raise ValueError("distribution non valida")
        n=_integer(p.get("samples"),"samples",100000,1000,500000); seed=_integer(p.get("seed"),"seed",12345,0,2**32-1)
        p.update(samples=n,seed=seed)
    elif kind == "reference.register":
        rel=p.get("relative_path")
        if not isinstance(rel,str) or not rel.strip() or PathLike_is_absolute_or_traversal(rel): raise ValueError("relative_path deve essere relativo alla inbox Lab")
        if len(rel)>220: raise ValueError("relative_path troppo lungo")
        for k in ("source_url","publisher","author","figure","domain","notes"):
            if len(str(p.get(k,"")))>2000: raise ValueError(f"{k} troppo lungo")
    elif kind == "reference.digitize":
        if not isinstance(p.get("source_id"),str) or not re.fullmatch(r"src-[a-f0-9]{10}",p["source_id"]): raise ValueError("source_id non valido")
        box=p.get("plot_box_px")
        if not isinstance(box,list) or len(box)!=4 or any(type(x) is not int for x in box): raise ValueError("plot_box_px richiede [x0,y0,x1,y1]")
        if box[0]<0 or box[1]<0 or box[2]<=box[0] or box[3]<=box[1]: raise ValueError("plot_box_px non valido")
        for k in ("x_min","x_max","y_min","y_max"): _finite_number(p.get(k),k,-1e12,1e12)
        if p["x_min"]>=p["x_max"] or p["y_min"]>=p["y_max"]: raise ValueError("intervalli assi non validi")
        if p.get("x_scale","linear") not in ("linear","log"): raise ValueError("x_scale deve essere linear o log")
        if p.get("x_scale")=="log" and p["x_min"]<=0: raise ValueError("asse logaritmico richiede x_min > 0")
        rgb=p.get("curve_rgb")
        if not isinstance(rgb,list) or len(rgb)!=3 or any(type(x) is not int or x<0 or x>255 for x in rgb): raise ValueError("curve_rgb deve contenere tre interi 0..255")
        tol=_integer(p.get("tolerance"),"tolerance",60,1,180)
        p.update(tolerance=tol,x_scale=p.get("x_scale","linear"))
    elif kind == "e30.audit":
        fs=_integer(p.get("output_sample_rate_hz"),"output_sample_rate_hz",705600,176400,1411200,(176400,352800,705600,1411200))
        p["output_sample_rate_hz"]=fs
    elif kind == "e30.compensation":
        if not isinstance(p.get("response_csv"),str) or not isinstance(p.get("metadata_json"),str): raise ValueError("response_csv e metadata_json richiesti")
        _finite_number(p.get("max_boost_db",1.0),"max_boost_db",0,1)
        taps=_integer(p.get("taps"),"taps",2049,257,8193)
        if taps%2==0: raise ValueError("taps deve essere dispari tra 257 e 8193")
        p["taps"]=taps
    elif kind == "render.wav":
        for k in ("input_relative_path","candidate_id"):
            if not isinstance(p.get(k),str) or not p[k]: raise ValueError(f"{k} richiesto")
        if PathLike_is_absolute_or_traversal(p["input_relative_path"]): raise ValueError("input_relative_path non valido")
        _finite_number(p.get("headroom_db",3.0),"headroom_db",0,24)
    elif kind == "render.cpp.wav":
        for k in ("input_relative_path", "candidate_id"):
            if not isinstance(p.get(k), str) or not p[k]: raise ValueError(f"{k} richiesto")
        if PathLike_is_absolute_or_traversal(p["input_relative_path"]): raise ValueError("input_relative_path non valido")
        _finite_number(p.get("headroom_db", 3.0), "headroom_db", 0, 24)
        if p.get("eq", "off") not in ("off", "amir"): raise ValueError("eq deve essere off o amir")
        if _integer(p.get("bits"), "bits", 24, 16, 32, (16, 24, 32)) not in (16, 24, 32): raise ValueError("bits non validi")
        if p.get("dither", "tpdf") not in ("off", "tpdf", "hp_tpdf", "tpdf_ns1", "tpdf_ns2"): raise ValueError("dither non valida")
        p.update(eq=p.get("eq", "off"), bits=p.get("bits", 24), dither=p.get("dither", "tpdf"))
    elif kind == "validation.run":
        if not isinstance(p.get("candidate_id"),str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{2,63}",p["candidate_id"]): raise ValueError("candidate_id non valido")
    return p

def PathLike_is_absolute_or_traversal(value: str) -> bool:
    from pathlib import PurePosixPath, PureWindowsPath
    p=PurePosixPath(value); w=PureWindowsPath(value)
    return p.is_absolute() or w.is_absolute() or ".." in p.parts or ".." in w.parts or "\\" in value
