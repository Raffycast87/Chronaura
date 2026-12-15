#!/usr/bin/env python3
"""Import and validate Lab artifacts without executing uploaded code."""
from __future__ import annotations
import hashlib, json, math, os, re, shutil, struct, zipfile, tempfile, stat, contextlib, ctypes, errno, sys
from pathlib import Path
from component_policy import validate_qualification_report, load_target, REPORT_SCHEMA
from platform_paths import user_data_dir
from strict_json import read_json_file, loads_strict, StrictJSONError

LAB=Path(os.environ.get('CHRONAURA_LAB_WORKSPACE', user_data_dir() / 'lab-workspace' if os.name == 'nt' else '/var/lib/chronaura-lab/workspace')).resolve()
STORE=Path(os.environ.get('CHRONAURA_COMPONENTS', user_data_dir() / 'components' if os.name == 'nt' else '/var/lib/chronaura-studio/components')).expanduser().absolute()
ID_RE=re.compile(r'^[A-Za-z0-9][A-Za-z0-9_-]{2,63}$')


def sha256(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''): h.update(b)
    return h.hexdigest()


def safe_id(v):
    if not isinstance(v,str) or not ID_RE.fullmatch(v): raise ValueError('ID componente non valido')
    return v


def loadj(p):
    try: return read_json_file(p, max_bytes=1_048_576)
    except (OSError, ValueError, TypeError): return None


def _safe_read_regular(path, max_bytes=50_000_000):
    """Read an untrusted candidate file without following a final symlink."""
    p=Path(path)
    flags=os.O_RDONLY|getattr(os,'O_BINARY',0)
    if hasattr(os,'O_NOFOLLOW'): flags |= os.O_NOFOLLOW
    fd=os.open(p,flags)
    try:
        before=os.fstat(fd)
        if not stat.S_ISREG(before.st_mode): raise ValueError('artefatto non regolare')
        if before.st_size<0 or before.st_size>max_bytes: raise ValueError('artefatto oltre il limite')
        chunks=[]; remaining=max_bytes+1
        while remaining:
            block=os.read(fd,min(1024*1024,remaining))
            if not block: break
            chunks.append(block); remaining-=len(block)
        data=b''.join(chunks); after=os.fstat(fd)
        if len(data)>max_bytes or len(data)!=before.st_size: raise ValueError('dimensione artefatto cambiata durante la lettura')
        if (before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns)!=(after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns):
            raise ValueError('artefatto modificato durante la lettura')
        return data
    finally: os.close(fd)


def _require_plain_directory(path, expected_parent=None):
    p=Path(path)
    try: info=p.lstat()
    except OSError: raise ValueError(f'directory richiesta assente: {p}')
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode): raise ValueError(f'directory non sicura: {p}')
    resolved=p.resolve(strict=True)
    if expected_parent is not None and resolved.parent != Path(expected_parent).resolve(strict=True):
        raise ValueError(f'directory fuori dal percorso consentito: {p}')
    return resolved


@contextlib.contextmanager
def _component_import_lock(parent, cid):
    """Serialize imports for one ID; flock is released automatically on process exit."""
    lock_dir=Path(parent)/'.import-locks'
    lock_dir.mkdir(parents=True,exist_ok=True)
    if lock_dir.is_symlink(): raise ValueError('directory lock non sicura')
    lock_path=lock_dir/(cid+'.lock')
    flags=os.O_CREAT|os.O_RDWR|getattr(os,'O_BINARY',0)
    if hasattr(os,'O_NOFOLLOW'): flags |= os.O_NOFOLLOW
    fd=os.open(lock_path,flags,0o600)
    try:
        if os.name=='nt':
            import msvcrt
            os.lseek(fd,0,os.SEEK_SET)
            try: msvcrt.locking(fd,msvcrt.LK_LOCK,1)
            except OSError as exc: raise ValueError('impossibile acquisire il lock di importazione') from exc
        else:
            import fcntl
            fcntl.flock(fd,fcntl.LOCK_EX)
        yield
    finally:
        try:
            if os.name=='nt':
                import msvcrt
                os.lseek(fd,0,os.SEEK_SET); msvcrt.locking(fd,msvcrt.LK_UNLCK,1)
            else:
                import fcntl
                fcntl.flock(fd,fcntl.LOCK_UN)
        finally: os.close(fd)


