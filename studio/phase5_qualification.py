"""Read-only Phase 5 Sandbox report catalog and explicit offline campaign runner."""
from __future__ import annotations
import json, os, subprocess, sys, threading, time
from datetime import datetime, timezone
from pathlib import Path
from platform_paths import user_data_dir

ROOT=Path(__file__).resolve().parents[1]
LAB=ROOT/'dsp-evolution'/'lab_results'
STATE_PATH=Path(os.environ.get('CHRONAURA_PHASE5_STATE',user_data_dir()/'phase5-campaign-state.json'))
_LOCK=threading.Lock()
_THREAD: threading.Thread|None=None

def _now(): return datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00','Z')
def _read(path:Path):
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size>20_000_000:return None
        obj=json.loads(path.read_text(encoding='utf-8'))
        return obj if isinstance(obj,dict) else None
    except (OSError,ValueError,json.JSONDecodeError):return None
def _state():
    obj=_read(STATE_PATH)
    return obj or {'state':'idle','started_at':None,'finished_at':None,'return_code':None,'message':'Nessuna campagna avviata.'}
def _write_state(obj):
    STATE_PATH.parent.mkdir(parents=True,exist_ok=True)
    tmp=STATE_PATH.with_suffix(STATE_PATH.suffix+'.tmp')
    tmp.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    os.replace(tmp,STATE_PATH)
def _campaign_worker():
    global _THREAD
    log=LAB/'phase5_studio_campaign.log';LAB.mkdir(parents=True,exist_ok=True)
    state=_state();state.update({'state':'running','started_at':_now(),'finished_at':None,'return_code':None,'message':'Qualifica Sandbox in corso; nessun dispositivo o Engine nativo viene aperto.'});_write_state(state)
    try:
        proc=subprocess.run([sys.executable,str(ROOT/'scripts'/'run_phase5_sandbox_campaign.py')],cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=1800)
        log.write_text(proc.stdout[-2_000_000:],encoding='utf-8')
        state=_state();state.update({'state':'complete' if proc.returncode==0 else 'failed','finished_at':_now(),'return_code':proc.returncode,'message':'Campagna completata.' if proc.returncode==0 else 'Campagna interrotta: consultare il log.'})
    except Exception as exc:
        state=_state();state.update({'state':'failed','finished_at':_now(),'return_code':-1,'message':str(exc)[:1000]})
    _write_state(state)
    with _LOCK:_THREAD=None

def start_campaign():
    global _THREAD
    with _LOCK:
        current=_state()
        if current.get('state')=='running' and _THREAD and _THREAD.is_alive():return current
        _THREAD=threading.Thread(target=_campaign_worker,name='ChronAura-Phase5-Sandbox',daemon=True)
        current={'state':'running','started_at':_now(),'finished_at':None,'return_code':None,'message':'Avvio campagna Phase 5 Sandbox.'}
        _write_state(current);_THREAD.start();return current

