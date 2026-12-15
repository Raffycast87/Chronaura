#!/usr/bin/env python3
"""Prepare anonymized DoP asset manifests for a separate ABX playback controller.

The listener-facing manifest contains only anonymous asset IDs and trial order.
The source mapping and correct X answers are written to a separate key file.
This tool does not play audio or switch ALSA streams.
"""
from __future__ import annotations
import argparse
import csv
import json
import secrets
import shutil
import sys
import uuid
from pathlib import Path


def parse_candidate(value: str) -> tuple[str, Path]:
    if "=" not in value:
        raise argparse.ArgumentTypeError("candidate must be PROFILE_ID=directory")
    key, path = value.split("=", 1)
    if not key.strip() or not path.strip():
        raise argparse.ArgumentTypeError("candidate must be PROFILE_ID=directory")
    return key.strip(), Path(path).expanduser().resolve()


def validate_dop_asset(path: Path) -> None:
    data = path.read_bytes()
    if not data or len(data) % 8:
        raise ValueError(f"{path}: DoP256 stereo stream must be non-empty and aligned to 8-byte frames")
    frames = len(data) // 8
    for i in range(frames):
        marker = 0x05 if i % 2 == 0 else 0xFA
        off = i * 8
        if data[off + 3] != marker or data[off + 7] != marker:
            raise ValueError(f"{path}: invalid DoP marker at frame {i}")
        if data[off] != 0 or data[off + 4] != 0:
            raise ValueError(f"{path}: invalid DoP S32 padding at frame {i}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--reference-dir", required=True, type=Path,
                    help="directory of pre-rendered reference DoP assets")
    ap.add_argument("--candidate", required=True, action="append", type=parse_candidate,
                    help="repeat for each PROFILE_ID=directory")
    ap.add_argument("--output-dir", required=True, type=Path)
    ap.add_argument("--key-out", required=True, type=Path,
                    help="separate private path for the sealed identity/answer key")
    ap.add_argument("--trials", type=int, default=24)
    ap.add_argument("--seed", type=int, default=None,
                    help="TEST ONLY; omit for cryptographic randomization")
    args = ap.parse_args()
    if args.trials < 1 or args.trials > 200:
        ap.error("trials must be in 1..200")
    refdir = args.reference_dir.resolve()
    outdir = args.output_dir.resolve()
    keyout = args.key_out.resolve()
    if not refdir.is_dir(): ap.error(f"reference directory not found: {refdir}")
    if outdir.exists() and any(outdir.iterdir()): ap.error("output directory must be empty or absent")
    if outdir == keyout.parent or outdir in keyout.parents:
        ap.error("key file must be outside the listener-facing output directory")
    if keyout.exists(): ap.error(f"key file already exists: {keyout}")
    ids = [k for k, _ in args.candidate]
    if len(ids) != len(set(ids)): ap.error("duplicate candidate profile ID")
    if len(ids) != 4: ap.error("for the planned family test, provide exactly four candidate profiles")
    refs = {p.name: p for p in refdir.iterdir() if p.is_file()}
    if not refs: ap.error("reference directory is empty")
    try:
        for p in refs.values(): validate_dop_asset(p)
    except ValueError as e:
        ap.error(str(e))
    expected = set(refs)
    for profile, directory in args.candidate:
        if not directory.is_dir(): ap.error(f"candidate directory not found: {directory}")
        names = {p.name for p in directory.iterdir() if p.is_file()}
        if names != expected:
            missing, extra = sorted(expected - names), sorted(names - expected)
            ap.error(f"{profile}: asset names differ; missing={missing}, extra={extra}")
        try:
            for p in directory.iterdir():
                if p.is_file(): validate_dop_asset(p)
        except ValueError as e:
            ap.error(str(e))
    outdir.mkdir(parents=True, exist_ok=True)
    assets_dir = outdir / "assets"
    assets_dir.mkdir()
    rng = secrets.SystemRandom() if args.seed is None else __import__("random").Random(args.seed)
    manifest = {"schema":"chronaura-abx-manifest-1", "trials_per_comparison":args.trials,
                "assets_directory":"assets", "transport":"DoP256", "alsa_format":"S32_LE",
                "sample_rate_hz":705600, "channels":2, "bytes_per_frame":8, "comparisons":[]}
    answer_key = {"schema":"chronaura-abx-key-1", "randomization":"cryptographic" if args.seed is None else "test-seed",
                  "seed_used":args.seed, "comparisons":[]}
    responses_path = outdir / "responses.csv"
    trial_rows = []
    for profile, canddir in args.candidate:
        comparison_id = uuid.uuid4().hex[:10]
        a_is_reference = bool(rng.randrange(2))
        if a_is_reference:
            a_source, b_source = "reference", profile
        else:
            a_source, b_source = profile, "reference"
        anon = {}
        for label, source in (("A", a_source), ("B", b_source)):
            anon[label] = {}
            source_dir = refdir if source == "reference" else canddir
            for original_name in sorted(expected):
                asset_id = uuid.uuid4().hex
                suffix = Path(original_name).suffix or ".dop"
                anonymous_name = f"{asset_id}{suffix}"
                shutil.copyfile(source_dir / original_name, assets_dir / anonymous_name)
                anon[label][original_name] = anonymous_name
        comparison = {"comparison_id":comparison_id, "trials":[]}
        key_comparison = {"comparison_id":comparison_id, "candidate_profile":profile,
                          "A_source":a_source, "B_source":b_source, "trials":[]}
        clips = sorted(expected)
        for trial_number in range(1, args.trials + 1):
            clip = clips[rng.randrange(len(clips))]
            x_is = "A" if rng.randrange(2) == 0 else "B"
            trial_id = uuid.uuid4().hex[:12]
            trial = {"trial_id":trial_id, "clip_id":uuid.uuid4().hex[:8],
                     "asset_A":f"assets/{anon['A'][clip]}",
                     "asset_B":f"assets/{anon['B'][clip]}",
                     "asset_X":f"assets/{anon[x_is][clip]}"}
            comparison["trials"].append(trial)
            key_comparison["trials"].append({"trial_id":trial_id, "clip_file":clip,
                                             "X_is":x_is, "correct_answer":x_is})
            trial_rows.append([comparison_id, trial_id, "", "", ""])
        manifest["comparisons"].append(comparison)
        answer_key["comparisons"].append(key_comparison)
    outdir.joinpath("blind_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    keyout.parent.mkdir(parents=True, exist_ok=True)
    keyout.write_text(json.dumps(answer_key, indent=2), encoding="utf-8")
    try: keyout.chmod(0o600)
    except OSError: pass
    with responses_path.open("w", newline="", encoding="utf-8") as f:
        w=csv.writer(f); w.writerow(["comparison_id","trial_id","answer_A_or_B","confidence_1_to_5","notes"]); w.writerows(trial_rows)
    print(f"PASS: {len(ids)} blinded comparisons, {args.trials} trials each, {len(trial_rows)} total trials")
    print(f"Listener/operator manifest: {outdir / 'blind_manifest.json'}")
    print(f"Response sheet: {responses_path}")
    print(f"SEALED KEY (keep separate): {keyout}")
    print("Note: playback/switching is not implemented by this preparer; the ABX player must consume the manifest without exposing the sealed key.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
