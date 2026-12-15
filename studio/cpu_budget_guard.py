#!/usr/bin/env python3
"""Realtime CPU budget assessment: only a matching measured benchmark qualifies.

The generic fallback is displayed as an engineering estimate for planning only. It
never marks the component eligible or qualified, and it is never a realtime certificate.
"""
from __future__ import annotations
import json, math, platform, struct, re
from pathlib import Path

SCHEMA = 'chronaura-cpu-budget/2'
GENERIC_DEFAULT_HZ = 1_000_000_000.0
DSP_RESERVATION = 0.65       # reserve 35% nominal core time for ALSA/kernel/capture/control
FIR_CYCLES_PER_SCALAR_MAC = 1.25  # heuristic after 2-lane SSE2 packing, including issue/load overhead
ASRC_CYCLES_PER_STEREO_FRAME = 256.0
EQ_CYCLES_PER_STEREO_FRAME = 48.0
DSD256_CYCLES_PER_BIT_PER_CHANNEL = 22.0  # deliberately conservative, unmeasured estimate


def _cpu_signature(cpu_facts):
    isa = cpu_facts.get('isa', {})
    enabled = ','.join(k for k,v in sorted(isa.items()) if v)
    return f"{platform.machine().lower()}|{cpu_facts.get('model','').strip()}|{enabled}"


def _filter_geometry(config, rate, factor):
    path = config.get('filter')
    if path:
        # Staged filters are stored by basename; resolve them under the
        # known runtime filter roots so geometry is not silently defaulted.
        candidates = [Path(str(path))]
        if '/' not in str(path) and '\\' not in str(path):
            candidates += [Path('/opt/chronaura-2.3/dsp-evolution/filters') / str(path),
                           Path(__file__).resolve().parent.parent / 'dsp-evolution' / 'filters' / str(path)]
        raw = None
        for candidate in candidates:
            try:
                raw = candidate.read_bytes(); break
            except OSError:
                continue
        try:
            if raw is None: raise OSError('filter not found')
            if len(raw) >= 28 and raw[:4] == b'CAF1':
                version, L, T, fs, phase, _ = struct.unpack('<6I', raw[4:28])
                if version == 1 and 2 <= L <= 64 and 8 <= T <= 8192 and fs == rate:
                    return int(L), int(T), 'CAF header'
        except (OSError, ValueError, struct.error):
            pass
    L = int(config.get('oversampling', factor) or factor)
    T = int(config.get('taps_per_phase', 128) or 128)
    return L, T, 'config/default geometry (filter not readable)'


def _nominal_core_hz(cpu_facts):
    # Prefer kernel frequency evidence, then cpuinfo; never infer a clock from a product name.
    for path in (Path('/sys/devices/system/cpu/cpu0/cpufreq/cpuinfo_max_freq'),):
        try:
            value = int(path.read_text().strip()) * 1000
            if 100_000_000 <= value <= 10_000_000_000:
                return float(value), 'sysfs cpuinfo_max_freq'
        except (OSError, ValueError):
            pass
    try:
        raw = Path('/proc/cpuinfo').read_text(errors='replace')
        m = re.search(r'^cpu MHz\s*:\s*([0-9.]+)', raw, re.M)
        if m:
            value = float(m.group(1)) * 1_000_000
            if 100_000_000 <= value <= 10_000_000_000:
                return value, '/proc/cpuinfo cpu MHz'
    except (OSError, ValueError):
        pass
    return GENERIC_DEFAULT_HZ, 'generic conservative fallback (unmeasured)'