def _fsync_directory(path):
    if os.name=='nt': return
    fd=os.open(path,os.O_RDONLY|getattr(os,'O_DIRECTORY',0))
    try: os.fsync(fd)
    finally: os.close(fd)


def _ensure_no_symlink_chain(path):
    """Reject symlinked ancestors for a path that is expected to be local storage."""
    absolute=Path(os.path.abspath(path))
    chain=list(reversed(absolute.parents))+[absolute]
    for item in chain:
        try: info=os.lstat(item)
        except FileNotFoundError: continue
        if stat.S_ISLNK(info.st_mode): raise ValueError(f'percorso contiene symlink: {item}')


def _rename_directory_noreplace(source, destination):
    """Atomic directory publish which cannot replace an existing destination."""
    if os.name=='nt':
        os.rename(source,destination)  # Windows rename fails when destination exists.
        return
    # Linux renameat2(RENAME_NOREPLACE) closes the check/rename race.
    libc=ctypes.CDLL(None,use_errno=True)
    renameat2=getattr(libc,'renameat2',None)
    if renameat2 is None:
        raise OSError(errno.ENOTSUP,'renameat2(RENAME_NOREPLACE) non disponibile: fail-closed')
    renameat2.argtypes=[ctypes.c_int,ctypes.c_char_p,ctypes.c_int,ctypes.c_char_p,ctypes.c_uint]
    renameat2.restype=ctypes.c_int
    result=renameat2(-100,os.fsencode(source),-100,os.fsencode(destination),1)
    if result!=0:
        code=ctypes.get_errno()
        raise OSError(code,os.strerror(code),str(destination))


def _atomic_install_component(kind, cid, artifact_name, artifact_bytes, manifest):
    """Install a complete quarantined component by same-filesystem directory rename."""
    if not isinstance(artifact_bytes,(bytes,bytearray)) or not artifact_bytes or len(artifact_bytes)>50_000_000:
        raise ValueError('artefatto vuoto o oltre il limite di importazione')
    if not isinstance(artifact_name,str) or not artifact_name or Path(artifact_name).name!=artifact_name or artifact_name in ('.','..'):
        raise ValueError('nome artefatto non sicuro')
    _ensure_no_symlink_chain(STORE)
    parent=STORE/kind
    parent.mkdir(parents=True,exist_ok=True)
    _ensure_no_symlink_chain(parent)
    if parent.is_symlink() or not parent.is_dir(): raise ValueError('directory catalogo componenti non sicura')
    with _component_import_lock(parent,cid):
        target=parent/cid
        if target.exists() or target.is_symlink():
            raise ValueError('ID componente già presente: importazione non sovrascrive componenti esistenti')
        stage=Path(tempfile.mkdtemp(prefix=f'.{cid}.staging-',dir=str(parent)))
        try:
            os.chmod(stage,0o700)
            dest=stage/artifact_name
            flags=os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os,'O_BINARY',0)
            if hasattr(os,'O_NOFOLLOW'): flags |= os.O_NOFOLLOW
            fd=os.open(dest,flags,0o600)
            try:
                view=memoryview(bytes(artifact_bytes))
                while view:
                    written=os.write(fd,view)
                    if written<=0: raise OSError('scrittura artefatto incompleta')
                    view=view[written:]
                os.fsync(fd)
            finally: os.close(fd)
            digest=hashlib.sha256(artifact_bytes).hexdigest()
            check=_safe_read_regular(dest)
            if hashlib.sha256(check).hexdigest()!=digest or len(check)!=len(artifact_bytes):
                raise ValueError('verifica post-copia artefatto fallita')
            manifest=dict(manifest)
            manifest.update({'path':str(target/artifact_name),'file':artifact_name,
                             'sha256':digest,'artifact_size_bytes':len(artifact_bytes)})
            raw=(json.dumps(manifest,ensure_ascii=False,indent=2,allow_nan=False)+'\n').encode('utf-8')
            mpath=stage/'manifest.json'
            mfd=os.open(mpath,flags,0o600)
            try:
                view=memoryview(raw)
                while view:
                    written=os.write(mfd,view)
                    if written<=0: raise OSError('scrittura manifest incompleta')
                    view=view[written:]
                os.fsync(mfd)
            finally: os.close(mfd)
            # Re-open and strictly parse the exact file that will be committed.
            persisted=read_json_file(mpath,max_bytes=1_048_576)
            if not isinstance(persisted,dict) or persisted.get('sha256')!=digest or persisted.get('artifact_size_bytes')!=len(artifact_bytes):
                raise ValueError('verifica manifest post-scrittura fallita')
            _fsync_directory(stage)
            if target.exists() or target.is_symlink(): raise ValueError('ID componente comparso durante l’importazione')
            _rename_directory_noreplace(stage,target)  # atomic, same filesystem, refuses target races
            _fsync_directory(parent)
            return manifest
        except Exception:
            shutil.rmtree(stage,ignore_errors=True)
            raise


