#!/usr/bin/env python3
"""Capture the local ChronAura Hardware Target profile on the physical target."""
from __future__ import annotations
import argparse, json
from component_policy import capture_hardware_target, save_target


def main():
    ap=argparse.ArgumentParser(description="Capture ChronAura Hardware Target on the target machine")
    ap.add_argument("--label", default="ASUS VM42")
    ap.add_argument("--output", required=True)
    args=ap.parse_args()
    profile=capture_hardware_target(args.label)
    save_target(profile,args.output)
    print(json.dumps({"saved":args.output,"fingerprint":profile["fingerprint"],
                      "cpu":profile["cpu"],"memory_total_bytes":profile["memory_total_bytes"],
                      "audio":profile["audio"],"qualification":"not-yet-qualified"},indent=2))

if __name__=="__main__": main()
