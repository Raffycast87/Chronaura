#!/usr/bin/env python3
"""ChronAura deterministic host/chain advisor; never guesses unprobed ALSA formats."""
from __future__ import annotations
import os, platform, re, shutil, subprocess
from cpu_budget_guard import evaluate_budget, load_benchmark
from pathlib import Path
from platform_paths import user_data_dir


def read(path):
    try: return Path(path).read_text(errors='replace')
    except OSError: return None


def cpu_facts():
    if platform.system() == 'Windows':
        return {'model': platform.processor() or 'unknown', 'architecture': platform.machine(),
                'logical_cpus': os.cpu_count() or 0, 'physical_cores': None, 'topology': [],
                'allowed_cpus': list(range(os.cpu_count() or 0)),
                'isa': {'sse2': None, 'ssse3': None, 'sse4.1': None, 'sse4.2': None,
                        'avx': None, 'avx2': None, 'fma': None},
                'isa_probe': 'not_available_in_python_stdlib'}
    raw=read('/proc/cpuinfo') or '' 
    model=next((ln.split(':',1)[1].strip() for ln in raw.splitlines() if ln.lower().startswith('model name')),platform.processor() or 'N/D')
    flags=set()
    for ln in raw.splitlines():
        if ln.lower().startswith('flags') or ln.lower().startswith('features'):
            flags=set(ln.split(':',1)[-1].split()); break
    ncpu=os.cpu_count() or 0
    try: affinity=sorted(os.sched_getaffinity(0))
    except (AttributeError,OSError): affinity=list(range(ncpu))
    topology=[]
    for cpu in sorted(Path('/sys/devices/system/cpu').glob('cpu[0-9]*')):
        idx=cpu.name[3:]
        try:
            package=int((cpu/'topology/physical_package_id').read_text().strip())
            core=int((cpu/'topology/core_id').read_text().strip())
            siblings=(cpu/'topology/thread_siblings_list').read_text().strip()
            topology.append({'cpu':int(idx),'package':package,'core':core,'thread_siblings':siblings})
        except (OSError,ValueError):
            topology.append({'cpu':int(idx),'package':None,'core':None,'thread_siblings':None})
    unique_cores=len({(x['package'],x['core']) for x in topology if x['package'] is not None and x['core'] is not None})
    return {'model':model,'architecture':platform.machine(),'logical_cpus':ncpu,'physical_cores':unique_cores or None,'topology':topology,'allowed_cpus':affinity,
            'isa':{'sse2':'sse2' in flags,'ssse3':'ssse3' in flags,'sse4.1':'sse4_1' in flags,
                   'sse4.2':'sse4_2' in flags,'avx':'avx' in flags,'avx2':'avx2' in flags,'fma':'fma' in flags}}


def _cmd(args, timeout=2.0):
    try:
        p=subprocess.run(args,capture_output=True,text=True,timeout=timeout,check=False)
        return {'available':True,'returncode':p.returncode,'stdout':p.stdout[-12000:],'stderr':p.stderr[-3000:]}
    except (OSError,subprocess.TimeoutExpired) as e:
        return {'available':False,'error':str(e)}


