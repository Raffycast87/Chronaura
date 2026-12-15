#!/usr/bin/env python3
"""Low-priority, isolated DSP microbenchmark manager for the target host."""
from __future__ import annotations
import json, os, platform, subprocess, sys, tempfile, time
try:
    import fcntl  # POSIX advisory locks
except ImportError:  # Windows
    fcntl = None
try:
    import msvcrt  # Windows byte-range locks
except ImportError:
    msvcrt = None
from platform_paths import user_data_dir
from pathlib import Path
from datetime import datetime, timezone

HERE = Path(__file__).resolve().parent
CONFIG = Path(os.environ.get('CHRONAURA_CONFIG', HERE.parent / 'dsp-evolution' / 'config' / 'chronaura.conf'))
STAGED = Path(os.environ.get('CHRONAURA_STAGED_CONFIG', Path(os.environ.get('XDG_CONFIG_HOME', str(Path.home() / '.config'))) / 'chronaura-studio' / 'staged.json'))
REPORT = Path(os.environ.get('CHRONAURA_CPU_BENCHMARK', user_data_dir() / 'cpu-benchmark.json'))
BINARY = Path(os.environ.get('CHRONAURA_CPU_BENCH_BIN', HERE.parent / 'bin' / 'chronaura-cpu-bench'))
LOCK = REPORT.with_suffix(REPORT.suffix + '.lock')


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')


def parse_config():
    values = {}
    for raw in CONFIG.read_text(encoding='utf-8').splitlines():
        line = raw.split('#', 1)[0].strip()
        if not line or '=' not in line:
            continue
        key, value = line.split('=', 1)
        key = key.strip().lower().replace('-', '_')
        if key in values:
            raise ValueError(f'chiave duplicata: {key}')
        values[key] = value.strip()
    return values


def cpu_facts():
    raw = Path('/proc/cpuinfo').read_text(errors='replace') if Path('/proc/cpuinfo').exists() else ''
    model = next((x.split(':', 1)[1].strip() for x in raw.splitlines() if x.lower().startswith('model name')), platform.processor() or 'N/D')
    flags_line = next((x.split(':', 1)[1].strip() for x in raw.splitlines() if x.lower().startswith(('flags', 'features'))), '')
    flags = set(flags_line.split())
    isa = {'sse2': 'sse2' in flags, 'ssse3': 'ssse3' in flags, 'sse4.1': 'sse4_1' in flags, 'sse4.2': 'sse4_2' in flags,
           'avx': 'avx' in flags, 'avx2': 'avx2' in flags, 'fma': 'fma' in flags}
    signature = f"{platform.machine().lower()}|{model}|{','.join(k for k,v in sorted(isa.items()) if v)}"
    return {'model': model, 'architecture': platform.machine(), 'isa': isa, 'cpu_signature': signature}


def atomic_write(obj):
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=REPORT.name + '.', suffix='.tmp', dir=str(REPORT.parent))
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(obj, f, ensure_ascii=False, indent=2, allow_nan=False)
            f.write('\n'); f.flush(); os.fsync(f.fileno())
        os.replace(tmp, REPORT)
    finally:
        try: os.unlink(tmp)
        except FileNotFoundError: pass


def current_report():
    try:
        if REPORT.is_symlink() or not REPORT.is_file() or REPORT.stat().st_size > 65536:
            return {'state': 'invalid', 'message': 'File report non regolare o dimensione eccessiva'}
        obj = json.loads(REPORT.read_text(encoding='utf-8'))
        if not isinstance(obj, dict):
            return {'state': 'invalid', 'message': 'Il report benchmark deve essere un oggetto JSON'}
        if obj.get('state') == 'running' and time.time() - float(obj.get('started_epoch', 0)) > 180:
            return {'state': 'stale', 'message': 'Benchmark interrotto o scaduto; ripetere la misura'}
        return obj
    except FileNotFoundError:
        return {'state': 'not-run', 'message': 'Benchmark non ancora eseguito'}
    except (OSError, ValueError, json.JSONDecodeError):
        return {'state': 'invalid', 'message': 'Report benchmark illeggibile'}


def _try_lock(file_obj, blocking=False):
    if fcntl is not None:
        flags = fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB)
        fcntl.flock(file_obj.fileno(), flags)
        return
    if msvcrt is not None:
        file_obj.seek(0)
        if file_obj.read(1) == '':
            file_obj.seek(0); file_obj.write('0'); file_obj.flush()
        file_obj.seek(0)
        mode = msvcrt.LK_LOCK if blocking else msvcrt.LK_NBLCK
        msvcrt.locking(file_obj.fileno(), mode, 1)
        return
    raise OSError('locking non disponibile su questa piattaforma')


