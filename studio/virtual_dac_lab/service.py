"""Studio-side job broker. It starts offline worker processes, never DSP callbacks."""
from __future__ import annotations
from pathlib import Path
import os,sys,json,uuid,subprocess,threading,re,signal,time
from .domain.store import workspace_root,ensure_layout,atomic_json,load_json
from .domain.contracts import validate_job

STUDIO_DIR=Path(__file__).resolve().parents[1]
STATUS_PATH=Path(os.environ.get("CHRONAURA_STATUS","/run/chronaura-2.3/status.json"))
ENGINE_SERVICE=os.environ.get("CHRONAURA_ENGINE_SERVICE","chronaura-2.3-engine.service")


def engine_is_active() -> bool:
    # Explicit workstation-only override. Production systemd units must never set this.
    # It is useful when developing on a Linux PC where the ChronAura Engine service is absent.
    if os.environ.get("CHRONAURA_LAB_DEVELOPMENT_MODE") == "1":
        return os.environ.get("CHRONAURA_DSP_ENGINE_ACTIVE") == "1"
    # On target-like systemd hosts, unknown service state is fail-closed.
    if Path("/run/systemd/system").exists():
        try:
            p=subprocess.run(["systemctl","show",ENGINE_SERVICE,"--property=ActiveState","--value"],capture_output=True,text=True,timeout=2,check=False)
            state=p.stdout.strip().lower()
            if p.returncode!=0 or state not in ("active","inactive","failed","deactivating","activating"):
                return True
            return state in ("active","activating","deactivating")
        except (OSError,subprocess.TimeoutExpired): return True
    if os.environ.get("CHRONAURA_DSP_ENGINE_ACTIVE")=="1": return True
    return False

