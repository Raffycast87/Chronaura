#!/usr/bin/env python3
"""Ed25519 signing and verification for official ChronAura data components.

Only validated data artifacts (CAF/CAEQ) are packaged here. Modulator kernels
remain compiled into the engine and cannot be imported as executable plugins.
"""
from __future__ import annotations
import hashlib, json, os, zipfile, tempfile, stat
from pathlib import Path
from strict_json import loads_strict, read_json_file


def _read_regular_bytes(path, maximum):
    p=Path(path)
    current=Path(os.path.abspath(p))
    for item in list(reversed(current.parents))+[current]:
        info=os.lstat(item)
        if stat.S_ISLNK(info.st_mode): raise ValueError(f"symlink non ammesso nel percorso: {item}")
    fd=os.open(p,os.O_RDONLY|getattr(os,'O_NOFOLLOW',0))
    try:
        before=os.fstat(fd)
        if not stat.S_ISREG(before.st_mode) or before.st_size<0 or before.st_size>maximum:
            raise ValueError("file non regolare o oltre il limite")
        chunks=[]; remaining=maximum+1
        while remaining:
            block=os.read(fd,min(65536,remaining))
            if not block: break
            chunks.append(block); remaining-=len(block)
        raw=b''.join(chunks); after=os.fstat(fd)
        if len(raw)!=before.st_size or (before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns)!=(after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns):
            raise ValueError("file modificato durante la lettura")
        return raw
    finally: os.close(fd)


def _crypto():
    try:
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from cryptography.hazmat.primitives import serialization
        return Ed25519PrivateKey, serialization
    except ImportError as exc:
        raise RuntimeError("Per la firma ufficiale installare il pacchetto Python 'cryptography'") from exc


def canonical_json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def generate_keypair(private_path, public_path):
    Ed25519PrivateKey, serialization = _crypto()
    private = Ed25519PrivateKey.generate()
    priv = private.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                 serialization.NoEncryption())
    pub = private.public_key().public_bytes(serialization.Encoding.PEM,
                                            serialization.PublicFormat.SubjectPublicKeyInfo)
    pp, qp = Path(private_path), Path(public_path)
    pp.parent.mkdir(parents=True, exist_ok=True); qp.parent.mkdir(parents=True, exist_ok=True)
    pp.write_bytes(priv); os.chmod(pp, 0o600)
    qp.write_bytes(pub); os.chmod(qp, 0o644)
    return {"private_key": str(pp), "public_key": str(qp), "public_key_sha256": sha256_bytes(pub)}


def sign_component(manifest_path, artifact_path, private_key_path, output_path):
    Ed25519PrivateKey, serialization = _crypto()
    manifest = read_json_file(manifest_path, max_bytes=1_048_576)
    artifact = Path(artifact_path)
    if not artifact.is_file() or artifact.is_symlink(): raise ValueError("artefatto assente o non regolare")
    if manifest.get("runtime_eligible") is not True: raise ValueError("promozione bloccata: componente non runtime-qualified")
    if (manifest.get("qualification") or {}).get("state") != "runtime-qualified":
        raise ValueError("qualifica hardware locale mancante")
    digest = sha256_bytes(artifact.read_bytes())
    if manifest.get("sha256") != digest: raise ValueError("SHA-256 artefatto diverso dal manifest")
    if manifest.get("target_fingerprint") != (manifest.get("qualification") or {}).get("target_fingerprint"):
        raise ValueError("qualifica non legata all'Hardware Target dichiarato")
    release_manifest = dict(manifest)
    # Do not leak host-local absolute paths into distributable component packages.
    release_manifest.pop("path", None)
    release_manifest["artifact_size_bytes"] = artifact.stat().st_size
    release_manifest["release_schema"] = "chronaura-official-component/1"
    payload = canonical_json(release_manifest)
    private = serialization.load_pem_private_key(_read_regular_bytes(private_key_path,16_384), password=None)
    if not isinstance(private, Ed25519PrivateKey): raise ValueError("la chiave di firma deve essere Ed25519")
    signature = private.sign(payload)
    public = private.public_key().public_bytes(serialization.Encoding.PEM,
                                                serialization.PublicFormat.SubjectPublicKeyInfo)
    out = Path(output_path); out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", payload + b"\n")
        z.write(artifact, artifact.name)
        z.writestr("manifest.ed25519", signature)
        z.writestr("signing-key-fingerprint.txt", sha256_bytes(public).encode("ascii") + b"\n")
    return {"path": str(out), "sha256": sha256_bytes(out.read_bytes()),
            "public_key_sha256": sha256_bytes(public), "component_id": release_manifest.get("id"),
            "target_fingerprint": release_manifest.get("target_fingerprint")}


