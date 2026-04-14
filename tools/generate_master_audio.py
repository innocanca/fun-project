#!/usr/bin/env python3
"""
Generate audio/master.wav from script/script.yaml shot dialogues (concatenated in order).

Uses Microsoft Edge TTS (edge-tts); no API key. Requires network.

If ffmpeg is on PATH, re-encodes to PCM WAV. Otherwise writes audio/master.mp3 only.

After regenerating audio, update timeline/edit.edl.json segment times to match the new waveform.
"""

from __future__ import annotations

import argparse
import asyncio
import shutil
import subprocess
import sys
from pathlib import Path

import yaml

try:
    import edge_tts
except ImportError:
    print("Missing edge-tts. Install: pip install -r requirements.txt", file=sys.stderr)
    raise SystemExit(2) from None


def load_script(path: Path) -> list[str]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    shots = data.get("shots") or []
    lines: list[str] = []
    for sh in shots:
        if not isinstance(sh, dict):
            continue
        d = (sh.get("dialogue") or "").strip()
        if d:
            lines.append(d)
    if not lines:
        raise SystemExit(f"No dialogue lines found in {path}")
    return lines


def join_dialogues(lines: list[str], sep: str) -> str:
    return sep.join(lines)


async def synthesize_to_mp3(text: str, voice: str, out_mp3: Path) -> None:
    out_mp3.parent.mkdir(parents=True, exist_ok=True)
    comm = edge_tts.Communicate(text, voice)
    await comm.save(str(out_mp3))


def try_ffmpeg_mp3_to_wav(mp3: Path, wav: Path) -> bool:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return False
    wav.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg,
        "-y",
        "-i",
        str(mp3),
        "-acodec",
        "pcm_s16le",
        "-ar",
        "44100",
        "-ac",
        "2",
        str(wav),
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    return True


def main() -> int:
    ap = argparse.ArgumentParser(description="TTS master audio from script.yaml")
    ap.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parents[1],
        help="Project root",
    )
    ap.add_argument(
        "--script",
        type=Path,
        default=None,
        help="Override script path (default: ROOT/script/script.yaml)",
    )
    ap.add_argument(
        "--voice",
        default="zh-CN-XiaoxiaoNeural",
        help="edge-tts voice name (see: edge-tts --list-voices)",
    )
    ap.add_argument(
        "--sep",
        default="",
        help="Separator between shot dialogues (default: empty, sentences run together)",
    )
    ap.add_argument(
        "--out-wav",
        type=Path,
        default=None,
        help="Output WAV path (default: ROOT/audio/master.wav)",
    )
    ap.add_argument(
        "--keep-mp3",
        action="store_true",
        help="Keep intermediate master.mp3 next to WAV",
    )
    args = ap.parse_args()
    root: Path = args.root
    script_path = args.script or (root / "script" / "script.yaml")
    out_wav = args.out_wav or (root / "audio" / "master.wav")

    lines = load_script(script_path)
    text = join_dialogues(lines, args.sep)
    tmp_mp3 = root / "audio" / ".master_tmp.mp3"

    print(f"Voice: {args.voice}")
    print(f"Chars: {len(text)}")
    asyncio.run(synthesize_to_mp3(text, args.voice, tmp_mp3))
    print(f"Wrote: {tmp_mp3}")

    if try_ffmpeg_mp3_to_wav(tmp_mp3, out_wav):
        print(f"Wrote: {out_wav}")
        if not args.keep_mp3:
            tmp_mp3.unlink(missing_ok=True)
    else:
        fallback = root / "audio" / "master.mp3"
        tmp_mp3.replace(fallback)
        print(
            "ffmpeg not found: saved audio/master.mp3 instead of WAV.\n"
            "Install ffmpeg, then run:\n"
            f"  ffmpeg -y -i {fallback} -acodec pcm_s16le -ar 44100 -ac 2 {out_wav}",
            file=sys.stderr,
        )
        return 0

    print(
        "\nNext: measure real durations and update timeline/edit.edl.json "
        "(or re-run forced alignment against this master).",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