class LabService:
    def __init__(self):
        self.root=workspace_root(); self._lock=threading.Lock(); self._procs={}
        ensure_layout(self.root)

    def health(self):
        active=self.active_jobs()
        return {"ok":True,"service":"integrated-studio-offline-worker","version":"2.3.0-rc3","worker_process_separate":True,
          "engine_connection":False,"engine_active":engine_is_active(),"jobs_active":len(active),"workspace":str(self.root),
          "policy":"Offline Design — Real-Time Execution. Il worker progetta; Engine esegue soltanto componenti approvati e precaricati."}

    def _job_dir(self,jid):
        if not re.fullmatch(r"[a-f0-9]{32}",jid): raise ValueError("job_id non valido")
        p=(self.root/"jobs"/jid).resolve()
        if self.root.resolve() not in p.parents: raise ValueError("job path non valido")
        return p

    def _read_job(self,jid):
        d=self._job_dir(jid); st=load_json(d/"status.json",None)
        if not isinstance(st,dict): return None
        if st.get("state") in ("running", "cancelling"):
            pid=st.get("pid")
            if not isinstance(pid, int):
                try: pid=int((d/"worker.pid").read_text(encoding="ascii").strip())
                except (OSError,ValueError): pid=None
            alive=False
            if isinstance(pid,int):
                try:
                    os.kill(pid,0); alive=True
                    # Avoid a stale PID being mistaken for a still-running Lab worker.
                    cmdline=Path(f"/proc/{pid}/cmdline")
                    if cmdline.exists():
                        raw=cmdline.read_bytes().replace(b"\x00",b" ")
                        alive=(b"virtual_dac_lab.workers.worker" in raw and str(d).encode() in raw)
                except OSError:
                    alive=False
            if not alive:
                terminal="cancelled" if st.get("state")=="cancelling" else "failed"
                detail="worker annullato" if terminal=="cancelled" else "worker terminato senza stato finale"
                st.update(state=terminal,error=detail,updated_at=self._now());atomic_json(d/"status.json",st)
        return st

    def _now(self):
        from datetime import datetime,timezone
        return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00","Z")

    def active_jobs(self):
        out=[]
        for d in (self.root/"jobs").glob("*"):
            if not d.is_dir(): continue
            st=self._read_job(d.name) or {}
            if st.get("state") in ("queued","running","cancelling"): out.append(st)
        return out

    def list_jobs(self):
        rows=[]
        for d in (self.root/"jobs").glob("*"):
            if d.is_dir():
                st=self._read_job(d.name)
                if st: rows.append(st)
        rows.sort(key=lambda x:x.get("created_at",""),reverse=True)
        return {"jobs":rows[:30],"active_count":len([x for x in rows if x.get("state") in ("queued","running","cancelling")])}

    def list_sources(self):
        rows=[]
        for p in sorted((self.root/"sources"/"registered").glob("*/source.json")):
            meta=load_json(p,None)
            if isinstance(meta,dict): rows.append(meta)
        inbox=[]
        for p in sorted((self.root/"sources"/"inbox").iterdir()):
            if p.is_file(): inbox.append({"filename":p.name,"size_bytes":p.stat().st_size})
        return {"registered":rows,"inbox":inbox}

    def get_render(self, filename):
        if not isinstance(filename,str) or not re.fullmatch(r"render-\d{14}-[a-f0-9]{8}\.wav",filename):
            raise ValueError("nome render non valido")
        p=(self.root/"renders"/filename).resolve()
        if (self.root/"renders").resolve() not in p.parents or not p.is_file(): return None
        if p.stat().st_size>50_000_000: raise ValueError("render superiore al limite di download")
        return p.read_bytes()

    def get_export(self, filename):
        if not isinstance(filename,str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{2,120}\.zip",filename):
            raise ValueError("nome export non valido")
        p=(self.root/"exports"/filename).resolve()
        if (self.root/"exports").resolve() not in p.parents or not p.is_file(): return None
        if p.stat().st_size>10_000_000: raise ValueError("export superiore al limite di download")
        return p.read_bytes()

    def list_candidates(self):
        out={"filters":[],"eq":[],"modulators":[],"e30":[],"reference_curves":[]}
        for kind in ("filters","eq","modulators","e30"):
            base=self.root/"candidates"/kind
            for p in sorted(base.glob("*")):
                meta=load_json(p/"candidate.json",None) if p.is_dir() else load_json(p,None)
                if isinstance(meta,dict): out[kind].append(meta)
        for p in sorted((self.root/"reference_curves").glob("*/curve.json")):
            meta=load_json(p,{})
            if meta: out["reference_curves"].append(meta)
        return out

    def submit(self, body:dict):
        if set(body)!={"kind","payload"}: raise ValueError("inviare solo kind e payload")
        kind=body["kind"]; payload=validate_job(kind,body["payload"])
        if engine_is_active(): raise RuntimeError("Engine attivo: il Lab non avvia job computazionali durante la riproduzione. Arrestare l'Engine solo in una sessione di manutenzione oppure eseguire il Lab su una workstation separata.")
        with self._lock:
            active=self.active_jobs()
            if active: raise RuntimeError("un job offline è già attivo; attendere il completamento o annullarlo")
            jid=uuid.uuid4().hex; d=self.root/"jobs"/jid;d.mkdir(parents=True,exist_ok=False)
            now=self._now(); atomic_json(d/"input.json",{"job_id":jid,"kind":kind,"payload":payload})
            st={"job_id":jid,"kind":kind,"state":"queued","progress":0,"created_at":now,"updated_at":now,"pid":None}
            atomic_json(d/"status.json",st)
            env=os.environ.copy(); env["PYTHONPATH"]=str(STUDIO_DIR)+os.pathsep+env.get("PYTHONPATH","")
            env["CHRONAURA_LAB_WORKSPACE"]=str(self.root)
            for k in ("OPENBLAS_NUM_THREADS","OMP_NUM_THREADS","MKL_NUM_THREADS","NUMEXPR_NUM_THREADS"): env[k]="1"
            log=(d/"worker.log").open("wb")
            try:
                proc=subprocess.Popen([sys.executable,"-m","virtual_dac_lab.workers.worker","--job-dir",str(d)],cwd=str(STUDIO_DIR),env=env,
                    stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,close_fds=True,start_new_session=(os.name=="posix"))
                self._procs[jid]=proc
                (d/"worker.pid").write_text(str(proc.pid)+"\n",encoding="ascii")
                log.close()
            except Exception as exc:
                log.close()
                st.update(state="failed",error=f"avvio worker fallito: {exc}",updated_at=self._now())
                atomic_json(d/"status.json",st)
                raise
            return {"accepted":True,"job_id":jid,"state":"queued","worker_pid":proc.pid,"engine_untouched":True}

    def get_log(self,jid):
        path=self._job_dir(jid)/"worker.log"
        if not path.is_file(): return None
        data=path.read_bytes()
        # Bound both memory use and accidental disclosure through enormous logs.
        return data[-200_000:]

    def get_job(self,jid):
        st=self._read_job(jid)
        if not st: return None
        result=load_json(self._job_dir(jid)/"result.json",None)
        if result is not None: st["result"]=result
        return st

    def cancel(self,jid):
        st=self._read_job(jid)
        if not st: return None
        if st.get("state") not in ("queued","running","cancelling"): return {"cancelled":False,"state":st.get("state")}
        d=self._job_dir(jid); (d/"cancel.requested").write_text("cancel\n",encoding="utf-8")
        pid=st.get("pid")
        if not isinstance(pid,int):
            try: pid=int((d/"worker.pid").read_text(encoding="ascii").strip())
            except (OSError,ValueError): pid=None
        st.update(state="cancelling",updated_at=self._now());atomic_json(d/"status.json",st)
        if isinstance(pid,int):
            try:
                if os.name=="posix": os.killpg(pid,signal.SIGTERM)
                else: os.kill(pid,signal.SIGTERM)
            except OSError:
                st.update(state="cancelled",updated_at=self._now());atomic_json(d/"status.json",st)
        else:
            st.update(state="cancelled",updated_at=self._now());atomic_json(d/"status.json",st)
        return {"cancelled":True,"job_id":jid,"state":"cancelling","engine_untouched":True}

LAB_SERVICE=LabService()
