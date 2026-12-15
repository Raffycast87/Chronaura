from __future__ import annotations
from pathlib import Path
import os, subprocess, shutil, json, struct, wave, tempfile
from ..domain.store import load_json, atomic_json
from .common import now, digest, new_id

def _renderer_path() -> Path:
    configured=os.environ.get("CHRONAURA_CPP_WAV_RENDERER")
    candidates=[Path(configured)] if configured else []
    root=Path(__file__).resolve().parents[3]
    candidates += [root/"build"/"chronaura_wav_renderer", root/"cmake-build-release"/"chronaura_wav_renderer", root/".sandbox-build"/"chronaura_wav_renderer"]
    found=shutil.which("chronaura_wav_renderer")
    if found: candidates.append(Path(found))
    for path in candidates:
        if path and path.is_file() and os.access(path, os.X_OK): return path.resolve()
    raise RuntimeError("Renderer DSP C++ non compilato. Eseguire il build Sandbox oppure impostare CHRONAURA_CPP_WAV_RENDERER.")

def _stream_worker_path() -> Path:
    configured=os.environ.get("CHRONAURA_CPP_PCM_STREAM_WORKER")
    candidates=[Path(configured)] if configured else []
    root=Path(__file__).resolve().parents[3]
    candidates += [root/"build"/"chronaura_pcm_stream_worker", root/"cmake-build-release"/"chronaura_pcm_stream_worker", root/".sandbox-build"/"chronaura_pcm_stream_worker"]
    found=shutil.which("chronaura_pcm_stream_worker")
    if found: candidates.append(Path(found))
    for path in candidates:
        if path and path.is_file() and os.access(path, os.X_OK): return path.resolve()
    raise RuntimeError("Worker PCM C++ non compilato. Eseguire il build Sandbox oppure impostare CHRONAURA_CPP_PCM_STREAM_WORKER.")


def _run_stream_worker(source:Path, caf:Path, output:Path, metrics:dict, params:dict):
    """Run the stateful framed worker and require byte equality with the qualified WAV oracle."""
    worker=_stream_worker_path()
    with tempfile.TemporaryDirectory(prefix="chronaura-pcm-worker-", dir=str(output.parent)) as td:
        packet_path=Path(td)/"input.packets"
        raw_path=Path(td)/"output.pcm32"
        with wave.open(str(source), "rb") as wav, packet_path.open("wb") as packets:
            if wav.getnchannels()!=2 or wav.getsampwidth() not in (2,3,4):
                raise ValueError("Worker PCM: richiesto WAV PCM16/24/32 stereo")
            width=wav.getsampwidth(); scale=float(1 << (width*8-1))
            while True:
                chunk=wav.readframes(256)
                if not chunk: break
                frames=len(chunk)//(width*2)
                packets.write(struct.pack("<I", frames))
                vals=[]
                for i in range(0,len(chunk),width):
                    raw=int.from_bytes(chunk[i:i+width],"little",signed=True)
                    vals.append(raw/scale)
                packets.write(struct.pack("<"+"d"*len(vals),*vals))
        gain=float(metrics.get("gain_db_applied", params.get("gain_db_requested", -3.0)))
        cmd=[str(worker),str(caf),str(params.get("eq","off")),str(gain),str(params.get("bits",24)),str(params.get("dither","tpdf"))]
        with packet_path.open("rb") as stdin, raw_path.open("wb") as stdout:
            run=subprocess.run(cmd,stdin=stdin,stdout=stdout,stderr=subprocess.PIPE,timeout=180,check=False)
        if run.returncode:
            raise RuntimeError("Worker PCM C++ fallito: "+run.stderr.decode("utf-8",errors="replace")[-2000:])
        output_rate=int(metrics.get("output_rate") or metrics.get("output_sample_rate_hz") or 0)
        if output_rate<=0: raise RuntimeError("Worker PCM: sample rate di uscita mancante")
        worker_wav=Path(td)/"worker-output.wav"
        with wave.open(str(worker_wav),"wb") as wav:
            wav.setnchannels(2); wav.setsampwidth(4); wav.setframerate(output_rate)
            with raw_path.open("rb") as raw:
                while True:
                    block=raw.read(256*64*8)
                    if not block: break
                    if len(block)%8: raise RuntimeError("Worker PCM: output stereo PCM32 troncato")
                    wav.writeframesraw(block)
        with wave.open(str(worker_wav),"rb") as actual, wave.open(str(output),"rb") as oracle:
            if (actual.getnchannels(),actual.getsampwidth(),actual.getframerate(),actual.getnframes()) != (oracle.getnchannels(),oracle.getsampwidth(),oracle.getframerate(),oracle.getnframes()):
                raise RuntimeError("Worker PCM: formato o durata differenti dal renderer di riferimento")
            while True:
                a=actual.readframes(4096); b=oracle.readframes(4096)
                if a!=b: raise RuntimeError("Worker PCM: equivalenza bit-exact con renderer non superata")
                if not a: break
        shutil.copyfile(worker_wav, output)
        return {"worker":"chronaura_pcm_stream_worker","bit_exact_against_renderer":True,
                "worker_report":run.stderr.decode("utf-8",errors="replace").strip()}