def _unlock(file_obj):
    if fcntl is not None:
        fcntl.flock(file_obj.fileno(), fcntl.LOCK_UN)
    elif msvcrt is not None:
        file_obj.seek(0); msvcrt.locking(file_obj.fileno(), msvcrt.LK_UNLCK, 1)


def start_benchmark():
    if platform.system() == 'Windows':
        return {'state': 'unavailable', 'message': 'Il microbenchmark nativo corrente usa un binario Linux. Il benchmark Windows sarà abilitato quando sarà disponibile un target Windows compilato e validato; non viene sostituito da una stima.'}
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    with LOCK.open('a+') as lock:
        try:
            _try_lock(lock, blocking=False)
        except BlockingIOError:
            return current_report() | {'state': 'running', 'message': 'Benchmark già in esecuzione'}
        existing = current_report()
        if existing.get('state') == 'running':
            return existing
        if not BINARY.is_file() or BINARY.is_symlink():
            return {'state': 'unavailable', 'message': f'Eseguibile benchmark non trovato: {BINARY}'}
        payload = {'state': 'running', 'benchmark_kind': 'dsp_microbench', 'started_at': utc_now(),
                   'started_epoch': time.time(), 'message': 'Benchmark DSP a priorità minima in esecuzione'}
        atomic_write(payload)
        try:
            subprocess.Popen([sys.executable, str(Path(__file__).resolve()), '--worker'],
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             close_fds=True, start_new_session=True,
                             env=os.environ.copy())
        except OSError as exc:
            payload.update({'state': 'failed', 'message': f'Avvio benchmark fallito: {exc}', 'finished_at': utc_now()})
            atomic_write(payload)
            return payload
        return payload


def effective_config():
    """Configured values overlaid with the staged patch, mirroring Safety.

    The benchmark must measure the configuration Safety will evaluate;
    measuring only the applied file makes a staged Direct change mismatch.
    """
    cfg = parse_config()
    try:
        staged = json.loads(STAGED.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        staged = {}
    if isinstance(staged, dict):
        for key, value in staged.items():
            if isinstance(value, bool):
                cfg[key] = 'on' if value else 'off'
            elif value is not None:
                cfg[key] = str(value)
    # Staged filters are basenames; give the native bench an absolute path
    # under a known runtime root so it measures the selected CAF geometry.
    filt = cfg.get('filter', '')
    if filt and '/' not in filt and '\\' not in filt:
        for root in (Path('/opt/chronaura-2.3/dsp-evolution/filters'),
                     HERE.parent / 'dsp-evolution' / 'filters'):
            candidate = root / filt
            if candidate.is_file():
                cfg['filter'] = str(candidate); break
    return cfg


def run_worker():
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    with LOCK.open('a+') as lock:
        _try_lock(lock, blocking=True)
        try:
            cfg = effective_config()
            rate = int(cfg.get('capture_rate', '44100'))
            if rate < 8000 or rate > 192000:
                raise ValueError('capture_rate fuori range')
            # The native bench reads a config file: pass it a temp file with
            # the effective (configured+staged) values, not the applied file.
            fd, tmp_name = tempfile.mkstemp(prefix='chronaura-bench-', suffix='.conf')
            try:
                with os.fdopen(fd, 'w', encoding='utf-8') as tmp:
                    for key, value in cfg.items():
                        tmp.write(f'{key} = {value}\n')
                proc = subprocess.run([str(BINARY), tmp_name, str(rate), '1000'],
                                      stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=150,
                                      check=False, env={**os.environ, 'OMP_NUM_THREADS': '1'})
            finally:
                try: os.unlink(tmp_name)
                except FileNotFoundError: pass
            if proc.returncode != 0:
                raise RuntimeError((proc.stderr or proc.stdout or f'codice {proc.returncode}')[-2500:])
            result = json.loads(proc.stdout)
            if result.get('state') != 'complete' or result.get('benchmark_kind') != 'dsp_microbench':
                raise ValueError('schema output del benchmark inatteso')
            facts = cpu_facts()
            result.update(facts)
            result.update({'schema': 'chronaura-dsp-microbench/1', 'cpu_signature': facts['cpu_signature'],
                           'xruns': None, 'qualified': False, 'finished_at': utc_now(),
                           'message': 'Misura DSP completata. Nessuna qualifica ALSA/realtime implicita.'})
            atomic_write(result)
        except Exception as exc:
            atomic_write({'state': 'failed', 'benchmark_kind': 'dsp_microbench', 'finished_at': utc_now(),
                          'message': str(exc)[:3000], 'qualified': False})
            return 1
    return 0


if __name__ == '__main__':
    if len(sys.argv) == 2 and sys.argv[1] == '--worker':
        raise SystemExit(run_worker())
    print(json.dumps(current_report(), ensure_ascii=False))
