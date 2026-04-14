#!/usr/bin/env python3
"""
Generate visuals/scenes/<shot_id>/selected.png for each shot in script/script.yaml.

Default provider: Pollinations (no API key; needs network). Some networks block it; use
User-Agent like a normal browser. For higher quality / stability, use --provider openai
and set OPENAI_API_KEY (pip install openai).

Prompt = style_tokens + identity_tokens + visual_brief（中文拼接，「避免」+ negative_prompt；过长会截断）。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import yaml

try:
    from openai import OpenAI
except ImportError:
    OpenAI = None  # type: ignore[misc, assignment]


def load_yaml(path: Path) -> dict:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path} must be a mapping")
    return data


def _one_line(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip())


def build_prompt(bible: dict, visual_brief: str, max_len: int = 800) -> str:
    style = _one_line(str(bible.get("style_tokens") or ""))
    ident = _one_line(str(bible.get("identity_tokens") or ""))
    neg = _one_line(str(bible.get("negative_prompt") or ""))
    brief = _one_line(visual_brief)
    parts = [p for p in (style, ident, brief) if p]
    # 中文 prompt：用顿号/逗号串联，负面用「避免」
    core = "，".join(parts)
    if neg:
        core = f"{core}。避免：{neg}"
    if len(core) > max_len:
        core = core[: max_len - 1] + "…"
    return core


def read_seed_from_prompt_json(scene_dir: Path, fallback: int) -> int:
    p = scene_dir / "prompt.json"
    if not p.is_file():
        return fallback
    try:
        j = json.loads(p.read_text(encoding="utf-8"))
        s = j.get("seed")
        if isinstance(s, int):
            return s
    except (json.JSONDecodeError, OSError):
        pass
    return fallback


def download_pollinations(
    prompt: str,
    out: Path,
    width: int,
    height: int,
    seed: int,
    model: str | None,
    timeout: int,
) -> None:
    q = urllib.parse.quote(prompt, safe="")
    url = f"https://image.pollinations.ai/prompt/{q}?width={width}&height={height}&nologo=true&seed={seed}"
    if model:
        url += f"&model={urllib.parse.quote(model)}"

    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (compatible; fun-project/1.0; +https://github.com/)",
        },
        method="GET",
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = resp.read()
    if len(data) < 2000:
        raise RuntimeError(f"Unexpected small response ({len(data)} bytes); not a valid image?")
    out.write_bytes(data)


def download_openai_dalle3(prompt: str, out: Path, size: str) -> None:
    if OpenAI is None:
        print("Install openai: pip install openai", file=sys.stderr)
        raise SystemExit(2)
    client = OpenAI()
    res = client.images.generate(
        model="dall-e-3",
        prompt=prompt[:4000],
        size=size,
        quality="standard",
        n=1,
    )
    url = res.data[0].url
    if not url:
        raise RuntimeError("OpenAI returned no image URL")
    req = urllib.request.Request(url, headers={"User-Agent": "fun-project/1.0"})
    with urllib.request.urlopen(req, timeout=120) as resp:
        data = resp.read()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(data)


def main() -> int:
    ap = argparse.ArgumentParser(description="Generate selected.png per shot")
    ap.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    ap.add_argument(
        "--provider",
        choices=("pollinations", "openai"),
        default="pollinations",
    )
    ap.add_argument("--width", type=int, default=1080)
    ap.add_argument("--height", type=int, default=1920)
    ap.add_argument(
        "--pollinations-model",
        default="",
        help="Optional model query param (e.g. flux). Leave empty for default.",
    )
    ap.add_argument(
        "--openai-size",
        default="1024x1792",
        help="DALL-E 3 size: 1024x1024 | 1024x1792 | 1792x1024",
    )
    ap.add_argument("--sleep", type=float, default=2.0, help="Seconds between Pollinations requests")
    ap.add_argument("--timeout", type=int, default=180)
    ap.add_argument("--dry-run", action="store_true", help="Print prompts only")
    args = ap.parse_args()
    root: Path = args.root

    bible = load_yaml(root / "bible" / "character.yaml")
    script = load_yaml(root / "script" / "script.yaml")
    shots = script.get("shots") or []
    if not isinstance(shots, list) or not shots:
        print("No shots in script.yaml", file=sys.stderr)
        return 1

    for i, sh in enumerate(shots):
        if not isinstance(sh, dict):
            continue
        sid = str(sh.get("id") or "").strip()
        if not sid:
            print(f"shots[{i}]: missing id", file=sys.stderr)
            return 1
        brief = str(sh.get("visual_brief") or "").strip()
        if not brief:
            print(f"{sid}: missing visual_brief", file=sys.stderr)
            return 1
        prompt = build_prompt(bible, brief)
        scene = root / "visuals" / "scenes" / sid
        out = scene / "selected.png"
        seed = read_seed_from_prompt_json(scene, 424242 + i)

        print(f"\n[{sid}] seed={seed}")
        print(prompt[:200] + ("…" if len(prompt) > 200 else ""))

        if args.dry_run:
            continue

        try:
            if args.provider == "pollinations":
                download_pollinations(
                    prompt,
                    out,
                    args.width,
                    args.height,
                    seed,
                    args.pollinations_model or None,
                    args.timeout,
                )
            else:
                download_openai_dalle3(prompt, out, args.openai_size)
        except urllib.error.HTTPError as e:
            print(f"HTTP {e.code}: {e.reason}", file=sys.stderr)
            return 1
        except Exception as e:
            print(f"{sid}: {e}", file=sys.stderr)
            return 1

        print(f"Wrote: {out}")
        if args.provider == "pollinations" and args.sleep > 0:
            time.sleep(args.sleep)

    if args.dry_run:
        print("\nDry run only; no files written.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
