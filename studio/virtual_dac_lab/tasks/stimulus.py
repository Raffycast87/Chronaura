from __future__ import annotations
from pathlib import Path
import random,struct,math
from ..domain.store import atomic_json
from .common import now,digest

def generate_dither(p,workspace:Path):
    n=p["samples"]; seed=p["seed"]; kind=p.get("distribution","tpdf"); rng=random.Random(seed)
    stem=f"dither-{kind}-{n}-{seed}"; raw=workspace/"stimuli"/(stem+".raw")
    mean=sumsq=0.0; low=float("inf"); high=float("-inf")
    with raw.open("wb") as f:
        buf=bytearray()
        for _ in range(n):
            v=(rng.random()-0.5)+(rng.random()-0.5) if kind=="tpdf" else (rng.random()-0.5 if kind=="rectangular" else 0.0)
            mean+=v; sumsq+=v*v; low=min(low,v); high=max(high,v); buf.extend(struct.pack("<f",v))
            if len(buf)>=65536: f.write(buf);buf.clear()
        if buf:f.write(buf)
    meta={"schema":"chronaura-dither-stimulus/1","file":raw.name,"format":"float32-le","units":"LSB24","distribution":kind,
      "samples":n,"seed":seed,"mean_lsb":mean/n,"rms_lsb":math.sqrt(sumsq/n),"min_lsb":low,"max_lsb":high,
      "sha256":digest(raw),"size_bytes":raw.stat().st_size,"created_at":now(),"runtime_eligible":False,
      "warning":"Stimolo RAW offline riproducibile; non è una tabella per il runtime. Il motore mantiene il proprio generatore TPDF per campione."}
    atomic_json(raw.with_suffix(raw.suffix+".json"),meta);return meta
