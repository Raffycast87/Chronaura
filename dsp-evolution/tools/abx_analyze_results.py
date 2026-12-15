#!/usr/bin/env python3
"""Analyze ChronAura ABX responses against the separately held answer key."""
from __future__ import annotations
import argparse, csv, json, math, sys
from collections import defaultdict
from pathlib import Path


def binom_upper(n: int, k: int) -> float:
    return sum(math.comb(n, i) for i in range(k, n + 1)) / (2 ** n)


def holm_adjust(items: list[tuple[str, float]]) -> dict[str, float]:
    ordered=sorted(items, key=lambda x:x[1])
    m=len(ordered); running=0.0; result={}
    for i,(name,p) in enumerate(ordered):
        adjusted=min(1.0,(m-i)*p)
        running=max(running,adjusted)
        result[name]=running
    return result


def main() -> int:
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--responses',required=True,type=Path)
    ap.add_argument('--key',required=True,type=Path,help='private key generated separately by abx_prepare_session.py')
    ap.add_argument('--alpha',type=float,default=0.05)
    args=ap.parse_args()
    key=json.loads(args.key.read_text(encoding='utf-8'))
    expected={}
    for comp in key.get('comparisons',[]):
        cid=comp['comparison_id']
        expected[cid]={t['trial_id']:t['correct_answer'] for t in comp['trials']}
    answers=defaultdict(dict)
    with args.responses.open(newline='',encoding='utf-8') as f:
        for row in csv.DictReader(f):
            cid=row.get('comparison_id',''); tid=row.get('trial_id','')
            ans=row.get('answer_A_or_B','').strip().upper()
            if cid not in expected or tid not in expected[cid]:
                raise SystemExit(f'FAIL: unknown comparison/trial {cid}/{tid}')
            if ans not in ('A','B'):
                raise SystemExit(f'FAIL: missing or invalid answer for trial {tid}')
            if tid in answers[cid]: raise SystemExit(f'FAIL: duplicate response for trial {tid}')
            answers[cid][tid]=ans
    results=[]
    for comp in key['comparisons']:
        cid=comp['comparison_id']; key_trials=expected[cid]
        if set(answers[cid]) != set(key_trials):
            missing=sorted(set(key_trials)-set(answers[cid]))
            raise SystemExit(f'FAIL: {cid} incomplete; missing {len(missing)} responses')
        n=len(key_trials); correct=sum(answers[cid][tid]==target for tid,target in key_trials.items())
        p=binom_upper(n,correct)
        results.append((cid,p,correct,n,comp['candidate_profile']))
    adjusted=holm_adjust([(cid,p) for cid,p,_,_,_ in results])
    print('ChronAura ABX — one-sided exact binomial test + Holm correction')
    print(f'Family alpha={args.alpha:.4f}; all trials complete.')
    print(f"{'Candidate':22s} {'Correct':>9s} {'p raw':>12s} {'p Holm':>12s} {'Decision':>12s}")
    for cid,p,k,n,candidate in results:
        ph=adjusted[cid]
        print(f'{candidate:22s} {k:2d}/{n:<6d} {p:12.6f} {ph:12.6f} {"detectable" if ph<args.alpha else "not detected":>12s}')
    print('“Not detected” is not proof of equivalence; detection is not preference.')
    return 0

if __name__=='__main__': raise SystemExit(main())
