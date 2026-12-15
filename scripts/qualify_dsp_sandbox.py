#!/usr/bin/env python3
"""Run deterministic synthetic NR/TPDF/HP-TPDF/NS Sandbox qualification."""
from __future__ import annotations
import argparse, json, math, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.signal import welch
from studio.virtual_dsp_sandbox import mmse_log_nr, quantize_pcm


def rms(x): return float(np.sqrt(np.mean(np.asarray(x, dtype=np.float64) ** 2)))
def db(x): return 20.0 * math.log10(max(float(x), 1e-15))
def band_power(f, p, lo, hi):
    m=(f>=lo)&(f<hi)
    return float(np.trapezoid(p[m],f[m])) if np.any(m) else 0.0


def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--output',default='build/dsp_sandbox_qualification.json'); args=ap.parse_args()
    fs=44100; n=fs*3; t=np.arange(n)/fs; rng=np.random.default_rng(20261113)
    noise_ref=rng.normal(0,0.015,size=(fs,2))
    clean=np.column_stack([0.18*np.sin(2*np.pi*997*t),0.18*np.sin(2*np.pi*997*t+0.2)])
    noisy=clean+rng.normal(0,0.015,size=clean.shape)
    den, nr=mmse_log_nr(noisy,noise_ref,fs)
    def snr(a,b): return 10*math.log10(np.mean(a*a)/max(np.mean((a-b)**2),1e-20))
    nr_metrics={**nr.__dict__,"snr_input_db":snr(clean,noisy),"snr_output_db":snr(clean,den),"snr_improvement_db":snr(clean,den)-snr(clean,noisy)}
    zero=np.zeros((262144,2),dtype=np.float64)
    quant={}
    for dith,shape in [('tpdf','off'),('hp_tpdf','off'),('tpdf','ns1'),('tpdf','ns2'),('hp_tpdf','ns1'),('hp_tpdf','ns2')]:
        q,meta=quantize_pcm(zero,24,dither=dith,noise_shape=shape,seed=777)
        e=q.astype(np.float64)/2**23
        f,p=welch(e[:,0],fs=fs,nperseg=8192,noverlap=4096,scaling='density')
        quant[f'{dith}+{shape}']={**meta,"rms":rms(e),"low_0_5k_power":band_power(f,p,0,5000),"high_5_20k_power":band_power(f,p,5000,20000)}
    # Synthetic stimulus bank for end-to-end finite/range/continuity checks.
    tt=np.arange(fs,dtype=np.float64)/fs
    impulse=np.zeros((len(tt),2)); impulse[len(tt)//2,:]=0.8
    sine=np.column_stack([0.1*np.sin(2*np.pi*997*tt),0.1*np.sin(2*np.pi*997*tt)])
    triangle=np.column_stack([0.15*(2/np.pi)*np.arcsin(np.sin(2*np.pi*440*tt))]*2)
    square=np.column_stack([0.12*np.sign(np.sin(2*np.pi*440*tt))]*2)
    white=rng.normal(0,0.08,(len(tt),2))
    freqs=np.fft.rfftfreq(len(tt),1/fs); spec=rng.normal(size=(len(freqs),2))+1j*rng.normal(size=(len(freqs),2))
    spec[0]=0; pink=np.fft.irfft(spec/np.sqrt(np.maximum(freqs[:,None],1.0)),n=len(tt),axis=0); pink*=0.08/max(rms(pink),1e-12)
    brown=np.cumsum(white,axis=0); brown*=0.08/max(rms(brown),1e-12)
    stimuli={"silence":np.zeros((len(tt),2)),"impulse":impulse,"sine_997":sine,"triangle_440":triangle,"square_440":square,"white_noise":white,"pink_noise":pink,"brown_noise":brown}
    stimulus_metrics={}
    for name,sig in stimuli.items():
        row={"rms":rms(sig),"peak":float(np.max(np.abs(sig))),"finite":bool(np.all(np.isfinite(sig)))}
        q,meta=quantize_pcm(sig,24,dither="hp_tpdf",noise_shape="ns1",seed=125)
        row["24bit_clipped_samples"]=meta["clipped_samples"]
        row["24bit_range_ok"]=bool(q.min()>=-(2**23) and q.max()<=2**23-1)
        stimulus_metrics[name]=row
    valid_bits={}
    for bits in (16,24,32):
        q,meta=quantize_pcm(sine,bits,dither="hp_tpdf",noise_shape="ns1",seed=101+bits)
        valid_bits[str(bits)]={"clipped_samples":meta["clipped_samples"],"range_ok":bool(q.min()>=-(2**(bits-1)) and q.max()<=2**(bits-1)-1)}
    result={"schema":"chronaura-dsp-sandbox-qualification/1","mode":"offline-synthetic-only","sample_rate":fs,"frames":n,"nr":nr_metrics,"quantizer":quant,"stimuli":stimulus_metrics,"valid_bit_depths":valid_bits,
            "limitations":["NR profile requires a noise-only reference","NR is offline Sandbox prototype; not connected to real-time Engine","No VM42 CPU/deadline or audio-hardware qualification","No Shibata coefficients claimed or enabled"]}
    out=Path(args.output); out.parent.mkdir(parents=True,exist_ok=True); out.write_text(json.dumps(result,indent=2,allow_nan=False)+'\n',encoding='utf-8')
    print(json.dumps(result,indent=2))

if __name__=='__main__': main()
