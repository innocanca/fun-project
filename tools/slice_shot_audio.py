#!/usr/bin/env python3
"""
Slice audio/master.wav (or EDL master_audio) into per-shot WAV files:
  visuals/scenes/<shot_id>/segment.wav
Durations follow timeline/edit.edl.json segments (t_start, t_end).
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path


def which_or_die(name: str) -> str:
    p = shutil.which(name)
    if not p:
        print(f"Missing `{name}` on PATH.", file=sys.stderr)
        raise SystemExit(1)
    return p


def run_ffmpeg(ffmpeg: list[str]) -> None:
    p = subprocess.run(ffmpeg, capture_output=True, text=True)
    if p.returncode != 0:
        print(p.stderr, file=sys.stderr)
        raise SystemExit(p.returncode)


def main() -> int:
    ap = argparse.ArgumentParser(description="Slice master audio per EDL shot")
    ap.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    ap.add_argument("--edl", type=Path, default=None)
    args = ap.parse_args()
    root = args.root
    edl_path = args.edl or (root / "timeline" / "edit.edl.json")
    edl = json.loads(edl_path.read_text(encoding="utf-8"))
    segs = sorted(edl.get("segments") or [], key=lambda s: float(s.get("t_start", 0.0)))
    master_rel = edl.get("master_audio") or "audio/master.wav"
    master = root / master_rel if not Path(master_rel).is_absolute() else Path(master_rel)
    if not master.is_file():
        print(f"Master audio not found: {master}", file=sys.stderr)
        return 1

    ffmpeg = which_or_die("ffmpeg")

    for seg in segs:
        sid = str(seg.get("shot_id") or "")
        if not sid:
            print("segment missing shot_id", file=sys.stderr)
            return 1
        t0 = float(seg["t_start"])
        t1 = float(seg["t_end"])
        dur = max(t1 - t0, 0.01)
        out = root / "visuals" / "scenes" / sid / "segment.wav"
        out.parent.mkdir(parents=True, exist_ok=True)
        cmd = [
            ffmpeg,
            "-y",
            "-ss",
            f"{t0:.6f}",
            "-i",
            str(master),
            "-t",
            f"{dur:.6f}",
            "-acodec",
            "pcm_s16le",
            "-ar",
            "44100",
            "-ac",
            "2",
            str(out),
        ]
        run_ffmpeg(cmd)
        print(f"Wrote: {out}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