def transport_facts(cards, pcm, aplay, arecord):
    # Read-only evidence only. Never scan I2C addresses or write codec registers.
    i2c_nodes=sorted(str(x) for x in Path('/dev').glob('i2c-*'))
    i2c_adapters=[]; i2c_devices=[]
    for x in sorted(Path('/sys/bus/i2c/devices').glob('i2c-*')):
        i2c_adapters.append({'name':x.name,'path':str(x)})
    for x in sorted(Path('/sys/bus/i2c/devices').glob('*-*')):
        if re.match(r'^\d+-[0-9a-fA-F]{4}$',x.name):
            drv=os.path.basename(os.path.realpath(x/'driver')) if (x/'driver').exists() else None
            i2c_devices.append({'name':x.name,'driver':drv})
    platform=[]
    for x in Path('/sys/bus/platform/devices').glob('*'):
        drv=os.path.basename(os.path.realpath(x/'driver')) if (x/'driver').exists() else ''
        if 'i2s' in x.name.lower() or 'i2s' in drv.lower() or 'snd_soc' in drv.lower():
            platform.append({'device':x.name,'driver':drv or None})
    controls=[]
    cards_text=cards or ''
    indexes=sorted(set(int(x) for x in re.findall(r'^\s*(\d+)\s+\[',cards_text,re.M)))
    if shutil.which('amixer'):
        for idx in indexes:
            r=_cmd(['amixer','-c',str(idx),'controls'])
            if r.get('available') and r.get('stdout'):
                controls.extend(line.strip() for line in r['stdout'].splitlines()
                                if re.search(r'IEC958|IEC 958|AES.?EBU|AES3|S/PDIF|SPDIF',line,re.I))
    evidence='\n'.join([cards or '',pcm or '',aplay.get('stdout',''),arecord.get('stdout','')])
    i2s_names=sorted(set(re.findall(r'[^\n]*(?:I2S|I²S|snd_soc|ASoC)[^\n]*',evidence,re.I)))
    aes_names=sorted(set(controls + re.findall(r'[^\n]*(?:IEC958|IEC 958|AES.?EBU|AES3|S/PDIF|SPDIF)[^\n]*',evidence,re.I)))
    return {
        'i2c_control':{'status':'adapter_present' if (i2c_nodes or i2c_adapters) else 'not_exposed',
                       'device_nodes':i2c_nodes,'adapters':i2c_adapters,'bound_devices':i2c_devices,
                       'safe_policy':'nessuna scansione indirizzi e nessuna scrittura registri; serve profilo board/codec verificato'},
        'i2s_audio':{'status':'driver_evidence' if (i2s_names or platform) else 'not_exposed_or_unknown',
                    'alsa_evidence':i2s_names,'platform_devices':platform,
                    'note':'I2S deve essere esposto da un driver SoC/ASoC; non si deduce il cablaggio dai soli nomi.'},
        'aes3_aes_ebu':{'status':'alsa_control_or_name_evidence' if aes_names else 'not_exposed_or_unknown',
                        'evidence':aes_names,
                        'note':'AES3 richiede endpoint digitale e channel-status/clock corretti; un generico PCM non lo certifica.'}
    }


def device_facts():
    if platform.system() == 'Windows':
        return {'proc_cards': None, 'proc_pcm': None,
                'aplay': {'available': False, 'error': 'ALSA non disponibile su Windows'},
                'arecord': {'available': False, 'error': 'ALSA non disponibile su Windows'},
                'dev_snd': False,
                'transports': {'windows_audio': {'status': 'source_present_not_qualified',
                    'backends': {'WASAPI': 'source_present_unqualified', 'ASIO': 'not_implemented'},
                    'note': 'Adapter WASAPI nativo presente nel sorgente; build MSVC, negoziazione, clock e hardware non ancora qualificati. ASIO richiede adapter/SDK separati.'},
                    'i2c_control': {'status': 'not_probed'}, 'i2s_audio': {'status': 'not_probed'},
                    'aes3_aes_ebu': {'status': 'not_probed'}},
                'formats': 'unknown-needs-device-probe',
                'note':  'Host Windows: adapter WASAPI presente nel sorgente ma non qualificato; ASIO non implementato. Nessuna capacità hardware presunta.' }
    cards=read('/proc/asound/cards'); pcm=read('/proc/asound/pcm')
    aplay=_cmd(['aplay','-l']) if shutil.which('aplay') else {'available':False,'error':'aplay non installato'}
    arecord=_cmd(['arecord','-l']) if shutil.which('arecord') else {'available':False,'error':'arecord non installato'}
    transports=transport_facts(cards,pcm,aplay,arecord)
    return {'proc_cards':cards,'proc_pcm':pcm,'aplay':aplay,'arecord':arecord,
            'dev_snd':Path('/dev/snd').exists(),'transports':transports,
            'formats':'unknown-needs-device-probe',
            'note':'La lista ALSA identifica le schede ma non certifica formati, frequenze o canali supportati. Questi sono noti solo dopo interrogazione/negoziazione dell’endpoint.'}


