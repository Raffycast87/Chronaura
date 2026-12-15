#!/usr/bin/env python3
"""Bit-exact stream-worker equivalence against the qualified C++ WAV renderer."""
import json, math, pathlib, struct, subprocess, sys, tempfile, wave
worker=pathlib.Path(sys.argv[1]); renderer=pathlib.Path(sys.argv[2]); root=pathlib.Path(sys.argv[3])
caf=root/'dsp-evolution/filters/x8_lin_1024.caf'
with tempfile.TemporaryDirectory(prefix='chronaura-stream-eq-') as td:
    td=pathlib.Path(td); src=td/'input.wav'; dst=td/'offline.wav'
    rate=44100; frames=2049; samples=[]; wav=bytearray()
    for i in range(frames):
        l=round(0.73*32767*math.sin(2*math.pi*1237*i/rate))
        r=round(0.61*32767*math.sin(2*math.pi*1973*i/rate))
        wav += struct.pack('<hh',l,r)
        samples.extend((l/32768.0,r/32768.0))
    with wave.open(str(src),'wb') as f:
        f.setnchannels(2); f.setsampwidth(2); f.setframerate(rate); f.writeframes(wav)
    rr=subprocess.run([str(renderer),str(src),str(dst),str(caf),'amir','0','24','tpdf'],capture_output=True,text=True)
    if rr.returncode: raise SystemExit(rr.stdout+'\n'+rr.stderr)
    meta=json.loads(rr.stdout.strip()); gain=meta['gain_db_applied']
    # Deliberately irregular block sizes model the producer's packet boundaries.
    packet=bytearray(); pos=0; sizes=(1,17,256,63,129,7,256,3,191)
    k=0
    while pos<frames:
        n=min(sizes[k%len(sizes)],frames-pos); packet += struct.pack('<I',n)
        for v in samples[pos*2:(pos+n)*2]: packet += struct.pack('<d',v)
        pos+=n; k+=1
    wr=subprocess.run([str(worker),str(caf),'amir',str(gain),'24','tpdf'],input=bytes(packet),capture_output=True)
    if wr.returncode: raise SystemExit(wr.stderr.decode(errors='replace'))
    with wave.open(str(dst),'rb') as f:
        assert f.getnframes()==meta['output_frames']; expected=f.readframes(f.getnframes())
    assert wr.stdout==expected, f'PCM stream differs from offline reference: {len(wr.stdout)} vs {len(expected)} bytes'
    report={'schema':'chronaura-pcm-stream-equivalence/1','status':'PASS','input_frames':frames,
            'output_frames':meta['output_frames'],'block_sizes':'irregular 1..256 frames',
            'caf':caf.name,'eq':'amir','gain_db':gain,'bit_exact':True,
            'stream_worker_report':wr.stderr.decode(errors='replace').strip()}
    out=root/'dsp-evolution/lab_results/pcm_stream_worker_equivalence_latest.json'
    out.parent.mkdir(parents=True,exist_ok=True); out.write_text(json.dumps(report,indent=2)+'\n')
print('PASS: continuous framed PCM worker is bit-exact with offline C++ renderer, including FIR tail and irregular block boundaries')
