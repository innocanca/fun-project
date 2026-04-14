#!/usr/bin/env python3
"""
Lightweight pipeline validator for fun-project.
Checks bible, shotlist, EDL segment coverage, and per-shot visual artifacts.

Usage:
  python tools/validate_pipeline.py [--root DIR]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

try:
    import yaml
except ImportError:
    print("Missing PyYAML. Install: pip install -r requirements.txt", file=sys.stderr)
    sys.exit(2)


def load_yaml(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    if not isinstance(data, dict):
        raise ValueError(f"{path} must parse to a mapping")
    return data


def err(msg: str) -> None:
    print(f"[FAIL] {msg}", file=sys.stderr)


def warn(msg: str) -> None:
    print(f"[WARN] {msg}", file=sys.stderr)


def ok(msg: str) -> None:
    print(f"[OK]   {msg}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    args = ap.parse_args()
    root: Path = args.root

    failed = False

    bible = root / "bible" / "character.yaml"
    script_path = root / "script" / "script.yaml"
    edl_path = root / "timeline" / "edit.edl.json"
    master_png = root / "bible" / "reference" / "master.png"
    master_wav = root / "audio" / "master.wav"

    if not bible.is_file():
        err(f"Missing {bible}")
        return 1

    try:
        ch = load_yaml(bible)
    except Exception as e:
        err(f"Invalid YAML {bible}: {e}")
        return 1

    if ch.get("sync_level") != "weak":
        warn("character.yaml: sync_level is not 'weak' (expected for this template)")

    if not ch.get("identity_tokens") or not ch.get("style_tokens"):
        err("character.yaml: identity_tokens and style_tokens are required")
        failed = True
    else:
        ok("character.yaml: identity/style tokens present")

    if not master_png.is_file():
        warn(f"Gate A: master image not found at {master_png} (place approved master.png)")
    else:
        ok(f"master.png present: {master_png}")

    if not script_path.is_file():
        err(f"Missing {script_path}")
        return 1

    try:
        sc = load_yaml(script_path)
    except Exception as e:
        err(f"Invalid YAML {script_path}: {e}")
        return 1

    shots = sc.get("shots")
    if not isinstance(shots, list) or not shots:
        err("script.yaml: shots must be a non-empty list")
        return 1

    shot_ids = []
    for i, sh in enumerate(shots):
        if not isinstance(sh, dict):
            err(f"shots[{i}] must be a mapping")
            failed = True
            continue
        sid = sh.get("id")
        if not sid:
            err(f"shots[{i}]: missing id")
            failed = True
        else:
            shot_ids.append(str(sid))
        for key in ("dialogue", "visual_brief"):
            if not sh.get(key):
                err(f"{sid or i}: missing {key}")
                failed = True
        mp = sh.get("motion_plan")
        if mp and mp not in ("jaw_only", "head_micro", "static"):
            warn(f"{sid}: motion_plan '{mp}' should be jaw_only|head_micro|static")

    if not failed:
        ok(f"script.yaml: {len(shot_ids)} shots defined")

    if not edl_path.is_file():
        err(f"Missing {edl_path}")
        return 1

    try:
        edl = json.loads(edl_path.read_text(encoding="utf-8"))
    except Exception as e:
        err(f"Invalid JSON {edl_path}: {e}")
        return 1

    if edl.get("schema") != "fun-project.edl.v1":
        warn(f"edit.edl.json: unexpected schema {edl.get('schema')!r}")

    ar_script = sc.get("audio_revision")
    ar_edl = edl.get("audio_revision")
    if ar_script is not None and ar_edl is not None and ar_script != ar_edl:
        warn(f"audio_revision mismatch: script={ar_script} edl={ar_edl}")

    segs = edl.get("segments")
    if not isinstance(segs, list) or not segs:
        err("edit.edl.json: segments must be a non-empty list")
        failed = True
    else:
        edl_shots = [str(s.get("shot_id")) for s in segs if isinstance(s, dict)]
        missing_in_edl = set(shot_ids) - set(edl_shots)
        extra_in_edl = set(edl_shots) - set(shot_ids)
        if missing_in_edl:
            err(f"EDL missing shot_ids vs script: {sorted(missing_in_edl)}")
            failed = True
        if extra_in_edl:
            warn(f"EDL has shot_ids not in script: {sorted(extra_in_edl)}")
        last_end = None
        for j, seg in enumerate(segs):
            if not isinstance(seg, dict):
                err(f"segments[{j}] must be mapping")
                failed = True
                continue
            ts, te = seg.get("t_start"), seg.get("t_end")
            if ts is None or te is None:
                err(f"segment {seg.get('shot_id')}: t_start/t_end required")
                failed = True
                continue
            if float(te) <= float(ts):
                err(f"segment {seg.get('shot_id')}: t_end must be > t_start")
                failed = True
            if last_end is not None and float(ts) < float(last_end) - 1e-6:
                warn(
                    f"segment {seg.get('shot_id')}: t_start before previous t_end "
                    "(overlap/gap policy?)"
                )
            last_end = float(te)
        if not failed:
            ok("edit.edl.json: segments cover script shot ids with valid times")

    if not master_wav.is_file():
        warn(f"Gate C: master audio not found at {master_wav}")
    else:
        ok(f"master.wav present: {master_wav}")

    for sid in shot_ids:
        scene = root / "visuals" / "scenes" / sid
        sel = scene / "selected.png"
        pr = scene / "prompt.json"
        if not pr.is_file():
            err(f"{sid}: missing {pr}")
            failed = True
        else:
            try:
                json.loads(pr.read_text(encoding="utf-8"))
            except Exception as e:
                err(f"{sid}: invalid prompt.json: {e}")
                failed = True
        if not sel.is_file():
            warn(f"{sid}: selected.png not found (Gate D incomplete): {sel}")

    if failed:
        print("\nValidation finished with errors.", file=sys.stderr)
        return 1

    print("\nValidation passed (warnings may still apply).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