def estimate_host_generic(config, cpu_facts, rate, block, factor, mode):
    L, taps, geometry_source = _filter_geometry(config, rate, factor)
    if L not in (1,2,4,8,16,32) or taps < 1 or taps > 8192:
        L, taps, geometry_source = factor, 128, 'bounded fallback geometry'
    # Approximate instruction-cycle accounting for a stereo workload. No claim is
    # made that a multiply-accumulate maps to this cost on every CPU microarchitecture.
    fir_mac_s = float(rate) * float(L) * float(taps) * 2.0
    fir_cycles_s = fir_mac_s * FIR_CYCLES_PER_SCALAR_MAC
    asrc_cycles_s = float(rate) * ASRC_CYCLES_PER_STEREO_FRAME if config.get('drift', 'on') not in (False, 'off', 'false', 0) else 0.0
    eq_on = str(config.get('eq', 'off')).lower() not in ('off', '', 'none', 'false', '0')
    eq_cycles_s = float(rate) * EQ_CYCLES_PER_STEREO_FRAME if eq_on else 0.0
    dsd_cycles_s = 0.0
    if mode in ('dsd256', 'dop256'):
        dsd_bit_clocks_s = 11_289_600.0
        # Two channels, SSE2 pair estimate represented as equivalent scalar-cycle cost.
        dsd_cycles_s = dsd_bit_clocks_s * 2.0 * DSD256_CYCLES_PER_BIT_PER_CHANNEL / 2.0
    # Control/queue/packing fixed allowance: 15% of calculated load.
    raw = fir_cycles_s + asrc_cycles_s + eq_cycles_s + dsd_cycles_s
    estimated_cycles_s = raw * 1.15 + float(rate) * 180.0
    nominal_hz, clock_source = _nominal_core_hz(cpu_facts)
    usable_hz = nominal_hz * DSP_RESERVATION
    load_pct = estimated_cycles_s / nominal_hz * 100.0
    headroom_pct = (usable_hz - estimated_cycles_s) / usable_hz * 100.0
    margin = usable_hz / estimated_cycles_s if estimated_cycles_s > 0 else float('inf')
    deadline_ms = block / rate * 1000.0
    estimated_block_ms = deadline_ms * estimated_cycles_s / nominal_hz
    return {
        'profile': 'generic-host-unmeasured-estimate',
        'profile_cpu': 'one DSP execution lane; no physical core reservation asserted',
        'nominal_core_hz': int(nominal_hz), 'clock_source': clock_source, 'usable_dsp_cycles_s': int(usable_hz),
        'estimated_cycles_s': int(estimated_cycles_s), 'estimated_block_ms': round(estimated_block_ms, 4),
        'deadline_ms': round(deadline_ms, 3), 'dsp_budget_ms': round(deadline_ms * DSP_RESERVATION, 3),
        'estimated_core_load_pct': round(load_pct, 1), 'estimated_headroom_pct_of_reserved_budget': round(headroom_pct, 1),
        'headroom_ratio': round(margin, 2), 'filter_oversampling': L, 'filter_taps_per_phase': taps,
        'filter_geometry_source': geometry_source, 'model_confidence': 'low; unmeasured analytical estimator',
        'assumptions': {'fir_cycles_per_scalar_mac': FIR_CYCLES_PER_SCALAR_MAC,
                        'asrc_cycles_per_stereo_frame': ASRC_CYCLES_PER_STEREO_FRAME,
                        'dsd256_cycles_per_bit_per_channel': DSD256_CYCLES_PER_BIT_PER_CHANNEL,
                        'dsp_reservation_pct': DSP_RESERVATION * 100.0},
        'warning': 'Stima euristica: non sostituisce benchmark fisico, misura frequenza effettiva, termica, XRUN o playback prolungato.'
    }


