"""Immutable, auditable component package contract."""
from __future__ import annotations
from pathlib import Path
import hashlib, json, os, re, stat
try:
    from ...strict_json import read_json_file
except ImportError:  # module imported with studio/ on sys.path
    from strict_json import read_json_file

MANIFEST_SCHEMA="chronaura-component-manifest/1"

def sha256_file(path: Path) -> str:
    p=Path(path)
    info=p.lstat()
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
        raise ValueError("artefatto non regolare o link simbolico")
    h=hashlib.sha256()
    flags=os.O_RDONLY|getattr(os,"O_BINARY",0)|getattr(os,"O_NOFOLLOW",0)
    fd=os.open(p,flags)
    try:
        before=os.fstat(fd)
        if (before.st_dev,before.st_ino)!=(info.st_dev,info.st_ino): raise ValueError("artefatto sostituito durante l'apertura")
        for block in iter(lambda:os.read(fd,1024*1024),b""): h.update(block)
        after=os.fstat(fd)
        if (before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns)!=(after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns):
            raise ValueError("artefatto modificato durante la verifica")
    finally: os.close(fd)
    return h.hexdigest()


def load_manifest(path: Path) -> dict:
    value=read_json_file(path,max_bytes=1_048_576)
    if not isinstance(value,dict): raise ValueError("manifest deve essere un oggetto JSON")
    return value

def build_manifest(*, component_id:str, component_type:str, version:str, artifact:Path,
                   parameters:dict, sample_rate_hz:int|None, numeric_format:str,
                   provenance:dict, validation:dict, compatibility:dict) -> dict:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{2,63}",component_id): raise ValueError("component_id non valido")
    if component_type not in ("fir-caf","parametric-eq","modulator-spec","e30-compensation","reference-curve"): raise ValueError("component_type non valido")
    return {
      "schema":MANIFEST_SCHEMA,"component_id":component_id,"component_type":component_type,"version":version,
      "created_utc":__import__('datetime').datetime.now(__import__('datetime').timezone.utc).isoformat(),
      "artifact":{"filename":artifact.name,"sha256":sha256_file(artifact),"size_bytes":artifact.stat().st_size,"numeric_format":numeric_format},
      "sample_rate_hz":sample_rate_hz,"parameters":parameters,"provenance":provenance,
      "validation":validation,"compatibility":compatibility,
      "runtime_policy":{"runtime_eligible":False,"approval_state":"quarantined","generated_offline":True,
                         "engine_may_execute_only_after_external_qualification":True,
                         "engine_must_never_generate_or_mutate_coefficients_during_playback":True}
    }

def verify_manifest(folder: Path, manifest: dict) -> dict:
    errors=[]
    folder=Path(folder)
    try:
        folder_info=folder.lstat()
        if stat.S_ISLNK(folder_info.st_mode) or not stat.S_ISDIR(folder_info.st_mode):
            raise ValueError("directory componente non regolare")
        root=folder.resolve(strict=True)
    except (OSError,ValueError) as exc:
        return {"passed":False,"errors":[f"directory componente non valida: {exc}"],"runtime_eligible":False}
    if not isinstance(manifest,dict):
        return {"passed":False,"errors":["manifest non è un oggetto"],"runtime_eligible":False}
    if manifest.get("schema") != MANIFEST_SCHEMA: errors.append("schema manifest non supportato")
    cid=manifest.get("component_id")
    if not isinstance(cid,str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{2,63}",cid): errors.append("component_id non valido")
    if manifest.get("component_type") not in ("fir-caf","parametric-eq","modulator-spec","e30-compensation","reference-curve"):
        errors.append("component_type non valido")
    artifact=manifest.get("artifact")
    if not isinstance(artifact,dict): artifact={}; errors.append("sezione artifact mancante")
    name=artifact.get("filename")
    if not isinstance(name,str) or not name or Path(name).name!=name or name in (".",".."):
        errors.append("filename artefatto non valido")
    else:
        path=folder/name
        try:
            info=path.lstat()
            if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
                raise ValueError("artefatto non regolare o link simbolico")
            if path.resolve(strict=True).parent!=root: raise ValueError("artefatto fuori dalla directory componente")
            size=artifact.get("size_bytes")
            if isinstance(size,bool) or not isinstance(size,int) or size<1 or size>50_000_000:
                raise ValueError("dimensione dichiarata artefatto non valida")
            if info.st_size!=size: raise ValueError("dimensione artefatto non corrispondente")
            digest=artifact.get("sha256")
            if not isinstance(digest,str) or not re.fullmatch(r"[0-9a-f]{64}",digest):
                raise ValueError("SHA-256 dichiarato non valido")
            if sha256_file(path)!=digest: raise ValueError("SHA-256 artefatto non corrispondente")
        except (OSError,ValueError) as exc: errors.append(str(exc))
    metadata=manifest.get("metadata")
    if metadata is not None:
        meta_name=metadata.get("filename") if isinstance(metadata,dict) else None
        if not isinstance(meta_name,str) or not meta_name or Path(meta_name).name!=meta_name:
            errors.append("filename metadata non valido")
        else:
            try:
                meta_path=folder/meta_name; info=meta_path.lstat()
                if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode) or meta_path.resolve(strict=True).parent!=root:
                    raise ValueError("metadata non regolare o fuori directory")
                size=metadata.get("size_bytes"); digest=metadata.get("sha256")
                if isinstance(size,bool) or not isinstance(size,int) or size<1 or info.st_size!=size:
                    raise ValueError("dimensione metadata non corrispondente")
                if not isinstance(digest,str) or not re.fullmatch(r"[0-9a-f]{64}",digest) or sha256_file(meta_path)!=digest:
                    raise ValueError("SHA-256 metadata non corrispondente")
            except (OSError,ValueError) as exc: errors.append(str(exc))
    policy=manifest.get("runtime_policy")
    if not isinstance(policy,dict): errors.append("runtime_policy mancante")
    elif policy.get("runtime_eligible") is not False or policy.get("approval_state")!="quarantined":
        errors.append("manifest non quarantinato")
    return {"passed":not errors,"errors":errors,"runtime_eligible":False}