def verify_package(package_path, pinned_public_key_path, max_bytes=5_000_000):
    Ed25519PrivateKey, serialization = _crypto()
    p = Path(package_path)
    if p.stat().st_size > max_bytes: raise ValueError("pacchetto oltre il limite")
    with zipfile.ZipFile(p, "r") as z:
        infos = z.infolist()
        if len(infos) != 4 or sum(i.file_size for i in infos) > max_bytes:
            raise ValueError("contenuto pacchetto non ammesso")
        names = [i.filename for i in infos]
        if len(set(names)) != len(names) or any(Path(n).name != n or n in ("", ".", "..") for n in names):
            raise ValueError("nomi file non sicuri")
        if any(((i.external_attr >> 16) & 0o170000) == 0o120000 for i in infos):
            raise ValueError("link simbolico non ammesso nel pacchetto")
        required = {"manifest.json", "manifest.ed25519", "signing-key-fingerprint.txt"}
        if not required.issubset(names): raise ValueError("firma o manifest assenti")
        manifest_raw = z.read("manifest.json")
        manifest = loads_strict(manifest_raw, max_bytes=1_048_576)
        artifact_name = (manifest.get("file") or (manifest.get("artifact") or {}).get("file"))
        if not artifact_name or Path(artifact_name).name != artifact_name or artifact_name not in names:
            raise ValueError("artefatto dichiarato non presente o percorso non sicuro")
        if manifest.get("kind") not in ("filter", "eq") or not artifact_name.lower().endswith((".caf", ".caeq")):
            raise ValueError("tipo artefatto non ammesso nel catalogo ufficiale dati")
        artifact = z.read(artifact_name)
        expected = manifest.get("sha256") or (manifest.get("artifact") or {}).get("sha256")
        if sha256_bytes(artifact) != expected: raise ValueError("hash artefatto non corrispondente")
        declared_size = manifest.get("artifact_size_bytes")
        if isinstance(declared_size, bool) or not isinstance(declared_size, int) or declared_size != len(artifact):
            raise ValueError("dimensione artefatto dichiarata non corrispondente")
        pub_bytes = _read_regular_bytes(pinned_public_key_path,16_384)
        pub = serialization.load_pem_public_key(pub_bytes)
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
        if not isinstance(pub, Ed25519PublicKey): raise ValueError("la chiave pubblica pinned non è Ed25519")
        if sha256_bytes(pub_bytes) != z.read("signing-key-fingerprint.txt").decode("ascii").strip():
            raise ValueError("fingerprint chiave non corrispondente alla chiave pubblica pinned")
        pub.verify(z.read("manifest.ed25519"), canonical_json(manifest))
        if manifest.get("release_schema") != "chronaura-official-component/1":
            raise ValueError("schema pacchetto ufficiale non riconosciuto")
        if manifest.get("runtime_eligible") is not True or (manifest.get("qualification") or {}).get("state") != "runtime-qualified":
            raise ValueError("componente firmato ma non qualificato")
        if manifest.get("target_fingerprint") != (manifest.get("qualification") or {}).get("target_fingerprint"):
            raise ValueError("qualifica non legata al target dichiarato")
        return {"valid": True, "component_id": manifest.get("id"),
                "target_fingerprint": manifest.get("target_fingerprint"), "artifact_sha256": expected}


def main():
    import argparse
    ap=argparse.ArgumentParser(description="ChronAura Ed25519 official component signing")
    sub=ap.add_subparsers(dest="command",required=True)
    kg=sub.add_parser("keygen"); kg.add_argument("--private",required=True); kg.add_argument("--public",required=True)
    vf=sub.add_parser("verify"); vf.add_argument("package"); vf.add_argument("--public",required=True)
    args=ap.parse_args()
    if args.command=="keygen": print(json.dumps(generate_keypair(args.private,args.public),indent=2))
    else: print(json.dumps(verify_package(args.package,args.public),indent=2))

if __name__ == "__main__": main()