def evaluate_budget(config, cpu_facts, benchmark=None):
    try:
        rate = int(config.get('capture_rate', 44100) or 44100)
        block = int(config.get('dsp_block_frames', config.get('capture_period', 1024)) or 1024)
        factor = int(config.get('oversampling', 16) or 16)
    except (TypeError, ValueError):
        return {'schema':SCHEMA,'state':'blocked','eligible':False,'reason':'Parametri temporali/rate non numerici'}
    mode = str(config.get('output_mode', 'pcm')).lower()
    if str(config.get('path_mode', 'fir')).lower() == 'direct':
        factor = 1
    else:
        factor, _, _ = _filter_geometry(config, rate, factor)
    if rate < 8000 or rate > 192000 or block < 64 or block > 8192 or factor not in (1,2,4,8,16,32):
        return {'schema':SCHEMA,'state':'blocked','eligible':False,'reason':'Parametri temporali/rate fuori range'}
    deadline_ms = block / rate * 1000.0
    dsp_budget_ms = deadline_ms * DSP_RESERVATION
    expected = _cpu_signature(cpu_facts)
    if benchmark is None:
        estimate = estimate_host_generic(config, cpu_facts, rate, block, factor, mode)
        estimated = bool(estimate['estimated_cycles_s'] <= estimate['usable_dsp_cycles_s'])
        return {'schema':SCHEMA,'state':'unmeasured',
                'eligible':False, 'start_allowed':False, 'qualified':False,
                'measured':False, 'estimated':True,
                'reason':'Benchmark target assente: la stima host è solo informativa e non qualifica il profilo. Misurare sul dispositivo.',
                'required_signature':expected, **estimate}
    if benchmark.get('benchmark_kind') == 'dsp_microbench':
        try:
            measured=float(benchmark['p99_block_ms']); signature=str(benchmark['cpu_signature'])
            measured_rate=int(benchmark['sample_rate']); measured_block=int(benchmark['block_frames'])
            measured_factor=int(benchmark['oversampling']); measured_mode=str(benchmark['output_mode']).lower()
            runs=int(benchmark['runs'])
            valid=(math.isfinite(measured) and measured>0 and 1<=runs<=10000 and 16<=measured_block<=4096)
        except (KeyError,TypeError,ValueError):
            valid=False; measured=0.0; signature=''; measured_rate=measured_block=measured_factor=runs=0; measured_mode=''
        if not valid:
            return {'schema':SCHEMA,'state':'invalid-microbenchmark','eligible':False,'start_allowed':False,
                    'measured':False,'estimated':False,'qualified':False,
                    'reason':'Report microbenchmark non valido: non qualifica il profilo; ripetere la misura.'}
        match=(signature==expected and measured_rate==rate and measured_block==block and measured_factor==factor and measured_mode==mode)
        deadline=measured_block/measured_rate*1000.0 if measured_rate else 0.0
        over=measured>deadline*DSP_RESERVATION if deadline else None
        return {'schema':SCHEMA,'state':'measured-observation' if match else 'observation-mismatch',
                'eligible':False,'start_allowed':False,'measured':True,'estimated':False,'qualified':False,
                'benchmark_kind':'dsp_microbench','matches_current_host_and_config':match,
                'p99_block_ms':round(measured,4),'deadline_ms':round(deadline,3),
                'dsp_budget_ms':round(deadline*DSP_RESERVATION,3),'runs':runs,
                'cpu_cycles_per_block_p99':benchmark.get('cpu_cycles_per_block_p99'),
                'cycle_counter':benchmark.get('cycle_counter'),'xruns':None,
                'performance_observation':'above-estimated-budget' if over else 'within-estimated-budget',
                'reason':'Microbenchmark DSP osservativo; non misura ALSA/XRUN e non abilita hard-stop CPU.'}
    if benchmark.get('_invalid'):
        return {'schema':SCHEMA,'state':'invalid-benchmark','eligible':False,'start_allowed':False,
                'qualified':False,'measured':False,'reason':'Report CPU non valido: non qualifica il profilo; ripetere la misura.'}
    try:
        measured=float(benchmark['p99_block_ms']); signature=str(benchmark['cpu_signature'])
        measured_rate=int(benchmark['sample_rate']); measured_block=int(benchmark['block_frames'])
        measured_factor=int(benchmark['oversampling']); measured_mode=str(benchmark['output_mode']).lower()
        runs=int(benchmark['runs']); xrun=int(benchmark.get('xruns',-1))
    except (KeyError,TypeError,ValueError):
        return {'schema':SCHEMA,'state':'invalid-benchmark','eligible':False,'reason':'Campi benchmark mancanti/non validi'}
    if not math.isfinite(measured) or measured<=0 or runs<1000 or xrun!=0:
        return {'schema':SCHEMA,'state':'invalid-benchmark','eligible':False,'reason':'Benchmark non sufficiente: servono ≥1000 blocchi e zero XRUN'}
    match=(signature==expected and measured_rate==rate and measured_block==block and measured_factor==factor and measured_mode==mode)
    if not match:
        return {'schema':SCHEMA,'state':'mismatch','eligible':False,'reason':'Benchmark non corrisponde a CPU/ISA/configurazione correnti','required_signature':expected}
    margin=dsp_budget_ms/measured
    eligible=measured<=dsp_budget_ms and margin>=1.5
    return {'schema':SCHEMA,'state':'pass' if eligible else 'over-budget','eligible':eligible,
            'start_allowed':eligible,'qualified':eligible,'measured':True,'estimated':False,
            'deadline_ms':round(deadline_ms,3),'dsp_budget_ms':round(dsp_budget_ms,3),
            'p99_block_ms':round(measured,4),'headroom_ratio':round(margin,2),
            'required_headroom_ratio':1.5,'runs':runs,'xruns':xrun}


def load_benchmark(path):
    if not path: return None
    p=Path(path)
    if not p.exists(): return None
    try:
        if p.is_symlink() or not p.is_file() or p.stat().st_size>65536: return {'_invalid':True}
        obj=json.loads(p.read_text(encoding='utf-8'))
        return obj if isinstance(obj,dict) else {'_invalid':True}
    except (OSError,json.JSONDecodeError): return {'_invalid':True}