def render_cpp_wav(p, workspace:Path):
    root=workspace.resolve()
    source=(root/p["input_relative_path"]).resolve()
    if root not in source.parents or not source.is_file(): raise ValueError("input WAV fuori workspace o inesistente")
    if source.stat().st_size>50_000_000: raise ValueError("WAV oltre il limite di 50 MB")
    folder=root/"candidates"/"filters"/p["candidate_id"]
    folder=folder.resolve()
    if root not in folder.parents: raise ValueError("candidate path non valido")
    meta=load_json(folder/"candidate.json",None)
    if not isinstance(meta,dict) or meta.get("kind")!="fir-caf": raise ValueError("candidato FIR CAF non valido")
    caf=(folder/meta.get("file","")).resolve()
    if folder not in caf.parents or not caf.is_file(): raise ValueError("CAF candidato mancante o fuori directory")
    if digest(caf)!=meta.get("sha256"): raise ValueError("hash CAF non valido")
    renderer=_renderer_path(); rid=new_id("render")
    output=root/"renders"/(rid+".wav")
    cmd=[str(renderer),str(source),str(output),str(caf),p.get("eq", "off"),str(-float(p.get("headroom_db", 3.0))),str(p.get("bits", 24)),p.get("dither", "tpdf"),"pcm"]
    try:
        run=subprocess.run(cmd,capture_output=True,text=True,timeout=180,check=False)
    except subprocess.TimeoutExpired as exc:
        output.unlink(missing_ok=True); raise RuntimeError("Renderer C++ oltre il limite di 180 secondi") from exc
    if run.returncode!=0:
        output.unlink(missing_ok=True)
        raise RuntimeError((run.stderr or run.stdout or "Renderer C++ fallito")[-3000:])
    try: metrics=json.loads(run.stdout.strip().splitlines()[-1])
    except (ValueError,IndexError): output.unlink(missing_ok=True); raise RuntimeError("Renderer C++ non ha restituito metriche JSON valide")
    if not output.is_file() or output.stat().st_size<44 or metrics.get("status")!="PASS" or metrics.get("headroom_postcondition")!="PASS":
        output.unlink(missing_ok=True); raise RuntimeError("Post-condizioni renderer C++ non superate")
    try:
        worker_info=_run_stream_worker(source,caf,output,metrics,{"eq":p.get("eq","off"),"bits":p.get("bits",24),"dither":p.get("dither","tpdf"),"gain_db_requested":-float(p.get("headroom_db",3.0))})
    except Exception:
        output.unlink(missing_ok=True)
        raise
    report={"schema":"chronaura-cpp-render/1","render_id":rid,"renderer":"chronaura_wav_renderer","input":str(source.relative_to(root)),"output":str(output.relative_to(root)),"input_sha256":digest(source),"output_sha256":digest(output),"filter_candidate_id":p["candidate_id"],"filter_sha256":meta["sha256"],"headroom_db_requested":p.get("headroom_db", 3.0),"gain_db_requested":-float(p.get("headroom_db", 3.0)),"bits":p["bits"],"dither":p["dither"],"eq":p["eq"],"engine_realtime":False,"audio_device_opened":False,"stream_worker":worker_info,"cpp_metrics":metrics,"created_at":now()}
    atomic_json(root/"reports"/(rid+".json"),report)
    return report