def verify_caf(path):
    raw=_safe_read_regular(path, max_bytes=50_000_000)
    if len(raw)<28 or raw[:4]!=b'CAF1': raise ValueError('Header CAF1 mancante')
    version,L,T,fs,phase,reserved=struct.unpack('<6I',raw[4:28])
    if version!=1 or reserved!=0 or not 2<=L<=64 or not 8<=T<=8192 or T%8 or not 8000<=fs<=192000 or phase not in (0,1):
        raise ValueError('Parametri CAF fuori range')
    if len(raw)!=28+L*T*8: raise ValueError('Dimensione CAF non coerente con L×T')
    vals=struct.unpack('<%dd'%(L*T),raw[28:])
    for p in range(L):
        row=vals[p*T:(p+1)*T]
        if not all(math.isfinite(x) for x in row) or abs(sum(row)-1)>0.01: raise ValueError(f'Fase {p}: coefficienti non finiti o somma non unitaria')
    return {'oversampling':L,'taps_per_phase':T,'sample_rate':fs,'phase':'minimum' if phase else 'linear','total_taps':L*T}


def verify_caeq(path):
    lines=_safe_read_regular(path, max_bytes=1_048_576).decode('utf-8',errors='strict').splitlines()
    if not lines or lines[0]!='CHRONAURAEQ': raise ValueError('Header CAEQ non valido')
    kv={}; bands=[]
    for ln in lines[1:]:
        if not ln or ln.startswith('#'): continue
        if '=' not in ln: raise ValueError('Riga CAEQ non valida')
        k,v=ln.split('=',1)
        if k=='band':
            a=v.split(',')
            if len(a)!=4: raise ValueError('Banda CAEQ non valida')
            kind=a[0]; f,g,q=map(float,a[1:])
            if kind not in ('peaking','highpass','highshelf') or not all(map(math.isfinite,(f,g,q))) or not 10<=f<=20000 or not .25<=q<=8 or not -12<=g<=12: raise ValueError('Parametri CAEQ fuori range')
            bands.append({'type':kind,'f':f,'gain_db':g,'q':q})
        else:
            if k in kv: raise ValueError(f'Chiave CAEQ duplicata: {k}')
            kv[k]=v
    try: fs=int(kv.get('sample_rate','0'))
    except ValueError: raise ValueError('sample_rate CAEQ non valido')
    if set(kv)-{'version','name','sample_rate','source'}: raise ValueError('Chiave CAEQ sconosciuta')
    if kv.get('version')!='1' or not 3<=len(kv.get('name',''))<=80 or len(kv.get('source',''))>180 or fs not in (44100,48000,88200,96000,176400,192000) or not bands or len(bands)>12: raise ValueError('Metadati CAEQ incompleti')
    if any(b['f'] > fs*0.45 for b in bands): raise ValueError('Banda CAEQ troppo vicina a Nyquist')
    return {'sample_rate':fs,'bands':bands,'name':kv.get('name','Custom EQ')}


def list_imported():
    out={'filters':[],'eq':[],'modulators':[]}
    for kind in out:
        folder=STORE/kind
        if not folder.is_dir(): continue
        for p in sorted(folder.glob('*/manifest.json')):
            item=loadj(p)
            if item: out[kind].append(item)
    return out


def list_available():
    out={'filters':[],'eq':[],'modulators':[]}
    for p in sorted((LAB/'candidates/filters').glob('*/candidate.json')):
        v=loadj(p)
        if v: out['filters'].append(v)
    for p in sorted((LAB/'candidates/eq').glob('*/candidate.json')):
        v=loadj(p)
        if v: out['eq'].append(v)
    for p in sorted((LAB/'candidates/modulators').glob('*.json')):
        v=loadj(p)
        if v: out['modulators'].append(v)
    return out


