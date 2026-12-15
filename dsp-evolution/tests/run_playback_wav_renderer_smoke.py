#!/usr/bin/env python3
import hashlib, json, math, pathlib, struct, subprocess, sys, tempfile, wave
binary=pathlib.Path(sys.argv[1]); root=pathlib.Path(sys.argv[2]); caf_a=root/'dsp-evolution/filters/x8_lin_1024.caf'; caf_b=root/'dsp-evolution/filters/x8_min_1024.caf'
with tempfile.TemporaryDirectory(prefix='chronaura-playback-') as td:
    td=pathlib.Path(td); src=td/'stimulus.wav'; dst=td/'render_a.wav'; dst_b=td/'render_b.wav'; dst_dsd=td/'render_dop256.raw'
    rate=44100; frames=4096
    with wave.open(str(src),'wb') as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(rate)
        payload=bytearray()
        for i in range(frames):
            l=round(0.94*32767*math.sin(2*math.pi*2800*i/rate)); r=round(0.90*32767*math.sin(2*math.pi*2800*i/rate))
            payload += struct.pack('<hh',l,r)
        w.writeframes(payload)
    def render(caf,dst):
        run=subprocess.run([str(binary),str(src),str(dst),str(caf),'amir','0','24','tpdf'],capture_output=True,text=True)
        if run.returncode: raise SystemExit(run.stdout+'\n'+run.stderr)
        return json.loads(run.stdout.strip())
    meta=render(caf_a,dst); meta_b=render(caf_b,dst_b)
    dsd_profiles=[]
    profiles=['ca.ref.05','ca.temporal.07','ca.dynamic.05','ca.multistage.32','ca.feedback.05']
    for mult,caf in ((8,caf_a),(16,root/'dsp-evolution/filters/x16_lin_2048.caf')):
        for profile in profiles:
            dsd_run=subprocess.run([str(binary),str(src),str(dst_dsd),str(caf),'amir','0','24','off','dop256',profile],capture_output=True,text=True)
            if dsd_run.returncode: raise SystemExit(dsd_run.stdout+'\n'+dsd_run.stderr)
            dsd_meta=json.loads(dsd_run.stdout.strip()); dop=dst_dsd.read_bytes()
            assert dsd_meta['mode']=='dop256' and dsd_meta['dsd_profile']==profile and dsd_meta['output_rate']==705600
            assert dsd_meta['headroom_postcondition']=='PASS' and dsd_meta['peak_fs'] <= 10**(-1/20) + 1e-6
            assert len(dop)==(frames+128)*128 and len(dop)%8==0
            for i in range(0,len(dop),8):
                marker=0x05 if (i//8)%2==0 else 0xFA
                assert dop[i]==0 and dop[i+4]==0 and dop[i+3]==marker and dop[i+7]==marker
            dsd_profiles.append({'oversampling':mult,**dsd_meta,'dop_sha256':hashlib.sha256(dop).hexdigest()})
    assert meta['status']=='PASS' and meta['input_frames']==frames
    assert meta['output_frames']==(frames+128)*8
    for target,m in ((dst,meta),(dst_b,meta_b)):
        with wave.open(str(target),'rb') as w:
            assert w.getnchannels()==2 and w.getsampwidth()==4 and w.getframerate()==rate*8
            assert w.getnframes()==m['output_frames']; raw=w.readframes(w.getnframes())
        assert len(raw)==m['output_frames']*8
        assert math.isfinite(m['peak_fs']) and math.isfinite(m['rms_fs']) and m['clips']==0
        assert m['headroom_postcondition']=='PASS' and m['peak_fs'] <= 10**(-1/20) + 1e-6
        assert m['gain_db_applied'] < 0 and m['peak_fs'] <= 0.90 and m['prescan_peak_fs'] > 1.0
    # Adversarial finite-track headroom cases: the pre-scan and second-pass
    # postcondition must hold for silence, DC, alternating full scale and impulses.
    stress_cases = {
        'silence': lambda i: (0, 0),
        'dc_fullscale': lambda i: (32767, -32768),
        'alternating_fullscale': lambda i: (32767 if i % 2 == 0 else -32768,
                                           -32768 if i % 2 == 0 else 32767),
        'stereo_impulse': lambda i: (32767 if i == 0 else 0, -32768 if i == 0 else 0),
    }
    stress_reports=[]
    for case, sample_fn in stress_cases.items():
        stress_src=td/f'{case}.wav'; stress_dst=td/f'{case}_render.wav'
        with wave.open(str(stress_src),'wb') as w:
            w.setnchannels(2); w.setsampwidth(2); w.setframerate(rate)
            raw=bytearray()
            for i in range(frames): raw += struct.pack('<hh', *sample_fn(i))
            w.writeframes(raw)
        run=subprocess.run([str(binary),str(stress_src),str(stress_dst),str(caf_a),'amir','0','24','off'],capture_output=True,text=True)
        if run.returncode: raise SystemExit(f'{case}: '+run.stdout+'\n'+run.stderr)
        stress_meta=json.loads(run.stdout.strip())
        assert stress_meta['headroom_postcondition']=='PASS'
        assert stress_meta['peak_fs'] <= 10**(-1/20) + 1e-6
        assert stress_meta['clips']==0
        stress_reports.append({'case':case,'peak_fs':stress_meta['peak_fs'],
                               'prescan_peak_fs':stress_meta['prescan_peak_fs'],
                               'gain_db_applied':stress_meta['gain_db_applied']})
    # The renderer must preserve the normalized source amplitude of PCM24/32,
    # rather than silently truncating either input to the legacy S16 path.
    format_reports=[]
    for sample_width in (3,4):
        fmt_src=td/f'pcm{sample_width*8}.wav'; fmt_dst=td/f'pcm{sample_width*8}_render.wav'
        with wave.open(str(fmt_src),'wb') as w:
            w.setnchannels(2); w.setsampwidth(sample_width); w.setframerate(rate)
            payload=bytearray()
            for i in range(frames):
                normalized=0.72*math.sin(2*math.pi*997*i/rate)
                for channel_scale in (1.0,0.83):
                    if sample_width==3:
                        value=round(normalized*channel_scale*8388607)
                        payload.extend((value & 0xFFFFFF).to_bytes(3,'little'))
                    else:
                        value=round(normalized*channel_scale*2147483647)
                        payload.extend(struct.pack('<i',value))
            w.writeframes(payload)
        run=subprocess.run([str(binary),str(fmt_src),str(fmt_dst),str(caf_a),'off','-6','24','off'],capture_output=True,text=True)
        if run.returncode: raise SystemExit(f'PCM{sample_width*8}: '+run.stdout+'\n'+run.stderr)
        meta_fmt=json.loads(run.stdout.strip())
        assert meta_fmt['input_bits']==sample_width*8
        assert meta_fmt['headroom_postcondition']=='PASS' and meta_fmt['peak_fs'] <= 10**(-1/20)+1e-6
        assert meta_fmt['clips']==0
        format_reports.append({'input_bits':sample_width*8,'peak_fs':meta_fmt['peak_fs'],
                               'gain_db_applied':meta_fmt['gain_db_applied']})
    # Malformed/unsupported inputs must fail closed instead of producing an empty or partial render.
    invalid_inputs=[]
    empty=td/'empty.wav'
    with wave.open(str(empty),'wb') as w:
        w.setnchannels(2);w.setsampwidth(2);w.setframerate(rate);w.writeframes(b'')
    mono=td/'mono.wav'
    with wave.open(str(mono),'wb') as w:
        w.setnchannels(1);w.setsampwidth(2);w.setframerate(rate);w.writeframes(b'\x00\x00'*32)
    for invalid in (empty,mono):
        invalid_out=td/(invalid.stem+'_invalid_render.wav')
        run=subprocess.run([str(binary),str(invalid),str(invalid_out),str(caf_a)],capture_output=True,text=True)
        assert run.returncode != 0 and not invalid_out.exists()
        invalid_inputs.append(invalid.name)
    abx=root/'scripts/compare_playback_renders.py'; about=td/'ab.json'
    ab=subprocess.run([sys.executable,str(abx),str(dst),str(dst_b),'--output',str(about)],capture_output=True,text=True)
    if ab.returncode: raise SystemExit(ab.stdout+'\n'+ab.stderr)
    abmeta=json.loads(about.read_text())
    assert abmeta['status']=='PASS' and not abmeta['bit_identical'] and abmeta['residual_rms_fs']>0
    def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
    report={'schema':'chronaura-playback-render-smoke/1','status':'PASS','scope':'Synthetic PCM16 stereo WAV rendered by actual ca::Dsp C++ code; not a full media-player or device playback test.','input_sha256':sha(src),'render_a_sha256':sha(dst),'render_b_sha256':sha(dst_b),'render_a':meta,'render_b':meta_b,'dsd_profile_matrix':dsd_profiles,'headroom_adversarial_cases':stress_reports,'input_format_matrix':format_reports,'invalid_input_rejections':invalid_inputs,'ab_numeric':abmeta,'renderer_source_sha256':sha(root/'dsp-evolution/tools/playback_wav_renderer.cpp'),'test_source_sha256':sha(pathlib.Path(__file__))}
    report_path=root/'dsp-evolution/lab_results/phase5_playback_renderer_smoke_latest.json';report_path.parent.mkdir(parents=True,exist_ok=True);report_path.write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n')
print('PASS: WAV/DoP256 renderer, track pre-scan plus output headroom postcondition, adversarial PCM stimuli, EQ, quantizer/dither, FIR tail, PCM16/24/32 input, 5×x8/x16 DSD profiles and numeric A/B')
