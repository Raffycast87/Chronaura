#!/usr/bin/env python3
"""Local integration tests for Studio API. Uses loopback and a temporary staged file."""
import json, os, socket, subprocess, sys, tempfile, time, urllib.request, urllib.error
from pathlib import Path
HERE=Path(__file__).resolve().parent

def request(base, path, method='GET', payload=None):
    data=None if payload is None else json.dumps(payload).encode()
    req=urllib.request.Request(base+path,data=data,method=method,headers={'Content-Type':'application/json'})
    try:
        with urllib.request.urlopen(req,timeout=3) as r: return r.status,r.read(),r.headers
    except urllib.error.HTTPError as e: return e.code,e.read(),e.headers

def main():
    with socket.socket() as s:
        s.bind(('127.0.0.1',0)); port=s.getsockname()[1]
    with tempfile.TemporaryDirectory(prefix='chronaura-studio-test-') as td:
        env=os.environ.copy(); env['CHRONAURA_STUDIO_PORT']=str(port); env['CHRONAURA_STAGED_CONFIG']=str(Path(td)/'staged.json'); env['CHRONAURA_STATUS']=str(Path(td)/'engine-status.json'); env['CHRONAURA_CONTROL']=str(Path(td)/'engine-control'); env['CHRONAURA_LAB_WORKSPACE']=str(Path(td)/'lab'); env['CHRONAURA_COMPONENTS']=str(Path(td)/'components'); env['CHRONAURA_ENGINE_CONTROL_HELPER']=str(Path(td)/'missing-helper')
        proc=subprocess.Popen([sys.executable,str(HERE/'server.py')],env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        base=f'http://127.0.0.1:{port}'
        try:
            for _ in range(40):
                try:
                    code,body,_=request(base,'/api/v1/health')
                    if code==200: break
                except Exception: time.sleep(.1)
            else: raise AssertionError('server did not start')
            assert json.loads(body)['version']=='2.3.0-rc3'
            code,body,_=request(base,'/api/v1/capabilities'); caps=json.loads(body); assert code==200 and 'cpu' in caps and 'isa' in caps['cpu']
            code,body,_=request(base,'/api/v1/status'); assert code==200 and json.loads(body)['connected'] is False
            code,body,_=request(base,'/api/v1/analyzer'); assert code==200 and json.loads(body)['mode']=='off' and json.loads(body)['available'] is False
            code,body,_=request(base,'/api/v1/analyzer/mode','POST',{'mode':'scope'}); assert code==409
            status_path=Path(env['CHRONAURA_STATUS']); status_path.write_text(json.dumps({'analyzer':{'mode':'off'}}))
            code,body,_=request(base,'/api/v1/analyzer/mode','POST',{'mode':'scope'}); cmd=json.loads(body); assert code==202 and cmd['mode']=='scope'
            control=Path(env['CHRONAURA_CONTROL']).read_text(); assert 'cmd=analyzer_mode' in control and 'value=scope' in control
            status_path.write_text(json.dumps({'analyzer':{'mode':'scope'}}))
            Path(str(status_path)+'.scope.json').write_text(json.dumps({'mode':'scope','sequence':7,'input':{'frames':256},'output':{'format':'S16_LE'}}))
            code,body,_=request(base,'/api/v1/analyzer'); an=json.loads(body); assert code==200 and an['available'] is True and an['snapshot']['sequence']==7
            code,body,_=request(base,'/api/v1/analyzer/mode','POST',{'mode':'bad'}); assert code==400
            code,body,_=request(base,'/api/v1/profiles'); catalog=json.loads(body); prof=catalog['modulators']['profiles']; filters=catalog['filters']['filters']; assert code==200 and len(prof)==5
            assert catalog['pipeline']['orders']['pcm_dsp']==['input','ring_buffer','eq','fir','asrc','gain','dither','quantizer','output']
            assert catalog['pipeline']['orders']['pcm_to_dsd']==['input','ring_buffer','eq','fir','asrc','gain','halfband','mod','dop','output']
            assert catalog['pipeline']['dither_position']=='after-gain-before-final-pcm-quantizer'
            assert catalog['pipeline']['noise_reduction_implemented'] is False and catalog['noise_reduction']['implemented'] is False
            assert catalog['eq']['profiles'][0]['id']=='q-acoustics-3020i-asr-amir'
            assert {p['id'] for p in prof}=={'ca.ref.05','ca.temporal.07','ca.dynamic.05','ca.multistage.32','ca.feedback.05'}
            assert {p['label'] for p in prof}=={'NoiseLoop-5','AccuMath','Kinetic Chaos','Cascade Matrix','Velvet Analog'}
            assert all(isinstance(p.get('legacy_names'),list) for p in prof)
            assert all(p.get('virtual_validation')=='pass' for p in prof)
            assert 'x16_min_2048.caf' in filters and filters['x16_min_2048.caf']['phase']=='minima'
            assert filters['x16_min_2048.caf']['display_name']=='TrueTransient-16x · 2048'
            assert filters['x16_lin_2048.caf']['display_name']=='LinearPoint-16x · 2048'
            assert filters['x8_min_1024.caf']['display_name']=='AuraCausal-8x · 1024'
            ui=(HERE/'assets'/'js'/'studio.js').read_text(encoding='utf-8')
            html=(HERE/'index.html').read_text(encoding='utf-8')
            assert all(key in html for key in ('overview-input','overview-output','overview-mode','overview-filter','overview-eq','overview-processing','chain','chain-bypassed','dither-select','lab-config-eq','lab-config-fir','lab-config-mod','lab-config-nr'))
            assert 'renderOverview();' in ui and all(key in html for key in ('profile-filters','profile-eq','profile-modulators'))
            assert all(token in ui for token in ('function renderPipeline','pipeline?.orders?.[orderKey]','function profileState','selectedPipelineNode','clock-sync-mode','Simulato · nessun runtime'))
            assert 'Q Acoustics 3020i' in (HERE/'server.py').read_text(encoding='utf-8') and "BUILTIN_EQ_PROFILES" in (HERE/'server.py').read_text(encoding='utf-8')
            assert 'profileLabel(eng.dsd_modulator)' in ui and 'filterLabel(f.name)' in ui
            assert 'eng.dsd_modulator_label||profileLabel(eng.dsd_modulator)' in ui
            assert 'NoiseLoop-5' in ui or 'profileLabel' in ui
            assert "selectedProfile=chosen('dsd_modulator')" in ui and "selectedFilter=chosen('filter')" in ui
            assert 'renderProfiles(profile);renderFilters(profile.filters);' in ui and 'renderConfig(config)' in ui
            assert 'timing-block-budget' in (HERE/'index.html').read_text(encoding='utf-8') and 'dsp.timing||{}' in ui and 'timing-deadlines' in ui
            assert filters['x16_min_2048.caf']['oversampling']==16 and filters['x16_min_2048.caf']['total_taps']==2048
            code,body,_=request(base,'/api/v1/config/staged','PUT',{'filter':'x16_min_2048.caf','output_mode':'dsd256','dsd_modulator':'ca.temporal.07','gain_db':-7.0,'drift':False})
            saved=json.loads(body); assert code==200 and saved['applied'] is False and saved['staged']['filter']=='x16_min_2048.caf'
            code,body,_=request(base,'/api/v1/advisor'); advisor=json.loads(body); assert code==200 and advisor['dsd_fir_geometry']['state']=='compatible' and advisor['dsd_fir_geometry']['sample_rate_out_hz']==705600
            code,body,_=request(base,'/api/v1/safety'); safety=json.loads(body); assert code==200 and safety['dsd_fir_geometry']['state']=='compatible'
            # API accepts canonical profile IDs; labels are presentation-only.
            for canonical in ['ca.temporal.07','ca.ref.05','ca.dynamic.05','ca.multistage.32','ca.feedback.05']:
                code,body,_=request(base,'/api/v1/config/staged','PUT',{'dsd_modulator':canonical})
                assert code==200 and json.loads(body)['staged']['dsd_modulator']==canonical
            code,body,_=request(base,'/api/v1/config/staged','PUT',{'dsd_modulator':'AccuMath'})
            assert code==400
            code,body,_=request(base,'/api/v1/config/staged','PUT',{'dsd_modulator':'purelinear-5'})
            assert code==400
            code,body,_=request(base,'/api/v1/config/staged','PUT',{'dsd_modulator':'brand-name'})
            assert code==400
            code,body,_=request(base,'/api/v1/config/staged','PUT',{'eq':'q-acoustics-3020i-asr-amir'})
            assert code==200 and json.loads(body)['staged']['eq']=='q-acoustics-3020i-asr-amir'
            code,body,_=request(base,'/api/v1/config/staged','PUT',{'eq':'amir'})
            assert code==200 and json.loads(body)['staged']['eq']=='amir'
            code,body,_=request(base,'/api/v1/config/apply','POST',{})
            assert code==503 and 'helper' in json.loads(body)['error']
            code,body,_=request(base,'/api/v1/config/staged','PUT',{'path_mode':'direct','capture_rate':44100,'direct_eq':'off','direct_asrc':False,'direct_clock_monitor':True,'output_mode':'pcm'})
            direct=json.loads(body); assert code==200 and direct['staged']['path_mode']=='direct' and direct['staged']['capture_rate']==44100 and direct['staged']['direct_asrc'] is False and direct['staged']['direct_clock_monitor'] is True
            code,body,_=request(base,'/api/v1/config/staged','PUT',{'direct_eq':'q-acoustics-3020i-asr-amir'})
            assert code==200 and json.loads(body)['staged']['direct_eq']=='q-acoustics-3020i-asr-amir'
            code,body,_=request(base,'/api/v1/config/staged','PUT',{'path_mode':'direct','output_mode':'dsd256','capture_rate':48000})
            assert code==400 and 'capture_rate' in json.loads(body)['error']
            code,body,_=request(base,'/api/v1/config/staged','PUT',{'path_mode':'direct','output_mode':'dsd256','capture_rate':44100,'dsd_modulator':'ca.ref.05'})
            assert code==200 and json.loads(body)['staged']['path_mode']=='direct' and json.loads(body)['staged']['output_mode']=='dsd256'
            code,body,_=request(base,'/api/v1/config/staged','PUT',{'path_mode':'direct','output_mode':'pcm'})
            assert code==200
            code,body,_=request(base,'/api/v1/config/staged','PUT',{'direct_asrc':'true'})
            assert code==400
            code,body,_=request(base,'/api/v1/config/staged','PUT',{'direct_clock_monitor':'true'})
            assert code==400
            code,body,_=request(base,'/api/v1/components'); components=json.loads(body); assert code==200 and set(components['available'])=={'filters','eq','modulators'} and set(components['imported'])=={'filters','eq','modulators'}
            # Hardware Advisor uses the runtime-negotiated rate facts when available.
            status_path.write_text(json.dumps({'capture':{'rate_hz':44100},'playback':{'rate_hz':705600},'dsp':{'filter':{'oversampling':16}}}))
            code,body,_=request(base,'/api/v1/advisor'); advisor=json.loads(body); assert code==200 and 'checks' in advisor and 'audio' in advisor
            negotiated=next(x for x in advisor['checks'] if x['id']=='negotiated-rates'); assert negotiated['state']=='compatible'
            status_path.write_text(json.dumps({'capture':{'rate_hz':44100},'playback':{'rate_hz':700000},'dsp':{'filter':{'oversampling':16}}}))
            code,body,_=request(base,'/api/v1/advisor'); advisor=json.loads(body); negotiated=next(x for x in advisor['checks'] if x['id']=='negotiated-rates'); assert negotiated['state']=='warning'
            code,body,_=request(base,'/api/v1/safety'); safety=json.loads(body); assert code==200 and 'can_start' in safety and 'blockers' in safety
            code,body,headers=request(base,'/')
            html=body.decode(); assert code==200 and '<title>ChronAura</title>' in html and 'dsp-form' in html
            assert headers.get_content_type()=='text/html'
            for path in ['/manifest.webmanifest','/icon.svg','/sw.js','/assets/css/studio.css','/assets/js/studio.js']:
                code,_,_=request(base,path); assert code==200, path
            print('PASS Studio API: health, capabilities, Components/Advisor/Safety endpoints, profile catalog, staged write, Direct Path and passive clock-monitor validation, canonical profile IDs, label rejection, retired-profile rejection, controlled apply guard, modular UI/CSS/JS and PWA assets')
        finally:
            proc.terminate()
            try: proc.wait(timeout=3)
            except subprocess.TimeoutExpired: proc.kill(); proc.wait()

if __name__=='__main__': main()
