#!/usr/bin/env python3
"""
Assemble export/final.mp4 from timeline/edit.edl.json + per-shot selected.png + audio/master.wav.

Requires ffmpeg and ffprobe on PATH.

If selected.png is missing for a shot, use --allow-placeholders to fill that segment with a solid color
slide (for pipeline smoke tests).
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
        print(f"Missing `{name}` on PATH. Install ffmpeg.", file=sys.stderr)
        raise SystemExit(1)
    return p


def ffprobe_duration(ffprobe: str, media: Path) -> float:
    r = subprocess.run(
        [
            ffprobe,
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(media),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    return float(r.stdout.strip())


def run(cmd: list[str]) -> None:
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        print("Command failed:", " ".join(cmd), file=sys.stderr)
        print(p.stderr, file=sys.stderr)
        raise SystemExit(p.returncode)


def main() -> int:
    ap = argparse.ArgumentParser(description="Render final.mp4 from EDL + images + master.wav")
    ap.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    ap.add_argument("--edl", type=Path, default=None)
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--width", type=int, default=1080)
    ap.add_argument("--height", type=int, default=1920)
    ap.add_argument("--fps", type=int, default=None, help="Override EDL fps")
    ap.add_argument(
        "--allow-placeholders",
        action="store_true",
        help="Use solid-color clip when selected.png is missing",
    )
    ap.add_argument("--keep-temp", action="store_true", help="Keep export/.build segments")
    args = ap.parse_args()

    root: Path = args.root
    edl_path = args.edl or (root / "timeline" / "edit.edl.json")
    out_path = args.out or (root / "export" / "final.mp4")

    ffmpeg = which_or_die("ffmpeg")
    ffprobe = which_or_die("ffprobe")

    edl = json.loads(edl_path.read_text(encoding="utf-8"))
    segs = edl.get("segments") or []
    if not isinstance(segs, list) or not segs:
        print("EDL has no segments", file=sys.stderr)
        return 1

    segs = sorted(segs, key=lambda s: float(s.get("t_start", 0.0)))
    fps = int(args.fps or edl.get("fps") or 30)
    w, h = args.width, args.height

    master_rel = edl.get("master_audio") or "audio/master.wav"
    master = (root / master_rel).resolve() if not Path(master_rel).is_absolute() else Path(master_rel)
    if not master.is_file():
        print(f"Master audio not found: {master}", file=sys.stderr)
        return 1

    build = root / "export" / ".build"
    build.mkdir(parents=True, exist_ok=True)
    for old in build.glob("part_*.mp4"):
        old.unlink(missing_ok=True)

    parts: list[Path] = []
    vf_scale_pad = (
        f"scale={w}:{h}:force_original_aspect_ratio=decrease,"
        f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,"
        f"format=yuv420p"
    )

    for i, seg in enumerate(segs):
        shot_id = str(seg.get("shot_id") or "")
        if not shot_id:
            print(f"segments[{i}]: missing shot_id", file=sys.stderr)
            return 1
        t0 = float(seg["t_start"])
        t1 = float(seg["t_end"])
        dur = max(t1 - t0, 1.0 / fps)
        out_part = build / f"part_{i:03d}.mp4"

        scene = root / "visuals" / "scenes" / shot_id
        driven = scene / "driven.mp4"
        img = scene / "selected.png"

        if driven.is_file():
            ld = ffprobe_duration(ffprobe, driven)
            vf_use = vf_scale_pad
            if ld + 0.08 < dur:
                pad_d = dur - ld
                vf_use = f"{vf_scale_pad},tpad=stop_mode=clone:stop_duration={pad_d:.6f}"
            cmd = [
                ffmpeg,
                "-y",
                "-i",
                str(driven),
                "-an",
                "-vf",
                vf_use,
                "-t",
                f"{dur:.6f}",
                "-r",
                str(fps),
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                str(out_part),
            ]
        elif img.is_file():
            cmd = [
                ffmpeg,
                "-y",
                "-loop",
                "1",
                "-i",
                str(img),
                "-vf",
                vf_scale_pad,
                "-t",
                f"{dur:.6f}",
                "-r",
                str(fps),
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                str(out_part),
            ]
        else:
            if not args.allow_placeholders:
                print(
                    f"Missing video/image for {shot_id}: {driven} / {img}\n"
                    f"Add driven.mp4 (Phase E) or selected.png, or pass --allow-placeholders.",
                    file=sys.stderr,
                )
                return 1
            cmd = [
                ffmpeg,
                "-y",
                "-f",
                "lavfi",
                "-i",
                f"color=c=0x2a2a2a:s={w}x{h}:d={dur:.6f}",
                "-vf",
                "format=yuv420p",
                "-r",
                str(fps),
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                str(out_part),
            ]
        run(cmd)
        parts.append(out_part)

    concat_txt = build / "concat.txt"
    concat_txt.write_text(
        "\n".join(f"file '{p.as_posix()}'" for p in parts) + "\n",
        encoding="utf-8",
    )
    concat_out = build / "video_only.mp4"
    run(
        [
            ffmpeg,
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(concat_txt),
            "-c",
            "copy",
            str(concat_out),
        ]
    )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    run(
        [
            ffmpeg,
            "-y",
            "-i",
            str(concat_out),
            "-i",
            str(master),
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-shortest",
            str(out_path),
        ]
    )

    v_dur = ffprobe_duration(ffprobe, concat_out)
    a_dur = ffprobe_duration(ffprobe, master)
    if abs(v_dur - a_dur) > 0.15:
        print(
            f"\n[WARN] Video length ({v_dur:.2f}s) and audio ({a_dur:.2f}s) differ. "
            f"Output used -shortest (min). Update timeline/edit.edl.json to match master.wav.",
        )

    if not args.keep_temp:
        for p in parts + [concat_txt, concat_out]:
            try:
                p.unlink(missing_ok=True)
            except OSError:
                pass

    print(f"Wrote: {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
