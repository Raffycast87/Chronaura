#!/usr/bin/env python3
"""Offline planner for staged integer-factor CAF chains; does not alter runtime."""
from __future__ import annotations
import argparse, json

VALID=(2,4,8,16)
def plan(total_factor, stages, input_rate, taps_per_phase=128, channels=2, sample_bytes=8):
    if total_factor not in (4,8,16,32): raise ValueError('fattore totale ammesso: 4, 8, 16, 32')
    if not stages or len(stages)>4 or any(x not in VALID for x in stages): raise ValueError('stadi ammessi: 2x/4x/8x/16x, massimo 4')
    product=1
    for x in stages: product*=x
    if product!=total_factor: raise ValueError('prodotto degli stadi diverso dal fattore totale')
    if input_rate not in (44100,48000,88200,96000): raise ValueError('sample rate non supportato dal planner')
    rate=input_rate; rows=[]; total_coeff=0; max_rate=rate
    for i,factor in enumerate(stages,1):
        out=rate*factor
        # Cost model counts multiply-accumulates per input frame, stereo.
        macs=channels*taps_per_phase*factor
        coeff= factor*taps_per_phase
        total_coeff+=coeff; max_rate=max(max_rate,out)
        rows.append({'stage':i,'factor':factor,'input_rate':rate,'output_rate':out,
                     'taps_per_phase':taps_per_phase,'coefficients':coeff,
                     'estimated_macs_per_input_frame':macs,
                     'warning':'costo indicativo; misurare p99 sul VM42'})
        rate=out
    # Approximate state memory: two channels, history at each stage, float64.
    state_bytes=sum(2*taps_per_phase*8 for _ in stages)
    return {'schema':'chronaura-fir-cascade-plan/1','runtime_eligible':False,
            'total_factor':total_factor,'input_rate':input_rate,'output_rate':rate,
            'stages':rows,'coefficient_count':total_coeff,'state_memory_bytes':state_bytes,
            'qualification':'planner only; no runtime execution, no performance certification'}
if __name__=='__main__':
    ap=argparse.ArgumentParser(); ap.add_argument('--factor',type=int,required=True); ap.add_argument('--stages',required=True)
    ap.add_argument('--rate',type=int,default=44100); ap.add_argument('--taps',type=int,default=128)
    a=ap.parse_args(); print(json.dumps(plan(a.factor,[int(x) for x in a.stages.split(',')],a.rate,a.taps),indent=2))