def import_candidate(kind, candidate_id):
    cid=safe_id(candidate_id)
    if kind not in ('filters','eq','modulators'): raise ValueError('tipo componente non ammesso')
    if kind=='filters':
        candidate_root=LAB/'candidates/filters'
        _require_plain_directory(LAB)
        _require_plain_directory(LAB/'candidates',LAB)
        root=_require_plain_directory(candidate_root,LAB/'candidates')
        src=candidate_root/cid
        _require_plain_directory(src,candidate_root)
        meta_path=src/'candidate.json'
        meta=loadj(meta_path)
        if not isinstance(meta,dict) or meta.get('candidate_id')!=cid or meta.get('kind')!='fir-caf' or meta.get('verification_pass') is not True:
            raise ValueError('filtro non verificato offline o identità non coerente')
        rel=meta.get('file')
        if not isinstance(rel,str) or not rel or Path(rel).name!=rel or rel in ('.','..'):
            raise ValueError('percorso CAF candidato non valido')
        f=src/rel
        raw=_safe_read_regular(f)
        if hashlib.sha256(raw).hexdigest()!=meta.get('sha256'): raise ValueError('integrità CAF non valida')
        facts=verify_caf_bytes(raw)
        manifest={'id':cid,'kind':'filter','display_name':str(meta.get('display_name',cid))[:120],
                  'validation':'quarantined-unqualified','runtime_eligible':False,
                  'qualification_state':'needs-local-hardware-qualification','source_trust':'untrusted-import',
                  'hardware_requirements':{'isa':['sse2'],'physical_cores':1,'ram_bytes':0,'realtime_benchmark_required':True},**facts}
        return _atomic_install_component(kind,cid,rel,raw,manifest)
    if kind=='eq':
        candidate_root=LAB/'candidates/eq'
        _require_plain_directory(LAB)
        _require_plain_directory(LAB/'candidates',LAB)
        _require_plain_directory(candidate_root,LAB/'candidates')
        src=candidate_root/cid
        _require_plain_directory(src,candidate_root)
        meta=loadj(src/'candidate.json')
        if not isinstance(meta,dict) or meta.get('candidate_id')!=cid or meta.get('kind')!='parametric-eq' or not isinstance(meta.get('bands'),list):
            raise ValueError('candidato EQ non valido o incompleto')
        rel=meta.get('caeq_file')
        if not isinstance(rel,str) or not rel or Path(rel).name!=rel or rel in ('.','..'):
            raise ValueError('percorso CAEQ candidato non valido')
        raw=_safe_read_regular(src/rel)
        if hashlib.sha256(raw).hexdigest()!=meta.get('caeq_sha256'): raise ValueError('integrità CAEQ non valida')
        facts=verify_caeq_bytes(raw)
        manifest={'id':cid,'kind':'eq','display_name':str(meta.get('name',cid))[:120],
                  'validation':'quarantined-unqualified','runtime_eligible':False,
                  'qualification_state':'needs-local-hardware-qualification','source_trust':'untrusted-import',
                  'hardware_requirements':{'isa':['sse2'],'physical_cores':1,'ram_bytes':0,'realtime_benchmark_required':True},**facts}
        return _atomic_install_component(kind,cid,rel,raw,manifest)
    candidate_root=LAB/'candidates/modulators'
    _require_plain_directory(LAB)
    _require_plain_directory(LAB/'candidates',LAB)
    _require_plain_directory(candidate_root,LAB/'candidates')
    src=candidate_root/f'{cid}.json'
    raw=_safe_read_regular(src, max_bytes=1_048_576)
    meta=loads_strict(raw,max_bytes=1_048_576)
    if not isinstance(meta,dict) or meta.get('candidate_id')!=cid or meta.get('runtime_eligible') is not False:
        raise ValueError('specifica modulatore non valida')
    manifest={'id':cid,'kind':'modulator-spec','display_name':str(meta.get('label',cid))[:120],
              'validation':'research-spec-only','runtime_eligible':False}
    return _atomic_install_component(kind,cid,'spec.json',raw,manifest)


