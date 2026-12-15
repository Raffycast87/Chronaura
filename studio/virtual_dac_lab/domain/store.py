"""Filesystem boundary for offline jobs and immutable candidate artifacts."""
from pathlib import Path
import os, json, tempfile
try:
    from ...strict_json import read_json_file
except ImportError:  # module imported with studio/ on sys.path
    from strict_json import read_json_file

def workspace_root() -> Path:
    default=Path(__file__).resolve().parents[1]/"workspace"
    return Path(os.environ.get("CHRONAURA_LAB_WORKSPACE",str(default))).expanduser().resolve()

def ensure_layout(root:Path):
    for rel in ("jobs","sources/inbox","sources/registered","reference_curves","candidates/filters","candidates/eq","candidates/modulators","candidates/e30","stimuli","renders","exports","reports","projects"):
        (root/rel).mkdir(parents=True,exist_ok=True)

def atomic_json(path:Path, value:dict):
    path.parent.mkdir(parents=True,exist_ok=True)
    data=json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False)+"\n"
    fd,tmp=tempfile.mkstemp(prefix=path.name+".",suffix=".tmp",dir=str(path.parent))
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as f: f.write(data); f.flush(); os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        try: os.unlink(tmp)
        except FileNotFoundError: pass

def load_json(path:Path, default=None):
    try: return read_json_file(path, max_bytes=1_048_576)
    except (OSError,ValueError,TypeError): return default