# --- Contract Guardian (TST-109): required ALSA formats vs probed device facts.
# required_*_format() mirrors dsp-evolution/src/chronaura.cpp exactly:
#   capture  : always S16_LE @ fs_in (open_pcm capture, line ~1207)
#   playback : Direct PCM -> S32_LE @ fs_in, 16 valid bits (TST-110);
#              DSD256/DoP -> S32_LE @ 705600 (lines 1129-1134);
#              FIR PCM -> container from pcm_container_bits (16/24->S16_LE/
#              S24_3LE, else S32_LE) @ fs_out = fs_in * oversampling.
# Device capabilities are read read-only from /proc/asound/<card>/stream<dev>
# (card resolved by playback_match/capture_match substring, then by explicit
# playback_dev/capture_dev index). Parsing unions every "formats:"/"rates:"
# line across substreams instead of trusting only the first one. No PCM
# stream is ever opened by the advisor.
_ALSA_FORMATS = ('S16_LE', 'S24_3LE', 'S24_LE', 'S32_LE', 'DSD_U32_BE')
_PCM_CONTAINER_TO_FORMAT = {16: 'S16_LE', 24: 'S24_3LE', 32: 'S32_LE'}


def required_playback_format(config):
    mode = config.get('path_mode', 'fir')
    if mode == 'direct' and config.get('output_mode', 'pcm') != 'dsd256':
        try: rate = int(config.get('capture_rate'))
        except (TypeError, ValueError): rate = None
        return {'format': 'S32_LE', 'rate_hz': rate, 'kind': 'direct-pcm'}
    if config.get('output_mode', 'pcm') == 'dsd256':
        return {'format': 'S32_LE', 'rate_hz': 705600, 'kind': 'dop256'}
    try: container = int(config.get('pcm_container_bits', 32) or 32)
    except (TypeError, ValueError): container = 32
    fmt = _PCM_CONTAINER_TO_FORMAT.get(container, 'S32_LE')
    rate = None
    try:
        rate = int(config.get('capture_rate')) * int(config.get('oversampling') or 1)
    except (TypeError, ValueError):
        rate = None
    return {'format': fmt, 'rate_hz': rate, 'kind': 'fir-pcm'}


def required_capture_format(config):
    try: rate = int(config.get('capture_rate'))
    except (TypeError, ValueError): rate = None
    return {'format': 'S16_LE', 'rate_hz': rate, 'kind': 'capture'}


# MC-ENG-01/MC-GUI-01: separate multichannel engine branch. Active only when
# the staged config carries a validated 'mc' block; the stereo map above is
# untouched. Playback: S32_LE @ sample_rate with the configured (or
# downmixed) channel count; capture: S16_LE @ sample_rate, same input count.
def required_mc_formats(config):
    mc = config.get('mc')
    if not isinstance(mc, dict) or 'channels' not in mc:
        return None
    try:
        from multichannel import mc_required_playback_format, validate_mc_block
        norm, _err = validate_mc_block(mc)
        if norm is None:
            return None
        rate = int(config.get('capture_rate') or mc.get('sample_rate') or 0) or None
        playback = mc_required_playback_format(norm, rate or 0)
        playback['rate_hz'] = rate
        capture = {'format': 'S16_LE', 'rate_hz': rate, 'kind': 'mc-capture',
                   'channels': int(norm['channels'])}
        return playback, capture
    except Exception:
        return None


def _parse_stream_capabilities(text):
    if not text:
        return None
    formats = set()
    rates = set()
    for line in text.splitlines():
        low = line.lower()
        # stream0 uses singular "Format: S32_LE" per altset; accept both.
        if 'format' in low:
            for token in _ALSA_FORMATS:
                if token in line:
                    formats.add(token)
        if 'rates:' in low:
            for num in re.findall(r'\b\d+\b', line):
                try: rates.add(int(num))
                except ValueError: pass
    return {'formats': formats, 'rates': rates} if (formats or rates) else None


