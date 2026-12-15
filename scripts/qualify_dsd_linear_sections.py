#!/usr/bin/env python3
"""Audit Schur stability of the declared linear recursive sections used by DSD.

This is deliberately NOT a proof of global nonlinear sigma-delta stability.
It checks the denominator polynomials in the shipped C++ source, using a
high-precision Schur recursion, and records reflection coefficients/margins.
"""
from __future__ import annotations
import argparse, json, re
from decimal import Decimal, getcontext
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
getcontext().prec = 80


def _numbers(text: str) -> list[Decimal]:
    values: list[Decimal] = []
    for token in text.split(','):
        token = token.strip()
        if not token:
            continue
        value = float.fromhex(token) if '0x' in token.lower() else float(token)
        values.append(Decimal.from_float(value))
    if len(values) < 2:
        raise ValueError('denominator must have at least first and last coefficient')
    return values


def _capture(source: str, pattern: str, label: str) -> list[Decimal]:
    match = re.search(pattern, source, re.S)
    if not match:
        raise ValueError(f'cannot extract {label} from source')
    return _numbers(match.group(1))


def schur_stability(coefficients: list[Decimal]) -> dict:
    """Return Schur reflection coefficients for A(z^-1), a0 normalized."""
    a = list(coefficients)
    if a[0] == 0:
        raise ValueError('zero leading coefficient')
    a = [x / a[0] for x in a]
    reflections: list[Decimal] = []
    while len(a) > 1:
        k = a[-1] / a[0]
        reflections.append(k)
        if not k.is_finite() or abs(k) >= 1:
            return {'stable': False, 'reflection_coefficients': [str(x) for x in reflections],
                    'minimum_margin': str(min((Decimal(1)-abs(x) for x in reflections), default=Decimal(0)))}
        degree = len(a) - 1
        reduced = [a[0] * a[i] - a[-1] * a[degree-i] for i in range(degree)]
        scale = max(abs(x) for x in reduced)
        if scale == 0:
            raise ValueError('degenerate Schur reduction')
        a = [x / scale for x in reduced]
    margin = min((Decimal(1)-abs(x) for x in reflections), default=Decimal(1))
    return {'stable': True, 'reflection_coefficients': [str(x) for x in reflections],
            'minimum_margin': str(margin)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--output', default='dsp-evolution/lab_results/dsd_linear_stability_latest.json')
    args = ap.parse_args()
    stereo = (ROOT/'dsp-evolution/src/dsd_modulators_stereo_sse2.hpp').read_text()
    advanced = (ROOT/'dsp-evolution/src/advanced_candidates_v1.hpp').read_text()
    mash = (ROOT/'dsp-evolution/src/dsd_multistage32.hpp').read_text()
    checks = []
    checks.append(('feedback.order5', _capture(stereo, r'static Core::Coeff make_a\(\).*?return \{\{([^}]+)\}\}', 'feedback denominator')))
    for family, source in (('dynamic', advanced), ('temporal', advanced)):
        body = re.search(rf'{family}_config\(\).*?return c;', source, re.S)
        if not body:
            raise ValueError(f'cannot extract {family} config')
        for variant in ('fast', 'safe'):
            checks.append((f'{family}.{variant}', _capture(body.group(0), rf'a_{variant} = \{{\{{([^}}]+)\}}\}}', f'{family} {variant} denominator')))
    checks.append(('mash.stage_a', _capture(stereo, r'DA\[4\]=\{([^}]+)\}', 'MASH stage A denominator')))
    checks.append(('mash.stage_b', _capture(stereo, r'DB\[3\]=\{([^}]+)\}', 'MASH stage B denominator')))
    checks.append(('mash.final_ntf', _capture(mash, r'kFinalDenominator\{\{([^}]+)\}\}', 'MASH final NTF denominator')))
    results=[]
    for name, coeff in checks:
        results.append({'section':name, 'order':len(coeff)-1, **schur_stability(coeff)})
    # All recursive denominator sections must be strictly Schur stable.
    passed = all(row['stable'] for row in results)
    report = {'schema':'chronaura-dsd-linear-section-stability/1', 'status':'PASS' if passed else 'FAIL',
              'method':'80-digit Decimal Schur recursion over exact binary64 coefficient values parsed from C++ source',
              'sections':results,
              'scope_limitations':['This is a linear denominator-section stability check only.',
                  'It does not prove global stability of the nonlinear one-bit quantizer feedback loop.',
                  'It does not qualify idle tones, limit cycles, noise shaping, THD+N, or runtime CPU deadlines.',
                  'Nonlinear stress/endurance and VM42 hardware qualification remain separate gates.'],
              'source_sha256':{name:__import__('hashlib').sha256((ROOT/name).read_bytes()).hexdigest() for name in [
                  'dsp-evolution/src/dsd_modulators_stereo_sse2.hpp',
                  'dsp-evolution/src/advanced_candidates_v1.hpp',
                  'dsp-evolution/src/dsd_multistage32.hpp']}}
    out=ROOT/args.output; out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))
    return 0 if passed else 1

if __name__=='__main__':
    raise SystemExit(main())