def import_official_package(package_bytes, public_key_path):
    """Verify an owner-signed package, then import it quarantined for local requalification."""
    if not isinstance(package_bytes,(bytes,bytearray)) or not package_bytes or len(package_bytes)>5_000_000:
        raise ValueError('pacchetto ufficiale vuoto o oltre 5 MB')
    if not public_key_path or not Path(public_key_path).is_file():
        raise ValueError('chiave pubblica ufficiale pinned non configurata')
    from official_release import verify_package
    with tempfile.TemporaryDirectory(prefix='chronaura-official-import-') as td:
        pkg=Path(td)/'incoming.chronaurapkg'
        pkg.write_bytes(package_bytes)
        verified=verify_package(pkg,public_key_path)
        with zipfile.ZipFile(pkg,'r') as z:
            manifest=loads_strict(z.read('manifest.json'),max_bytes=1_048_576)
            artifact_name=manifest.get('file')
            artifact=z.read(artifact_name)
    cid=safe_id(manifest.get('id'))
    kind_map={'filter':'filters','eq':'eq'}
    kind=kind_map.get(manifest.get('kind'))
    if not kind: raise ValueError('tipo componente ufficiale non ammesso')
    if hashlib.sha256(artifact).hexdigest()!=manifest.get('sha256'):
        raise ValueError('hash artefatto del pacchetto ufficiale non valido')
    if not artifact_name or Path(artifact_name).name!=artifact_name:
        raise ValueError('nome artefatto ufficiale non sicuro')
    facts=verify_caf_bytes(artifact) if kind=='filters' else verify_caeq_bytes(artifact)
    source_qualification=manifest.get('qualification')
    source_target=manifest.get('target_fingerprint')
    local=dict(manifest)
    local.update({'source_trust':'official-signature-verified',
                  'validation':'official-signature-verified-quarantined',
                  'qualification_state':'needs-local-hardware-qualification',
                  'runtime_eligible':False,'source_target_fingerprint':source_target,
                  'source_qualification':source_qualification,'qualification':None,
                  'target_fingerprint':None,**facts})
    return _atomic_install_component(kind,cid,artifact_name,artifact,local)


def verify_caf_bytes(raw):
    with tempfile.NamedTemporaryFile(prefix='chronaura-caf-',suffix='.caf',delete=False) as tmp:
        tmp.write(raw); name=tmp.name
    try: return verify_caf(name)
    finally:
        try: os.unlink(name)
        except OSError: pass


def verify_caeq_bytes(raw):
    with tempfile.NamedTemporaryFile(prefix='chronaura-eq-',suffix='.caeq',delete=False) as tmp:
        tmp.write(raw); name=tmp.name
    try: return verify_caeq(name)
    finally:
        try: os.unlink(name)
        except OSError: pass


def component_compatibility(manifest, cpu_facts, available_memory_bytes=None, benchmark=None, target_profile=None):
    """Fail-closed local compatibility gate.

    Generic CPU compatibility is necessary but never sufficient. Runtime use
    requires a qualification report bound to the configured local target and
    to the exact artifact hash.
    """
    req=manifest.get('hardware_requirements') or {}
    blockers=[]; warnings=[]
    required_isa=set(req.get('isa', ['sse2']))
    available={k for k,v in (cpu_facts.get('isa') or {}).items() if v}
    missing=sorted(required_isa-available)
    if missing: blockers.append('ISA assente: '+', '.join(missing))
    min_cores=int(req.get('physical_cores',1) or 1)
    cores=cpu_facts.get('physical_cores')
    if cores is None: blockers.append('Topologia core fisici non rilevata')
    elif cores<min_cores: blockers.append(f'Core fisici insufficienti: {cores}/{min_cores}')
    min_ram=int(req.get('ram_bytes',0) or 0)
    if available_memory_bytes is None: blockers.append('RAM disponibile non rilevata')
    elif available_memory_bytes<min_ram: blockers.append(f'RAM insufficiente: {available_memory_bytes}/{min_ram} byte')
    if not isinstance(target_profile,dict):
        blockers.append('Hardware Target non configurato: qualifica locale impossibile')
    else:
        target_fp=target_profile.get('fingerprint')
        declared=manifest.get('target_fingerprint')
        if declared and declared != target_fp:
            blockers.append('Componente creato per un Hardware Target differente')
        qualification=manifest.get('qualification')
        if not isinstance(qualification,dict) or qualification.get('state')!='runtime-qualified' or qualification.get('target_fingerprint')!=target_fp:
            blockers.append('Componente non qualificato sul target hardware locale')
    if req.get('realtime_benchmark_required',True):
        if not isinstance(benchmark,dict):
            blockers.append('Benchmark realtime host-specific mancante')
        else:
            try:
                if int(benchmark.get('runs',0))<1000 or int(benchmark.get('xruns',-1))!=0:
                    blockers.append('Benchmark insufficiente: servono almeno 1000 blocchi e zero XRUN')
                if benchmark.get('target_fingerprint') != (target_profile or {}).get('fingerprint'):
                    blockers.append('Benchmark non legato all’Hardware Target locale')
                p99=float(benchmark['p99_block_ms']); budget=float(benchmark['dsp_budget_ms'])
                if not math.isfinite(p99) or not math.isfinite(budget) or p99<=0 or budget/p99<1.5:
                    blockers.append('Margine realtime inferiore a 1,5×')
            except (KeyError,TypeError,ValueError,ZeroDivisionError):
                blockers.append('Campi benchmark realtime non validi')
    return {'state':'incompatible' if blockers else 'compatible',
            'compatible':not blockers,'runtime_eligible':not blockers,'blockers':blockers,'warnings':warnings,
            'required_isa':sorted(required_isa),'physical_cores_required':min_cores,'ram_bytes_required':min_ram,
            'target_fingerprint':(target_profile or {}).get('fingerprint')}


