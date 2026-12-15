#!/usr/bin/env python3
"""Recompute numerical profile QA from the shipped coefficient arrays."""
from pathlib import Path
import json
import numpy as np
import pandas as pd
from scipy.signal import freqz
ROOT=Path(__file__).resolve().parents[1]
cat=json.loads((ROOT/'data/profile_catalog.json').read_text(encoding='utf-8'))
rows=[]; failures=[]
for p in cat['profiles']:
 h=pd.read_csv(ROOT/p['coefficients_csv'])['coefficient_float64'].to_numpy(float)
 if not np.all(np.isfinite(h)): failures.append(p['profile_id']+': nonfinite coefficient')
 if abs(np.sum(h)-16)>1e-6: failures.append(p['profile_id']+': sum != 16')
 phases=np.array([np.sum(h[k::16]) for k in range(16)])
 f,H=freqz(h,worN=131072,fs=cat['sample_rate_out_hz'])
 db=20*np.log10(np.maximum(np.abs(H)/16,1e-12))
 pb=db[(f>=100)&(f<=20000)]
 rows.append({'profile_id':p['profile_id'],'taps':len(h),'sum_gain':np.sum(h),'polyphase_min':phases.min(),
  'polyphase_max':phases.max(),'polyphase_peak_to_peak':np.ptp(phases),'passband_ripple_100_20k_db':np.ptp(pb),
  'gain_20k_db':np.interp(20000,f,db),'gain_22k05_db':np.interp(22050,f,db),'gain_25k_db':np.interp(25000,f,db),
  'provenance_class':p['provenance_class'],'curve_fit_validation':'NOT PERFORMED: no source-pixel trace / no physical output measurement'})
out=ROOT/'data/reports/profile_implementation_metrics_recomputed.csv'; pd.DataFrame(rows).to_csv(out,index=False,float_format='%.10g')
# Implementation QA thresholds intentionally do not imply fidelity to a manufacturer response.
for r in rows:
 if r['polyphase_min']<0.97 or r['polyphase_max']>1.03: failures.append(r['profile_id']+': polyphase phase-sum outside 0.97..1.03')
status={'profile_count':len(rows),'failure_count':len(failures),'failures':failures,
        'passed':len(failures)==0,'scope':'finite coefficients, interpolation gain, polyphase continuity only; not source curve fit or DAC hardware validation'}
(ROOT/'data/reports/verification_summary.json').write_text(json.dumps(status,indent=2),encoding='utf-8')
print(json.dumps(status,indent=2))
if failures: raise SystemExit(1)