def _resolve_card_index(match, explicit_dev, cards_text):
    if cards_text:
        for line in cards_text.splitlines():
            m = re.match(r'\s*(\d+)\s*\[(.*?)\]\s*:(.*)', line)
            if not m:
                continue
            idx, short, longname = int(m.group(1)), m.group(2), m.group(3)
            if match and (match in short or match in longname or match in line):
                return idx
    if explicit_dev is not None and str(explicit_dev).strip().isdigit():
        return int(str(explicit_dev).strip())
    return None


def probed_device_capabilities(config, direction):
    """Read-only probe: /proc/asound/<card>/stream<dev> capabilities.

    Returns dict with formats/rates sets and source, or None when the host
    provides no readable evidence (Windows, missing procfs). Never opens
    an ALSA PCM stream.
    """
    if platform.system() == 'Windows':
        return None
    if direction == 'playback':
        match = str(config.get('playback_match') or '')
        dev = config.get('playback_dev')
    else:
        match = str(config.get('capture_match') or '')
        dev = config.get('capture_dev')
    idx = _resolve_card_index(match, dev, read('/proc/asound/cards'))
    if idx is None:
        return None
    candidates = []
    if dev is not None and str(dev).strip().isdigit():
        candidates.append(f'/proc/asound/card{idx}/stream{int(str(dev).strip())}')
    candidates.extend(sorted(
        str(p) for p in Path(f'/proc/asound/card{idx}').glob('stream*') if p.is_file()))
    seen = set()
    for path in candidates:
        if path in seen:
            continue
        seen.add(path)
        caps = _parse_stream_capabilities(read(path))
        if caps:
            caps['source'] = path
            return caps
    return None


def _format_guardian_check(check_id, required, probed, label):
    fmt = required.get('format')
    rate = required.get('rate_hz')
    suffix = f' @ {rate} Hz' if rate else ''
    if not probed or not probed.get('formats'):
        detail = (f"{label}: nessun dato probe leggibile; formato richiesto {fmt}{suffix} "
                  f"(kind={required.get('kind')}): non deducibile dal nome dispositivo, "
                  f"verifica all'apertura Engine")
        return {'id': check_id, 'state': 'needs-verification', 'detail': detail}
    formats = probed['formats']
    rates = probed.get('rates') or set()
    if fmt not in formats:
        detail = (f"{label}: l'Engine richiede {fmt} ma il device (probe {probed.get('source')}) "
                  f"supporta solo {sorted(formats)}: configurazione incompatibile, "
                  f"nessun fallback silenzioso")
        return {'id': check_id, 'state': 'incompatible', 'detail': detail}
    if rate and rates and rate not in rates:
        detail = (f"{label}: formato {fmt} supportato ma rate {rate} Hz non presente "
                  f"nel probe {probed.get('source')} (rates={sorted(rates)[:12]}): "
                  f"configurazione incompatibile")
        return {'id': check_id, 'state': 'incompatible', 'detail': detail}
    return {'id': check_id, 'state': 'compatible',
            'detail': f"{label}: {fmt}{suffix} presente nel probe {probed.get('source')}"}


