#!/usr/bin/env python3
"""
One-shot build toward export/final.mp4.

Default order:
  1) Optional: TTS master.wav (--with-tts)
  2) Optional: Pollinations/OpenAI images (--with-images)
  3) Phase E: if REPLICATE_API_TOKEN is set (or loaded from .env), run Replicate SadTalker per shot;
     if every shot already has driven.mp4, skip unless --force-phase-e
  4) render_final_video.py

Loads environment from ROOT/.env and ROOT/.env.local if present (KEY=VALUE lines, no export keyword).
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path


def load_dotenv_files(root: Path) -> None:
    for name in (".env.local", ".env"):
        p = root / name
        if not p.is_file():
            continue
        for raw in p.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("export "):
                line = line[len("export ") :].strip()
            if "=" not in line:
                continue
            k, v = line.split("=", 1)
            k, v = k.strip(), v.strip().strip('"').strip("'")
            if k and k not in os.environ:
                os.environ[k] = v


def run_py(root: Path, script: str, extra: list[str] | None = None) -> None:
    cmd = [sys.executable, str(root / "tools" / script)]
    if extra:
        cmd.extend(extra)
    print("\n==>", " ".join(cmd), flush=True)
    subprocess.run(cmd, cwd=str(root), check=True)


def all_driven_exist(root: Path, edl_path: Path) -> bool:
    import json

    edl = json.loads(edl_path.read_text(encoding="utf-8"))
    segs = edl.get("segments") or []
    for seg in segs:
        sid = str((seg or {}).get("shot_id") or "")
        if not sid:
            return False
        p = root / "visuals" / "scenes" / sid / "driven.mp4"
        if not p.is_file():
            return False
    return bool(segs)


def main() -> int:
    ap = argparse.ArgumentParser(description="Build export/final.mp4 (orchestrator)")
    ap.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    ap.add_argument("--with-tts", action="store_true", help="Run generate_master_audio.py first")
    ap.add_argument("--with-images", action="store_true", help="Run generate_shot_images.py first")
    ap.add_argument("--no-phase-e", action="store_true", help="Skip Replicate / driven.mp4 step")
    ap.add_argument(
        "--force-phase-e",
        action="store_true",
        help="Re-run Phase E even if driven.mp4 already exists for all shots",
    )
    args = ap.parse_args()
    root: Path = args.root
    load_dotenv_files(root)

    edl_path = root / "timeline" / "edit.edl.json"

    if args.with_tts:
        run_py(root, "generate_master_audio.py")

    if args.with_images:
        run_py(root, "generate_shot_images.py")

    if not args.no_phase_e:
        token = (os.environ.get("REPLICATE_API_TOKEN") or "").strip()
        if edl_path.is_file() and all_driven_exist(root, edl_path) and not args.force_phase_e:
            print("\n[Phase E] All driven.mp4 present; skip (use --force-phase-e to regenerate).", flush=True)
        elif token:
            run_py(root, "run_phase_e_cloud.py")
        else:
            print(
                "\n[Phase E] Skipped: REPLICATE_API_TOKEN not set.\n"
                "  Add it to your environment, or create `.env` in the project root with:\n"
                "    REPLICATE_API_TOKEN=r8_...\n"
                "  Then re-run: python tools/build_final.py\n"
                "  Continuing with static selected.png (no mouth sync).",
                flush=True,
            )

    run_py(root, "render_final_video.py")

    out = root / "export" / "final.mp4"
    print(f"\nDone. Output: {out}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