def _atomic_write_bytes(path, data, mode=0o600):
    path=Path(path); path.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(prefix=path.name+'.',suffix='.tmp',dir=str(path.parent))
    try:
        os.fchmod(fd,mode) if hasattr(os,'fchmod') else None
        view=memoryview(data)
        while view:
            written=os.write(fd,view)
            if written<=0: raise OSError('scrittura sidecar incompleta')
            view=view[written:]
        os.fsync(fd); os.close(fd); fd=-1
        os.replace(tmp,path); _fsync_directory(path.parent)
    finally:
        if fd>=0: os.close(fd)
        try: os.unlink(tmp)
        except FileNotFoundError: pass


def _write_runtime_approval(component_folder, package_path, public_key_path):
    """Publish a complete signed approval bundle atomically beside the data artifact."""
    from official_release import verify_package
    verify_package(package_path,public_key_path)
    with zipfile.ZipFile(package_path,'r') as z:
        payload=loads_strict(z.read('manifest.json'),max_bytes=1_048_576)
        files={'manifest.json':z.read('manifest.json').rstrip(b'\n'),
               'manifest.ed25519':z.read('manifest.ed25519'),
               'signing-key-fingerprint.txt':z.read('signing-key-fingerprint.txt')}
    if payload.get('runtime_eligible') is not True or payload.get('release_schema')!='chronaura-official-component/1':
        raise ValueError('approval runtime firmata non eleggibile')
    folder=Path(component_folder); final=folder/'runtime-approval'
    stage=Path(tempfile.mkdtemp(prefix='.runtime-approval-staging-',dir=str(folder)))
    try:
        os.chmod(stage,0o700)
        for name,data in files.items(): _atomic_write_bytes(stage/name,data,0o600 if name!='signing-key-fingerprint.txt' else 0o644)
        # Re-read the staged bundle and verify it before publishing the directory.
        staged_manifest=read_json_file(stage/'manifest.json',max_bytes=1_048_576)
        if staged_manifest.get('sha256')!=payload.get('sha256'):
            raise ValueError('manifest approval non coerente dopo la copia')
        _fsync_directory(stage)
        if final.exists() or final.is_symlink():
            raise ValueError('runtime-approval già pubblicata: non è consentita la sovrascrittura; creare una nuova revisione del componente')
        _rename_directory_noreplace(stage,final)
        _fsync_directory(folder)
        return str(final)
    except Exception:
        shutil.rmtree(stage,ignore_errors=True)
        raise


