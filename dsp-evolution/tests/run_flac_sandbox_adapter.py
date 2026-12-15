#!/usr/bin/env python3
"""Lossless PCM24 FLAC decode adapter integration test."""
from __future__ import annotations
import pathlib, shutil, struct, subprocess, sys, tempfile, wave

renderer=pathlib.Path(sys.argv[1]); root=pathlib.Path(sys.argv[2])
flac=shutil.which('flac')
if not flac:
    print('SKIP: flac CLI not installed')
    raise SystemExit(0)
with tempfile.TemporaryDirectory(prefix='chronaura-flac-test-') as temp:
    temp=pathlib.Path(temp); source=temp/'source.wav'; encoded=temp/'source.flac'
    wav_out=temp/'wav-render.wav'; flac_out=temp/'flac-render.wav'
    with wave.open(str(source),'wb') as w:
        w.setnchannels(2);w.setsampwidth(3);w.setframerate(44100)
        payload=bytearray()
        for i in range(4096):
            for scale in (0.77,0.61):
                value=round(scale*8388607*__import__('math').sin(2*__import__('math').pi*997*i/44100))
                payload.extend((value&0xFFFFFF).to_bytes(3,'little'))
        w.writeframes(payload)
    enc=subprocess.run([flac,'--silent','--force','--output-name',str(encoded),str(source)],capture_output=True,text=True)
    if enc.returncode: raise SystemExit(enc.stderr or enc.stdout)
    caf=root/'dsp-evolution/filters/x8_lin_1024.caf'
    common=['off','-6','24','off']
    a=subprocess.run([str(renderer),str(source),str(wav_out),str(caf),*common],capture_output=True,text=True)
    b=subprocess.run([sys.executable,str(root/'scripts/render_flac_sandbox.py'),str(encoded),str(flac_out),str(caf),
                      '--renderer',str(renderer),'--eq','off','--gain-db','-6','--bits','24','--dither','off'],
                     capture_output=True,text=True)
    if a.returncode or b.returncode: raise SystemExit(a.stdout+a.stderr+b.stdout+b.stderr)
    if wav_out.read_bytes()!=flac_out.read_bytes(): raise SystemExit('FLAC adapter render differs from original PCM24 WAV render')
print('PASS: PCM24 FLAC decoded losslessly and rendered bit-identically to source WAV through C++ DSP')
