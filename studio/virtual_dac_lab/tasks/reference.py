from __future__ import annotations
from pathlib import Path
import json, shutil, uuid, csv, math
from ..domain.store import atomic_json, load_json
from .common import now, digest, new_id

IMAGE_EXT={".png",".jpg",".jpeg",".bmp",".tif",".tiff"}
ALLOWED_EXT=IMAGE_EXT|{".csv",".frd",".txt",".pdf"}

def register_source(payload:dict, workspace:Path):
    workspace=workspace.resolve()
    inbox=(workspace/"sources/inbox").resolve()
    rel=payload["relative_path"]
    src=(inbox/rel).resolve()
    if inbox not in src.parents or not src.is_file(): raise ValueError("sorgente assente o fuori da sources/inbox")
    if src.suffix.lower() not in ALLOWED_EXT: raise ValueError("estensione sorgente non supportata")
    sid="src-"+uuid.uuid4().hex[:10]
    folder=workspace/"sources/registered"/sid; folder.mkdir(parents=True,exist_ok=False)
    dst=folder/("source"+src.suffix.lower()); shutil.copy2(src,dst)
    meta={"schema":"chronaura-source/1","source_id":sid,"filename":src.name,"relative_path":str(dst.relative_to(workspace)),
       "sha256":digest(dst),"size_bytes":dst.stat().st_size,"source_url":payload.get("source_url",""),
       "publisher":payload.get("publisher",""),"author":payload.get("author",""),"figure":payload.get("figure",""),
       "domain":payload.get("domain","unspecified"),"notes":payload.get("notes",""),"registered_at":now(),
       "state":"SOURCE_REGISTERED","visual_audit_required":dst.suffix.lower() in IMAGE_EXT or dst.suffix.lower()==".pdf"}
    atomic_json(folder/"source.json",meta)
    return meta

def digitize_reference(payload:dict,workspace:Path):
    try:
        from PIL import Image, ImageDraw
        import numpy as np
    except ImportError as exc:
        raise RuntimeError("Curve Digitizer richiede Pillow e NumPy; gli altri job Lab non ne dipendono") from exc
    workspace=workspace.resolve()
    sid=payload["source_id"]; folder=(workspace/"sources/registered"/sid).resolve()
    base=(workspace/"sources/registered").resolve()
    if base not in folder.parents or not folder.is_dir(): raise ValueError("source_id non trovato")
    meta=load_json(folder/"source.json",None)
    if not meta: raise ValueError("metadati sorgente mancanti")
    image_path=(workspace/meta["relative_path"]).resolve()
    if workspace.resolve() not in image_path.parents or not image_path.is_file(): raise ValueError("percorso immagine sorgente non valido")
    if image_path.suffix.lower() not in IMAGE_EXT: raise ValueError("la digitalizzazione raster richiede JPEG/PNG/BMP/TIFF; PDF da convertire localmente in immagine e registrare")
    if digest(image_path)!=meta["sha256"]: raise ValueError("SHA-256 sorgente non corrispondente")
    im=Image.open(image_path).convert("RGB"); a=np.asarray(im,dtype=np.int16); h,w=a.shape[:2]
    x0,y0,x1,y1=payload["plot_box_px"]
    if x1>=w or y1>=h: raise ValueError(f"plot_box_px oltre i limiti immagine {w}x{h}")
    target=np.asarray(payload["curve_rgb"],dtype=np.int16).reshape(1,1,3)
    crop=a[y0:y1+1,x0:x1+1,:]
    dist=np.sqrt(np.sum((crop-target)**2,axis=2)); mask=dist<=payload["tolerance"]
    xs=[]; ys=[]
    for col in range(mask.shape[1]):
        rows=np.flatnonzero(mask[:,col])
        if rows.size:
            # Median rejects most antialiasing/overdraw duplicates within a column.
            yy=float(np.median(rows))+y0; xx=float(col)+x0
            xs.append(xx); ys.append(yy)
    if len(xs)<20: raise ValueError(f"traccia insufficiente: {len(xs)} colonne valide, minimo 20; rivedere colore/tolleranza/plot box")
    xmin,xmax=float(payload["x_min"]),float(payload["x_max"]); ymin,ymax=float(payload["y_min"]),float(payload["y_max"])
    xv=[]; yv=[]
    for px,py in zip(xs,ys):
        tx=(px-x0)/(x1-x0); ty=1.0-(py-y0)/(y1-y0)
        xval=(10**(math.log10(xmin)+tx*(math.log10(xmax)-math.log10(xmin)))) if payload.get("x_scale")=="log" else xmin+tx*(xmax-xmin)
        yval=ymin+ty*(ymax-ymin)
        xv.append(xval); yv.append(yval)
    cid=new_id("curve")
    out=workspace/"reference_curves"/cid; out.mkdir(parents=True,exist_ok=False)
    csvpath=out/"source_pixel_trace.csv"
    with csvpath.open("w",newline="",encoding="utf-8") as f:
        wr=csv.writer(f); wr.writerow(["x_value", "y_value", "x_unit", "y_unit", "pixel_x", "pixel_y"])
        for row in zip(xv,yv,[payload.get("x_unit","unit")]*len(xv),[payload.get("y_unit","unit")]*len(yv),xs,ys): wr.writerow(row)
    preview=im.copy(); draw=ImageDraw.Draw(preview)
    draw.rectangle((x0,y0,x1,y1),outline=(255,190,0),width=2)
    draw.line(list(zip(xs,ys)),fill=(0,255,80),width=2)
    preview_path=out/"pixel_audit_preview.png"; preview.save(preview_path)
    result={"schema":"chronaura-reference-curve/1","curve_id":cid,"source_id":sid,"trace_csv":str(csvpath.relative_to(workspace)),
      "preview_png":str(preview_path.relative_to(workspace)),"sha256_trace":digest(csvpath),"sha256_preview":digest(preview_path),
      "point_count":len(xv),"coverage_percent":round(100*len(xv)/(x1-x0+1),2),"x_unit":payload.get("x_unit","unit"),"y_unit":payload.get("y_unit","unit"),
      "calibration":{"plot_box_px":[x0,y0,x1,y1],"x_range":[xmin,xmax],"y_range":[ymin,ymax],"x_scale":payload.get("x_scale","linear"),"curve_rgb":payload["curve_rgb"],"tolerance":payload["tolerance"]},
      "provenance":{"source_id":sid,"source_sha256":meta["sha256"],"source_url":meta.get("source_url"),"publisher":meta.get("publisher"),"figure":meta.get("figure")},
      "state":"DIGITIZED_UNVERIFIED","visual_audit_required":True,"physical_measurement":False,"manufacturer_coefficients":False,
      "warning":"Traccia pixel digitalizzata; non è un set di coefficienti interni del DAC né una validazione fisica. Richiede audit visivo umano e incertezza di calibrazione."}
    atomic_json(out/"curve.json",result)
    return result
