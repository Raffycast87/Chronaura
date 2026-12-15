#!/usr/bin/env python3
"""Bit-exact integration comparison of scalar-reference and SSE2 FIR kernels."""
from __future__ import annotations
import pathlib, random, subprocess, sys, tempfile, wave

sse2 = pathlib.Path(sys.argv[1])
scalar = pathlib.Path(sys.argv[2])
root = pathlib.Path(sys.argv[3])
caf = root / 'dsp-evolution/filters/x16_lin_2048.caf'
with tempfile.TemporaryDirectory(prefix='chronaura-dot8-') as temp:
    temp = pathlib.Path(temp)
    source = temp / 'input.wav'
    rng = random.Random(0xC4A0A)
    with wave.open(str(source), 'wb') as wav:
        wav.setnchannels(2); wav.setsampwidth(2); wav.setframerate(44100)
        payload = bytearray()
        for _ in range(8192):
            payload.extend(int(rng.randint(-32768, 32767)).to_bytes(2, 'little', signed=True))
            payload.extend(int(rng.randint(-32768, 32767)).to_bytes(2, 'little', signed=True))
        wav.writeframes(payload)
    outputs=[]
    for name, binary in (('sse2', sse2), ('scalar', scalar)):
        dest = temp / f'{name}.wav'
        proc = subprocess.run([str(binary), str(source), str(dest), str(caf), 'amir', '-6', '24', 'tpdf'],
                              capture_output=True, text=True)
        if proc.returncode:
            raise SystemExit(f'{name} renderer failed: {proc.stdout}\n{proc.stderr}')
        outputs.append(dest.read_bytes())
    if outputs[0] != outputs[1]:
        raise SystemExit('FAIL: SSE2 FIR kernel differs from scalar reference output')
print('PASS: SSE2 and scalar FIR renderer outputs are byte-identical (PCM32 WAV, fixed dither seed)')