def qualify_component(kind, component_id, report, target_profile=None):
    """Attach a target-bound qualification report to a quarantined artifact."""
    cid=safe_id(component_id)
    if kind not in ('filters','eq'):
        raise ValueError('solo CAF/CAEQ possono essere qualificati come dati; i modulatori richiedono kernel C++ integrato e test di build')
    folder=STORE/kind/cid
    _ensure_no_symlink_chain(folder)
    manifest_path=folder/'manifest.json'
    manifest=loadj(manifest_path)
    if not isinstance(manifest,dict): raise ValueError('componente importato non trovato')
    artifact=folder/manifest.get('file','')
    if not artifact.is_file() or artifact.is_symlink(): raise ValueError('artefatto componente non valido')
    digest=sha256(artifact)
    artifact_size=artifact.stat().st_size
    if manifest.get('sha256') and manifest.get('sha256')!=digest: raise ValueError('hash componente non coerente con il manifest')
    target=target_profile or load_target()
    result=validate_qualification_report(report,digest,target)
    if not result.get('eligible'):
        raise ValueError('qualifica rifiutata: '+'; '.join(result.get('blockers',[])))
    cpu=(target or {}).get('cpu',{})
    qualified_manifest=dict(manifest)
    qualified_manifest['qualification']=result
    qualified_manifest['target_fingerprint']=target['fingerprint'] if target else None
    compat=component_compatibility(qualified_manifest,cpu,(target or {}).get('memory_total_bytes'),report.get('benchmark') if isinstance(report,dict) else None,target)
    if not compat.get('runtime_eligible'):
        raise ValueError('qualifica hardware non sufficiente: '+'; '.join(compat.get('blockers',[])))
    manifest['qualification']=result
    manifest['qualification_report']=report
    manifest['target_fingerprint']=target['fingerprint']
    manifest['validation']='runtime-qualified-local-target'
    manifest['runtime_eligible']=True
    manifest['source_trust']='locally-qualified'
    manifest['artifact_size_bytes']=artifact_size
    _atomic_write_bytes(manifest_path,(json.dumps(manifest,ensure_ascii=False,indent=2,allow_nan=False)+'\n').encode('utf-8'),0o600)
    return manifest


def promote_official(kind, component_id, private_key_path=None, output_dir=None):
    """Create a signed official release package for a locally qualified data artifact."""
    cid=safe_id(component_id)
    if kind not in ('filters','eq'):
        raise ValueError('i modulatori non sono plugin dati: serve integrare il kernel C++ nel motore e superare la suite dedicata')
    folder=STORE/kind/cid
    _ensure_no_symlink_chain(folder)
    manifest_path=folder/'manifest.json'
    manifest=loadj(manifest_path)
    if not isinstance(manifest,dict) or manifest.get('runtime_eligible') is not True:
        raise ValueError('promozione bloccata: componente non qualificato localmente')
    if (manifest.get('qualification') or {}).get('state')!='runtime-qualified':
        raise ValueError('promozione bloccata: stato Runtime Qualified assente')
    key=private_key_path or os.environ.get('CHRONAURA_SIGNING_KEY')
    if not key: raise ValueError('chiave privata Ed25519 non configurata (CHRONAURA_SIGNING_KEY)')
    out_root=Path(output_dir or os.environ.get('CHRONAURA_OFFICIAL_RELEASES', user_data_dir() / 'official-releases' if os.name == 'nt' else '/var/lib/chronaura-studio/official-releases'))
    out_root.mkdir(parents=True,exist_ok=True)
    artifact=folder/manifest.get('file','')
    if not artifact.is_file() or artifact.is_symlink(): raise ValueError('artefatto ufficiale non valido')
    from official_release import sign_component
    out=out_root/f"{cid}-{manifest.get('sha256','')[:12]}.chronaurapkg"
    result=sign_component(manifest_path,artifact,key,out)
    public_key=os.environ.get('CHRONAURA_OFFICIAL_PUBLIC_KEY') or str(Path(__file__).resolve().parent/'keys'/'chronaura-official-public.pem')
    if not Path(public_key).is_file(): raise ValueError('chiave pubblica Ed25519 pinned mancante: installare CHRONAURA_OFFICIAL_PUBLIC_KEY')
    approval_path=_write_runtime_approval(folder,out,public_key)
    result['runtime_approval_path']=approval_path
    result['runtime_approval_verified']=True
    return result


def build_extended_manifest(kind, component_id, display_name, file_path, design_metrics=None,
                             hardware_requirements=None, cascade=None, acoustic_metrics=None):
    """Canonical metadata envelope. Acoustic fields are explicitly labelled measured or calculated."""
    p=Path(file_path)
    if not p.is_file() or p.is_symlink(): raise ValueError('artifact non valido')
    return {'schema':'chronaura-component-manifest/2','id':safe_id(component_id),'kind':kind,
            'display_name':str(display_name)[:120],'artifact':{'file':p.name,'sha256':sha256(p),'size_bytes':p.stat().st_size},
            'design_metrics':design_metrics or {},'cascade':cascade,
            'acoustic_metrics':{'status':'not-measured','values':{}} if acoustic_metrics is None else acoustic_metrics,
            'hardware_requirements':hardware_requirements or {'isa':['sse2'],'physical_cores':1,'ram_bytes':0,'realtime_benchmark_required':True},
            'runtime_eligible':False,'runtime_policy':'requires compatibility check and host realtime benchmark'}