def snapshot():
    state=_state();campaign=_read(LAB/'phase5_campaign_latest.json') or {}
    if state.get('state')=='idle' and campaign.get('state')=='complete':
        state.update({'state':'complete','finished_at':campaign.get('finished_at'),'message':'Ultima campagna Sandbox completata; premi Esegui per ripeterla.'})
    cpp=_read(LAB/'phase5_cpp_sandbox_runtime_latest.json') or {}
    cpp_rows=cpp.get('rows',[])
    quant_rows=[r for r in cpp_rows if r.get('type')=='pcm_quantizer_dither']
    signal_rows=[r for r in cpp_rows if r.get('type')!='pcm_quantizer_dither']
    resource=_read(LAB/'phase5_resource_benchmark_latest.json') or {}
    caf=_read(LAB/'phase5_caf_spectral_qualification_latest.json') or {}
    head=_read(LAB/'phase5_eq_fir_headroom_bound_latest.json') or {}
    dsd=_read(LAB/'playback_dsd_signal_stress_minus6_2026-11-17'/'dsd_signal_stress_results.json') or _read(LAB/'phase5_dsd_signal_stress_latest'/'dsd_signal_stress_results.json') or {}
    dsd_comparison=_read(LAB/'phase5_dsd_profile_comparison_latest.json') or {}
    playback=_read(LAB/'phase5_playback_renderer_smoke_latest.json') or {}
    playback_cpu=_read(LAB/'phase5_playback_cpu_benchmark_latest.json') or {}
    ctest=campaign.get('stages',{}).get('cpp_ctest',{})
    rows=resource.get('rows',[])
    over=resource.get('over_budget_combinations') or [r for r in rows if not r.get('deadline_pass_p99_and_max',False)]
    resource_combinations=resource.get('aggregates',[]) or rows
    head_results=head.get('results',[])
    reports=[
      {'id':'realtime_cpp','label':'Sicurezza del percorso C++','status':'PASS' if ctest.get('status')=='PASS' and campaign.get('stages',{}).get('realtime_static_audit',{}).get('status')=='PASS' and campaign.get('stages',{}).get('engine_translation_unit_syntax',{}).get('status')=='PASS' and campaign.get('stages',{}).get('isa_baseline',{}).get('status')=='PASS' else 'NOT_RUN','detail':f"audit lock/allocazioni/I-O + sintassi Engine SSE2 + ISA baseline + CTest {ctest.get('passed','—')}/{ctest.get('total','—')}"},
      {'id':'file_playback','label':'Playback da file WAV → DSP C++','status':'PASS' if playback.get('status')=='PASS' else 'NOT_RUN','detail':f"renderer PCM16 stereo→PCM32 WAV/DoP256 raw, pre-scan headroom, prefetch, flush FIR e A/B numerico: {playback.get('status','non eseguito')}"},
      {'id':'playback_cpu','label':'Ottimizzazione CPU · EQ OFF','status':'EXPERIMENTAL' if playback_cpu.get('output_bit_identical') else 'NOT_RUN','detail':f"fast path bit-identico; speedup p50 {playback_cpu.get('p50_speedup_percent',0):.2f}% su host di prova, non VM42"},
      {'id':'cpp_stimuli','label':'Banco stimoli C++ effettivo','status':'PASS' if cpp.get('pass') and len(cpp_rows)>=200 and all(r.get('pass') for r in cpp_rows) else 'NOT_RUN','detail':f"{len(signal_rows)} stimoli FIR/EQ + {len(quant_rows)} prove quantizzatore/dither, hash e metriche"},
      {'id':'caf','label':'Qualifica spettrale CAF','status':'PASS' if caf.get('pass') else 'NOT_RUN','detail':f"{len(caf.get('filters',[]))} CAF a 44,1 kHz; 48 kHz in standby"},
      {'id':'dsd','label':'DSD cinque profili × x8/x16','status':'EXPERIMENTAL' if dsd.get('runs') and not dsd.get('unexpected_failures') else 'NOT_RUN','detail':f"{len(dsd.get('runs',[]))} prove; stress −6 dB, spettro/rumore ultrasonico/tono/DoP; stabilità globale non dimostrata"},
      {'id':'headroom','label':'Headroom assoluto EQ × FIR','status':'NOT_QUALIFIED' if head_results and not head.get('all_absolute_default_bounds_pass') else ('PASS' if head.get('all_absolute_default_bounds_pass') else 'NOT_RUN'),'detail':f"gain efficace richiesto fino a {min((r.get('required_effective_gain_db_for_absolute_peak_le_0dbfs',0) for r in head_results),default=0):.2f} dB per il bound conservativo" if head_results else 'Nessun report disponibile'},
      {'id':'resources','label':'Budget risorse per combinazione','status':'EXPERIMENTAL' if rows else 'NOT_RUN','detail':f"{len(resource_combinations)} combinazioni × {resource.get('repeat_count',1)} run; {len(over)} oltre budget su questo host; VM42 non misurato"},
      {'id':'nr','label':'Noise Reduction log-MMSE','status':'EXPERIMENTAL','detail':'Solo modello offline con riferimento noise-only; non collegato al motore realtime'}
    ]
    overall='NOT_QUALIFIED' if any(x['status']=='NOT_QUALIFIED' for x in reports) else ('IN_PROGRESS' if state.get('state')=='running' else 'PARTIAL')
    return {'schema':'chronaura-phase5-studio/1','sandbox_only':True,'native_engine_touched':False,'overall_status':overall,'campaign':state,'reports':reports,
            'resource_summary':{'rows':len(rows),'combinations':len(resource_combinations),'over_budget':len(over),'repeats':resource.get('repeat_count',1),'host':resource.get('host_facts',{}).get('model'),'sample_iterations':resource.get('iterations_per_repeat',resource.get('iterations')),'worst_cpu_p99_ms':max((r.get('cpu_p99_ms_worst',0) for r in resource_combinations),default=0),'worst_wall_p99_ms':max((r.get('p99_ms_worst',0) for r in resource_combinations),default=0)},
            'cpp_summary':{'rows':len(cpp_rows),'signal_rows':len(signal_rows),'quantizer_dither_rows':len(quant_rows)},
            'playback_summary':{'status':playback.get('status','NOT_RUN'),'render_a':playback.get('render_a',{}),'render_b':playback.get('render_b',{}),'ab_numeric':playback.get('ab_numeric',{}),'cpu_benchmark':playback_cpu},
            'dsd_summary':{'runs':len(dsd.get('runs',[])),'unexpected_failures':len(dsd.get('unexpected_failures',[])),'profiles':dsd_comparison.get('profiles',[]),'comparison_status':dsd_comparison.get('status','NOT_RUN')},
            'headroom_summary':{'all_absolute_default_bounds_pass':head.get('all_absolute_default_bounds_pass'),'results':head_results},
            'report_paths':{'cpp':'dsp-evolution/lab_results/phase5_cpp_sandbox_runtime_latest.json','dsd':'dsp-evolution/lab_results/phase5_dsd_signal_stress_latest/dsd_signal_stress_results.json','resources':'dsp-evolution/lab_results/phase5_resource_benchmark_latest.json','headroom':'dsp-evolution/lab_results/phase5_eq_fir_headroom_bound_latest.json','campaign_log':'dsp-evolution/lab_results/phase5_campaign_latest.log','playback':'dsp-evolution/lab_results/phase5_playback_renderer_smoke_latest.json','playback_cpu':'dsp-evolution/lab_results/phase5_playback_cpu_benchmark_latest.json','dsd_playback_stress':'dsp-evolution/lab_results/playback_dsd_signal_stress_minus6_2026-11-17/dsd_signal_stress_results.json','dsd_profile_comparison':'dsp-evolution/lab_results/phase5_dsd_profile_comparison_latest.json'}}