def advise(config, status=None):
    cpu=cpu_facts(); audio=device_facts(); status=status or {}
    engine=(status.get('engine') or {}); dsp=(status.get('dsp') or {})
    capture=status.get('capture') or {}; playback=status.get('playback') or {}
    issues=[]; checks=[]
    arch_ok = cpu['architecture'].lower() in ('x86_64','amd64','i386','i486','i586','i686')
    isa_state = 'compatible' if cpu['isa']['sse2'] is True and arch_ok else ('needs-verification' if cpu['isa']['sse2'] is None and arch_ok else 'incompatible')
    checks.append({'id':'architecture','state':isa_state,
                   'detail':f"{cpu['architecture']} · SSE2 {'presente' if cpu['isa']['sse2'] is True else ('non verificato' if cpu['isa']['sse2'] is None else 'assente')}"})
    checks.append({'id':'cpu-cores','state':'compatible' if len(cpu['allowed_cpus'])>=2 else 'warning',
                   'detail':f"{len(cpu['allowed_cpus'])} CPU consentite; nessun isolamento IRQ presunto"})
    has_cards=bool(audio['proc_cards'] and audio['proc_cards'].strip())
    if platform.system() == 'Windows':
        checks.append({'id':'windows-audio-backend','state':'needs-verification','detail':'Sorgente WASAPI presente ma non qualificato: build MSVC e test endpoint richiesti; ASIO non implementato'})
    else:
        checks.append({'id':'alsa-cards','state':'compatible' if has_cards else 'needs-verification',
                       'detail':'Schede ALSA kernel rilevate' if has_cards else 'Nessuna scheda ALSA rilevata dall’host Studio'})
    mode=config.get('path_mode','fir'); out=config.get('output_mode','pcm')
    requested_transport=str(config.get('digital_transport','auto')).strip().lower()
    if requested_transport not in ('auto','alsa_pcm','i2s','aes3'):
        checks.append({'id':'digital-transport','state':'incompatible','detail':f'trasporto non valido: {requested_transport}'})
    elif requested_transport=='i2s':
        present=audio['transports']['i2s_audio']['status']=='driver_evidence'
        checks.append({'id':'digital-transport','state':'needs-verification' if present else 'incompatible',
                       'detail':'Driver/endpoint I2S rilevato: negoziazione ALSA e cablaggio da verificare' if present else 'Nessuna evidenza di driver I2S esposto dal kernel'})
    elif requested_transport=='aes3':
        present=audio['transports']['aes3_aes_ebu']['status']=='alsa_control_or_name_evidence'
        checks.append({'id':'digital-transport','state':'needs-verification' if present else 'incompatible',
                       'detail':'Evidenza AES3/IEC958 rilevata: endpoint, channel-status e clock da verificare' if present else 'Nessuna evidenza AES3/IEC958 nell’host ALSA'})
    else:
        checks.append({'id':'digital-transport','state':'needs-verification' if requested_transport=='auto' else 'compatible',
                       'detail':'Trasporto automatico: identificare endpoint ALSA e verificare le capacità effettive' if requested_transport=='auto' else 'Trasporto PCM via ALSA richiesto'})
    if config.get('i2c_profile') not in (None,'','none'):
        checks.append({'id':'i2c-control-profile','state':'needs-verification',
                       'detail':'Profilo I2C richiesto: verificare esatta board/codec, driver kernel e sequenza registri; nessuna scrittura automatica'})
    if mode=='direct' and out=='dsd256':
        try: _cap=int(config.get('capture_rate'))
        except (TypeError,ValueError): _cap=None
        if _cap in (44100,88200,176400):
            checks.append({'id':'path-mode','state':'compatible','detail':f'Direct 1:1 → DSD256 @ {_cap} Hz (clock 11289600 Hz, senza FIR/EQ/ASRC)'})
        else:
            checks.append({'id':'path-mode','state':'incompatible','detail':'Direct 1:1 → DSD256 richiede capture_rate 44100, 88200 o 176400 Hz'})
    elif mode=='direct' and out!='pcm':
        checks.append({'id':'path-mode','state':'incompatible','detail':'Direct Path non supporta PCM→DSD'})
    elif out=='dsd256':
        checks.append({'id':'dsd-rate','state':'needs-verification','detail':'DSD256/DoP richiede rate e formato ALSA negoziati sul DAC; non dedotti dal nome dispositivo'})
    else:
        checks.append({'id':'path-mode','state':'compatible','detail':f'{mode} → {out}'})
    # Contract Guardian (TST-109): required ALSA format for the staged config
    # vs capabilities probed read-only from /proc/asound/<card>/stream*.
    # Incompatible evidence blocks before STOP; unknown evidence stays
    # needs-verification (never inferred from device names).
    # MC-ENG-01/MC-GUI-01 branch: with a validated 'mc' block the required
    # formats come from the MC engine contract; without it the stereo map
    # above is used unchanged (byte-identical behaviour for stereo configs).
    mc_formats = required_mc_formats(config)
    if mc_formats is not None:
        mc_playback, mc_capture = mc_formats
        checks.append(_format_guardian_check(
            'playback-format', mc_playback,
            probed_device_capabilities(config, 'playback'), 'Playback'))
        checks.append(_format_guardian_check(
            'capture-format', mc_capture,
            probed_device_capabilities(config, 'capture'), 'Capture'))
        checks.append({'id': 'mc-engine-branch', 'state': 'needs-verification',
                       'detail': 'ramo multicanale MC-ENG-01 attivo: motore separato '
                                 'chronaura_mc_engine, nessuna modifica al motore '
                                 'stereo; canali/formato da verificare sul probe '
                                 'del device multicanale (mai dedotti dal nome)'})
        # MC-ASRC-01: worst-case latency pre-flight (wizard). Missing
        # evidence -> needs-verification; over-budget -> incompatible
        # (blocks START before any STOP, Engine untouched per TST-109).
        try:
            from mc_latency_wizard import plan_latency as _mc_plan
            _rate = mc_playback.get('rate_hz') or int(config.get('capture_rate') or 0)
            _ndev = 1
            _devs = (config.get('mc') or {}).get('playback_devices') or []
            if isinstance(_devs, list) and len(_devs) > 1:
                _ndev = len(_devs)
            _pcfg = {
                'sample_rate': _rate,
                'channels': mc_playback.get('channels'),
                'period_frames': config.get('capture_period') or config.get('dsp_block_frames') or 1024,
                'buffer_frames': config.get('playback_buffer') or config.get('playback_period') or 8192,
                'ring_frames': 8192,
                'devices': [{'role': 'master' if i == 0 else 'follower',
                             'channels': 0,
                             'period_frames': config.get('capture_period') or config.get('dsp_block_frames') or 1024,
                             'buffer_frames': config.get('playback_buffer') or config.get('playback_period') or 8192}
                            for i in range(_ndev)],
                'latency_budget_ms': (config.get('mc') or {}).get('latency_budget_ms', 50.0),
            }
            _plan = _mc_plan(_pcfg)
            if _plan.get('state') == 'compatible':
                checks.append({'id': 'mc-latency', 'state': 'compatible',
                               'detail': f"latenza worst-case stimata {_plan['worst_latency_ms']} ms "
                                         f"<= budget {_plan['budget_ms']} ms (wizard MC-ASRC-01; "
                                         f"clock/device reali restano da verificare a runtime)"})
            elif _plan.get('state') == 'incompatible':
                checks.append({'id': 'mc-latency', 'state': 'incompatible',
                               'detail': 'MC-ASRC-01: ' + '; '.join(_plan.get('errors') or ['piano non valido'])})
            else:
                checks.append({'id': 'mc-latency', 'state': 'needs-verification',
                               'detail': 'MC-ASRC-01: piano latenza non disponibile, verifica al wizard'})
        except Exception as _e:  # fail-visible, never silent-compatible
            checks.append({'id': 'mc-latency', 'state': 'needs-verification',
                           'detail': f'MC-ASRC-01: planner non disponibile ({_e}); '
                                     f'eseguire il wizard prima dell\'avvio MC'})
    else:
        checks.append(_format_guardian_check(
            'playback-format', required_playback_format(config),
            probed_device_capabilities(config, 'playback'), 'Playback'))
        checks.append(_format_guardian_check(
            'capture-format', required_capture_format(config),
            probed_device_capabilities(config, 'capture'), 'Capture'))
    # Runtime facts override config-only unknowns.
    cap_neg=capture.get('negotiated') or {}; play_neg=playback.get('negotiated') or {}
    in_rate=capture.get('rate_hz') or capture.get('sample_rate') or cap_neg.get('rate')
    out_rate=playback.get('rate_hz') or playback.get('sample_rate') or play_neg.get('rate')
    if in_rate and out_rate:
        oversampling=int((dsp.get('filter') or {}).get('oversampling') or 1)
        expected=int(in_rate)*oversampling
        checks.append({'id':'negotiated-rates','state':'compatible' if int(out_rate)==expected else 'warning',
                       'detail':f'ingresso {in_rate} Hz · uscita {out_rate} Hz · atteso {expected} Hz (fattore {oversampling}×)'})
    else:
        checks.append({'id':'negotiated-rates','state':'needs-verification','detail':'Avviare l’engine per leggere i parametri negoziati reali'})
    # Custom imported artefacts carry an explicit design rate. Compare it with the
    # negotiated capture rate when running, or mark it unknown before ALSA opens.
    eq_path=config.get('direct_eq') if mode=='direct' else config.get('eq')
    selected_rate=int(in_rate) if in_rate else (int(config['capture_rate']) if str(config.get('capture_rate','')).isdigit() else None)
    if isinstance(eq_path,str) and eq_path.endswith('.caeq'):
        try:
            eq_text=Path(eq_path).read_text(encoding='utf-8')
            eq_fs=next(int(x.split('=',1)[1]) for x in eq_text.splitlines() if x.startswith('sample_rate='))
            state='compatible' if selected_rate and selected_rate==eq_fs else ('incompatible' if selected_rate else 'needs-verification')
            checks.append({'id':'custom-eq-sample-rate','state':state,'detail':f'CAEQ {eq_fs} Hz · input {selected_rate if selected_rate else "non negoziato"} Hz'})
        except (OSError,ValueError,StopIteration):
            checks.append({'id':'custom-eq-sample-rate','state':'incompatible','detail':'File CAEQ assente o sample_rate non leggibile'})
    benchmark=load_benchmark(config.get('cpu_benchmark_file') or os.environ.get('CHRONAURA_CPU_BENCHMARK') or (user_data_dir() / 'cpu-benchmark.json'))
    budget=evaluate_budget(config, cpu, benchmark)
    checks.append({'id':'cpu-budget','state':('needs-verification' if budget.get('estimated') else ('needs-verification' if not budget.get('qualified',False) else ('compatible' if budget.get('eligible') else 'needs-verification'))),
                   'detail':budget.get('reason') or f"p99 {budget.get('p99_block_ms')} ms / budget DSP {budget.get('dsp_budget_ms')} ms"})
    if platform.system() != 'Windows' and not audio['dev_snd']:
        issues.append('Nessun /dev/snd visibile al processo: avvio motore non autorizzabile da questo host.')
    return {'schema':'chronaura-advisor/1','host':{'model':cpu['model'],'architecture':cpu['architecture'],'logical_cpus':cpu['logical_cpus'],'physical_cores':cpu.get('physical_cores'),'topology':cpu.get('topology',[]),'allowed_cpus':cpu['allowed_cpus'],'isa':cpu['isa']},
            'memory':_memory_facts(),'audio':audio,'configured_chain':{'path_mode':mode,'output_mode':out,'filter':config.get('filter'),'eq':config.get('eq'),'modulator':config.get('dsd_modulator'),'capture_match':config.get('capture_match'),'playback_match':config.get('playback_match'),'digital_transport':requested_transport,'i2c_profile':config.get('i2c_profile','none')},
            'negotiated':{'capture':capture,'playback':playback},'cpu_budget':budget,'checks':checks,'issues':issues,
            'overall':'incompatible' if any(x['state']=='incompatible' for x in checks) else ('not-implemented' if any(x['state']=='not-implemented' for x in checks) else ('needs-verification' if any(x['state']=='needs-verification' for x in checks) else 'compatible')),
            'policy':'No ALSA format/rate capability is inferred from model names or advertised specifications.'}


