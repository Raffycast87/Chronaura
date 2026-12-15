#!/usr/bin/env python3
"""Lossless FLAC-to-ChronAura offline renderer adapter.

Uses the reference `flac` CLI to decode to a temporary WAV, then invokes the
same C++ DSP renderer used by WAV tests. This is an offline Sandbox adapter,
not a realtime libFLAC/player integration.
"""
from __future__ import annotations
import argparse, shutil, subprocess, sys, tempfile
from pathlib import Path


def main() -> int:
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('input_flac',type=Path)
    ap.add_argument('output',type=Path)
    ap.add_argument('filter_caf',type=Path)
    ap.add_argument('--renderer',type=Path,required=True)
    ap.add_argument('--eq',default='off')
    ap.add_argument('--gain-db',default='-6')
    ap.add_argument('--bits',default='24')
    ap.add_argument('--dither',default='tpdf')
    ap.add_argument('--mode',default='pcm',choices=('pcm','dop256'))
    ap.add_argument('--profile',default='ca.ref.05')
    args=ap.parse_args()
    if args.input_flac.is_symlink():
        ap.error('input FLAC must not be a symlink')
    source=args.input_flac.resolve(); renderer=args.renderer.resolve(); caf=args.filter_caf.resolve()
    if not source.is_file():
        ap.error('input FLAC must be an existing regular file (not a symlink)')
    if not renderer.is_file() or not caf.is_file():
        ap.error('renderer binary or CAF filter not found')
    flac=shutil.which('flac')
    if not flac:
        print('FLAC decoder unavailable: install the reference flac command-line decoder',file=sys.stderr)
        return 69
    with tempfile.TemporaryDirectory(prefix='chronaura-flac-') as temp:
        decoded=Path(temp)/'decoded.wav'
        decode=subprocess.run([flac,'--silent','--decode','--force','--output-name',str(decoded),str(source)],
                              capture_output=True,text=True)
        if decode.returncode:
            print((decode.stderr or decode.stdout).strip(),file=sys.stderr)
            return decode.returncode or 1
        run=subprocess.run([str(renderer),str(decoded),str(args.output.resolve()),str(caf),args.eq,
                            args.gain_db,args.bits,args.dither,args.mode,args.profile],
                           capture_output=True,text=True)
        if run.stdout: print(run.stdout,end='')
        if run.stderr: print(run.stderr,file=sys.stderr,end='')
        return run.returncode

if __name__=='__main__':
    raise SystemExit(main())
