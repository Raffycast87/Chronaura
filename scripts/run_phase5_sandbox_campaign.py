#!/usr/bin/env python3
"""Build and execute the repeatable Phase-5 offline Sandbox qualification campaign."""
from __future__ import annotations
import argparse,hashlib,json,os,platform,subprocess,sys,time
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
BUILD=ROOT/'.phase5-sandbox-build'
LAB=ROOT/'dsp-evolution/lab_results'
def run(cmd,log,timeout=None):
    p=subprocess.run(cmd,cwd=ROOT,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=timeout)
    with log.open('a',encoding='utf-8') as f:f.write('\n$ '+' '.join(map(str,cmd))+'\n'+p.stdout+'\n')
    if p.returncode:raise RuntimeError(f'command failed ({p.returncode}): {cmd[0]}')
    return p.stdout
def sha(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for b in iter(lambda:f.read(1<<20),b''):h.update(b)
    return h.hexdigest()
def main():
    ap=argparse.ArgumentParser();ap.add_argument('--iterations',type=int,default=64);ap.add_argument('--warmup',type=int,default=8);ap.add_argument('--resource-repeats',type=int,default=3);ap.add_argument('--dsd-duration',type=float,default=0.12);ap.add_argument('--reuse-resource-report',action='store_true');ap.add_argument('--reuse-dsd-report',action='store_true');ap.add_argument('--build-dir',type=Path,default=BUILD);a=ap.parse_args()
    build=a.build_dir if a.build_dir.is_absolute() else ROOT/a.build_dir
    LAB.mkdir(parents=True,exist_ok=True);log=LAB/'phase5_campaign_latest.log';log.write_text('',encoding='utf-8')
    summary={'schema':'chronaura-phase5-campaign/1','started_at':datetime.now(timezone.utc).isoformat(),'state':'running','stages':{},'release_qualified':False}
    out=LAB/'phase5_campaign_latest.json'
    def save():out.write_text(json.dumps(summary,indent=2,ensure_ascii=False,allow_nan=False)+'\n',encoding='utf-8')
    save()
    try:
        run([sys.executable,str(ROOT/'scripts/audit_realtime_cpp.py')],log,60)
        summary['stages']['realtime_static_audit']={'status':'PASS'}
        run(['c++','-std=c++17','-O2','-march=x86-64','-msse2','-mno-sse4.1','-mno-sse4.2','-mno-avx','-mno-avx2','-mno-fma','-I'+str(ROOT/'dsp-evolution/src'),'-fsyntax-only',str(ROOT/'dsp-evolution/src/chronaura.cpp')],log,120)
        summary['stages']['engine_translation_unit_syntax']={'status':'PASS','scope':'Linux C++17 SSE2 syntax-only; no ALSA link or device test'}
        run(['bash',str(ROOT/'dsp-evolution/tools/check_vm42_isa.sh')],log,120)
        summary['stages']['isa_baseline']={'status':'PASS','scope':'x86-64/SSE2 build gate; AVX/AVX2/FMA disabled; not a VM42 hardware run'}
        run(['cmake','-S',str(ROOT),'-B',str(build),'-DCMAKE_BUILD_TYPE=Release','-DCHRONAURA_BUILD_OFFLINE_TESTS=ON'],log,180)
        run(['cmake','--build',str(build),'-j2'],log,300)
        ctest=run(['ctest','--test-dir',str(build),'--output-on-failure'],log,180)
        import re
        m=re.search(r'100% tests passed,\s+\d+ tests failed out of (\d+)',ctest)
        if not m:raise RuntimeError('CTest output did not confirm all tests passed')
        summary['stages']['cpp_ctest']={'status':'PASS','passed':int(m.group(1)),'total':int(m.group(1))}
        playback_path=LAB/'phase5_playback_renderer_smoke_latest.json'
        playback=json.loads(playback_path.read_text()) if playback_path.is_file() else {}
        summary['stages']['file_playback_renderer']={'status':playback.get('status','NOT_RUN'),'dsd_profile_runs':len(playback.get('dsd_profile_matrix',[])),'ab_numeric_status':playback.get('ab_numeric',{}).get('status'),'track_peak_headroom':playback.get('render_a',{}).get('gain_db_applied')}
        run([sys.executable,str(ROOT/'scripts/run_playback_cpu_benchmark.py'),'--binary',str(build/'chronaura_bench_playback_eq_bypass'),'--output',str(LAB/'phase5_playback_cpu_benchmark_latest.json')],log,180)
        cpu_bench=json.loads((LAB/'phase5_playback_cpu_benchmark_latest.json').read_text());summary['stages']['playback_cpu_benchmark']={'status':'EXPERIMENTAL' if cpu_bench.get('output_bit_identical') else 'FAIL','p50_speedup_percent':cpu_bench.get('p50_speedup_percent'),'host':cpu_bench.get('host',{}).get('platform'),'scope':'host-specific EQ-off fast path; not VM42'}
        run([sys.executable,str(ROOT/'scripts/run_phase5_cpp_sandbox.py'),'--binary',str(build/'chronaura_phase5_cpp_sandbox'),'--output',str(LAB/'phase5_cpp_sandbox_runtime_latest.json')],log,120)
        cpp=json.loads((LAB/'phase5_cpp_sandbox_runtime_latest.json').read_text());cpp_rows=cpp.get('rows',[]);quant_rows=[r for r in cpp_rows if r.get('type')=='pcm_quantizer_dither'];summary['stages']['cpp_runtime_sandbox']={'status':'PASS' if cpp.get('pass') else 'FAIL','rows':len(cpp_rows),'signal_rows':len(cpp_rows)-len(quant_rows),'quantizer_dither_rows':len(quant_rows)}
        resource_path=LAB/'phase5_resource_benchmark_latest.json'
        if not a.reuse_resource_report:
            run([sys.executable,str(ROOT/'scripts/run_phase5_resource_benchmark.py'),'--binary',str(build/'chronaura_phase5_resource_bench'),'--iterations',str(a.iterations),'--warmup',str(a.warmup),'--repeats',str(a.resource_repeats),'--output',str(resource_path)],log,600)
        elif not resource_path.is_file(): raise RuntimeError('resource report requested for reuse but not found')
        res=json.loads(resource_path.read_text());summary['stages']['resource_benchmark']={'status':'EXPERIMENTAL','rows':len(res.get('rows',[])),'combinations':len(res.get('aggregates',[])),'repeats':res.get('repeat_count'),'over_budget_combinations':len(res.get('over_budget_combinations',[])),'all_rows_within_budget':res.get('all_rows_within_block_budget'),'host':res.get('host_facts',{}).get('model'),'reused_existing_report':a.reuse_resource_report}
        dsd_path=LAB/'phase5_dsd_signal_stress_latest/dsd_signal_stress_results.json'
        if not a.reuse_dsd_report:
            run([sys.executable,str(ROOT/'dsp-evolution/tools/dsd_signal_stress_lab.py'),'--duration',str(a.dsd_duration),'--guard','0.003','--gains=-6','--runner',str(build/'chronaura_dsd_signal_lab'),'--work',str(LAB/'phase5_dsd_signal_stress_latest')],log,600)
        elif not dsd_path.is_file(): raise RuntimeError('DSD report requested for reuse but not found')
        dsd=json.loads(dsd_path.read_text());summary['stages']['dsd_spectral_stress']={'status':'EXPERIMENTAL' if not dsd.get('unexpected_failures') else 'FAIL','runs':len(dsd.get('runs',[])),'unexpected_failures':len(dsd.get('unexpected_failures',[])),'reused_existing_report':a.reuse_dsd_report}
        run([sys.executable,str(ROOT/'scripts/qualify_caf_filters.py'),'--output','dsp-evolution/lab_results/phase5_caf_spectral_qualification_latest.json'],log,120)
        caf=json.loads((LAB/'phase5_caf_spectral_qualification_latest.json').read_text());summary['stages']['caf_spectral']={'status':'PASS' if caf.get('pass') else 'FAIL','filters':len(caf.get('filters',[]))}
        run([sys.executable,str(ROOT/'scripts/qualify_eq_fir_headroom.py'),'--output','dsp-evolution/lab_results/phase5_eq_fir_headroom_bound_latest.json'],log,120)
        head=json.loads((LAB/'phase5_eq_fir_headroom_bound_latest.json').read_text());summary['stages']['absolute_headroom_bound']={'status':'NOT_QUALIFIED' if not head.get('all_absolute_default_bounds_pass') else 'PASS','worst_required_effective_gain_db':min(x['required_effective_gain_db_for_absolute_peak_le_0dbfs'] for x in head['results'])}
        py_path=LAB/'phase5_dsp_sandbox_qualification_latest.json'
        py=json.loads(py_path.read_text()) if py_path.is_file() else {}
        summary['stages']['offline_models']={'status':'EXPERIMENTAL','nr_connected_to_engine':False,'stimuli':len(py.get('stimuli',{})),'regenerated_by_campaign':False}
        summary['state']='complete';summary['finished_at']=datetime.now(timezone.utc).isoformat();summary['overall_status']='NOT_QUALIFIED';summary['release_qualified']=False
        summary['reasons']=['Headroom BIBO bound non superato al gain default per ingressi limitati arbitrari.','La stabilità globale dei modulatori DSD non è dimostrata da prove finite.','Benchmark risorse host-specific; VM42 non qualificato in questa campagna.','Il renderer WAV/DoP è offline Sandbox; il player nativo e il decoder FLAC non sono ancora implementati.','ALSA/WASAPI e hardware fisico fuori ambito.']
        summary['log']='dsp-evolution/lab_results/phase5_campaign_latest.log'
        summary['source_sha256']={str(p.relative_to(ROOT)):sha(p) for p in [ROOT/'scripts/run_phase5_sandbox_campaign.py',ROOT/'scripts/run_phase5_resource_benchmark.py',ROOT/'scripts/run_phase5_cpp_sandbox.py',ROOT/'scripts/audit_realtime_cpp.py',ROOT/'dsp-evolution/tools/check_vm42_isa.sh',ROOT/'dsp-evolution/tools/dsd_signal_stress_lab.py',ROOT/'dsp-evolution/experiments/bench_phase5_resources.cpp',ROOT/'CMakeLists.txt',ROOT/'dsp-evolution/src/chronaura.cpp',ROOT/'dsp-evolution/src/dsp.hpp',ROOT/'dsp-evolution/src/dsd_stream.hpp',ROOT/'dsp-evolution/src/dsd_modulator_profiles.hpp',ROOT/'dsp-evolution/tests/test_dsd_rt_profiles.cpp',ROOT/'dsp-evolution/tests/phase5_cpp_sandbox.cpp',ROOT/'dsp-evolution/tools/playback_wav_renderer.cpp',ROOT/'dsp-evolution/tests/run_playback_wav_renderer_smoke.py',ROOT/'scripts/compare_playback_renders.py',ROOT/'scripts/run_playback_cpu_benchmark.py',ROOT/'dsp-evolution/experiments/bench_playback_eq_bypass.cpp',ROOT/'studio/server.py',ROOT/'studio/phase5_qualification.py',ROOT/'studio/assets/js/studio.js']}
        save();print(json.dumps(summary,indent=2,ensure_ascii=False));return 0
    except Exception as e:
        summary['state']='failed';summary['finished_at']=datetime.now(timezone.utc).isoformat();summary['overall_status']='FAIL';summary['error']=str(e);summary['log']='dsp-evolution/lab_results/phase5_campaign_latest.log';save();raise
if __name__=='__main__':raise SystemExit(main())