def _memory_facts():
    raw=read('/proc/meminfo') or ''
    result={}
    for ln in raw.splitlines():
        m=re.match(r'(MemTotal|MemAvailable):\s+(\d+)\s+kB',ln)
        if m: result[m.group(1)]=int(m.group(2))*1024
    return result


def safety_report(config, status=None):
    advice=advise(config,status)
    blockers=[]; warnings=[]
    if platform.system() == 'Windows':
        blockers.append('DSP Engine Windows non implementato/qualificato: Studio e Lab sono in modalità workstation offline')
    else:
        if not Path('/dev/snd').exists(): blockers.append('/dev/snd assente: nessun device ALSA accessibile')
        if not (read('/proc/asound/cards') or '').strip(): blockers.append('Nessuna scheda ALSA rilevata dal kernel')
        if advice['host']['isa'].get('sse2') is not True: blockers.append('CPU senza SSE2: non compatibile con il target build')
    if config.get('path_mode','fir')=='direct' and config.get('output_mode','pcm') not in ('pcm','dsd256'): blockers.append('Direct Path non può essere avviato in PCM→DSD')
    for check in advice['checks']:
        if check['state']=='incompatible':
            # Fail-closed (TST-109/TST-096): ANY incompatible check blocks start/apply.
            # Engine left connected/untouched; blocker surfaced with readable reason.
            blockers.append(check['detail'])
    if platform.system() != 'Windows' and shutil.which('systemctl') is None: blockers.append('systemctl non disponibile')
    budget=advice.get('cpu_budget',{})
    cpu_start_allowed=bool(budget.get('start_allowed',budget.get('eligible',False)))
    # The GUI screening kernel is deliberately not called a realtime qualification.
    # It may authorize a conservative operator start only when its report matches
    # this CPU and current DSP configuration and its p99 is inside the reserved budget.
    screening_ok=(budget.get('benchmark_kind')=='dsp_microbench'
                  and budget.get('matches_current_host_and_config') is True
                  and budget.get('performance_observation')=='within-estimated-budget')
    if not cpu_start_allowed and screening_ok:
        cpu_start_allowed=True
        warnings.append(
            'SCREENING CPU GUI SUPERATO: avvio operatore consentito in modalità prudente. '
            'La misura copre il kernel FIR SSE2, non l’intera pipeline ALSA: non certifica XRUN, '
            'clock, temperatura o riproduzione prolungata. Primo avvio consigliato: PCM/FIR x8, '
            'EQ disattivata e volume basso; DSD e filtri più pesanti restano non qualificati.'
        )
    elif not cpu_start_allowed:
        reason=budget.get('reason') or 'eseguire il controllo CPU dalla GUI e verificare che il risultato corrisponda al target'
        blockers.append(f'CPU non qualificata: avvio bloccato. {reason}')
    if budget.get('benchmark_kind') == 'dsp_microbench':
        warnings.append('CPU: microbenchmark DSP solo osservativo; non misura XRUN/ALSA e non certifica la deadline realtime.')
        if budget.get('performance_observation') == 'above-estimated-budget':
            warnings.append('CPU: p99 del microbenchmark supera il budget euristico; ridurre oversampling/carico e ripetere la qualifica sul target.')
        if not budget.get('matches_current_host_and_config'):
            warnings.append('CPU: microbenchmark riferito a host/configurazione differente; ripetere la misura sul target.')
    elif budget.get('estimated'):
        warnings.append('CPU: stima host euristica non misurata; il profilo realtime non è qualificato.')
    elif not budget.get('eligible'):
        warnings.append('CPU: benchmark assente o non qualificante; il profilo realtime non è qualificato.')
    if not blockers and advice['overall']=='needs-verification': warnings.append('Formati ALSA e negoziazione non ancora verificati: l’engine deve eseguire la propria apertura stretta degli endpoint.')
    return {'schema':'chronaura-safety/2','state':'blocked' if blockers else ('warning' if warnings else 'preflight-pass'),
            'can_start':not blockers and cpu_start_allowed,'blockers':blockers,'warnings':warnings,'checks':advice['checks'],
            'not_a_hardware_protection':'L’interlock software non sostituisce mute hardware o protezione amplificatore/diffusori.'}
