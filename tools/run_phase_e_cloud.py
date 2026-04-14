#!/usr/bin/env python3
"""
Phase E (cloud): per-shot selected.png + segment.wav -> driven.mp4 via Replicate.

Modes (bible/phase_e.yaml -> replicate_mode):
  - sadtalker: cjwbw/sadtalker style inputs (source_image, driven_audio)
  - seedance20: ByteDance Seedance 2.0 (bytedance/seedance-2.0), multimodal [Image1]/[Audio1] prompts

Prerequisites:
  - REPLICATE_API_TOKEN (env or .env)
  - pip install replicate PyYAML
  - ffmpeg (slicing)

Outputs:
  visuals/scenes/<shot_id>/segment.wav
  visuals/scenes/<shot_id>/driven.mp4
"""

from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

import yaml


def which_or_die(name: str) -> str:
    p = shutil.which(name)
    if not p:
        print(f"Missing `{name}` on PATH.", file=sys.stderr)
        raise SystemExit(1)
    return p


def run_ffmpeg(cmd: list[str]) -> None:
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        print(p.stderr, file=sys.stderr)
        raise SystemExit(p.returncode)


def load_yaml(path: Path) -> dict:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path} must be a mapping")
    return data


def load_dialogues(root: Path) -> dict[str, str]:
    sc = load_yaml(root / "script" / "script.yaml")
    out: dict[str, str] = {}
    for sh in sc.get("shots") or []:
        if not isinstance(sh, dict):
            continue
        sid = str(sh.get("id") or "").strip()
        if sid:
            out[sid] = str(sh.get("dialogue") or "").strip()
    return out


def slice_all(root: Path, edl_path: Path) -> None:
    ffmpeg = which_or_die("ffmpeg")
    edl = json.loads(edl_path.read_text(encoding="utf-8"))
    segs = sorted(edl.get("segments") or [], key=lambda s: float(s.get("t_start", 0.0)))
    master_rel = edl.get("master_audio") or "audio/master.wav"
    master = root / master_rel if not Path(master_rel).is_absolute() else Path(master_rel)
    if not master.is_file():
        raise SystemExit(f"Master audio not found: {master}")

    for seg in segs:
        sid = str(seg.get("shot_id") or "")
        t0 = float(seg["t_start"])
        t1 = float(seg["t_end"])
        dur = max(t1 - t0, 0.01)
        out = root / "visuals" / "scenes" / sid / "segment.wav"
        out.parent.mkdir(parents=True, exist_ok=True)
        run_ffmpeg(
            [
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
        )
        print(f"[slice] {out}")


def download_url(url: str, dest: Path) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": "fun-project/1.0"})
    with urllib.request.urlopen(req, timeout=600) as resp:
        dest.write_bytes(resp.read())


def collect_replicate_output(output: object) -> str:
    if output is None:
        raise RuntimeError("Replicate returned no output")
    if isinstance(output, str) and output.startswith("http"):
        return output
    url = getattr(output, "url", None)
    if isinstance(url, str) and url.startswith("http"):
        return url
    if isinstance(output, (list, tuple)) and output:
        last = output[-1]
        if isinstance(last, str) and last.startswith("http"):
            return last
        lu = getattr(last, "url", None)
        if isinstance(lu, str) and lu.startswith("http"):
            return lu
    if hasattr(output, "__iter__") and not isinstance(output, (str, bytes, dict)):
        for item in output:
            if isinstance(item, str) and item.startswith("http"):
                return item
            iu = getattr(item, "url", None)
            if isinstance(iu, str) and iu.startswith("http"):
                return iu
    raise RuntimeError(f"Unexpected Replicate output type: {type(output)!r}")


def seg_duration(seg: dict) -> float:
    return max(float(seg["t_end"]) - float(seg["t_start"]), 0.01)


def build_seedance_duration(seg_dur: float, seedance: dict, params: dict) -> object:
    policy = str(seedance.get("duration_policy") or "model").strip().lower()
    if policy == "segment":
        # Seedance 2.0 常见短片 4–15s；过短台词抬到 4s 便于模型发挥
        return int(max(4, min(15, math.ceil(seg_dur))))
    return params.get("duration", -1)


def build_seedance_input(
    *,
    seedance: dict,
    dialogue: str,
    seg_dur: float,
    f_img,
    f_wav,
) -> dict:
    tmpl = str(
        seedance.get("prompt_template")
        or (
            "Character from [Image1] speaks with lip sync driven by [Audio1]. "
            'Dialogue (verbatim): "{dialogue}"'
        )
    )
    # 使用占位符替换，避免台词里含 { } 时 str.format 报错
    prompt = tmpl.replace("{dialogue}", dialogue)

    img_key = str(seedance.get("image_input_key") or "images")
    aud_key = str(seedance.get("audio_input_key") or "audios")
    img_list = bool(seedance.get("image_as_list", True))
    aud_list = bool(seedance.get("audio_as_list", True))

    params = dict(seedance.get("params") or {})
    dur_val = build_seedance_duration(seg_dur, seedance, params)
    params["duration"] = dur_val

    inp: dict = {"prompt": prompt}
    inp.update(params)

    inp[img_key] = [f_img] if img_list else f_img
    inp[aud_key] = [f_wav] if aud_list else f_wav
    return inp


def main() -> int:
    ap = argparse.ArgumentParser(description="Phase E: Replicate per shot (SadTalker or Seedance 2.0)")
    ap.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    ap.add_argument("--edl", type=Path, default=None)
    ap.add_argument("--config", type=Path, default=None, help="Default: bible/phase_e.yaml")
    ap.add_argument("--only-slice", action="store_true", help="Only write segment.wav files")
    ap.add_argument("--skip-slice", action="store_true", help="Assume segment.wav already exists")
    args = ap.parse_args()
    root = args.root
    edl_path = args.edl or (root / "timeline" / "edit.edl.json")
    cfg_path = args.config or (root / "bible" / "phase_e.yaml")

    if not edl_path.is_file():
        print(f"Missing EDL: {edl_path}", file=sys.stderr)
        return 1
    if not cfg_path.is_file():
        print(f"Missing config: {cfg_path}", file=sys.stderr)
        return 1

    cfg = load_yaml(cfg_path)
    if cfg.get("provider") != "replicate":
        print("phase_e.yaml: only provider: replicate is implemented.", file=sys.stderr)
        return 1

    if not args.skip_slice:
        slice_all(root, edl_path)
    if args.only_slice:
        return 0

    try:
        import replicate
    except ImportError:
        print("Install replicate: pip install replicate", file=sys.stderr)
        return 2
    try:
        from replicate.exceptions import ReplicateError
    except ImportError:  # pragma: no cover
        ReplicateError = RuntimeError  # type: ignore[misc, assignment]

    token = os.environ.get("REPLICATE_API_TOKEN", "").strip()
    if not token:
        print(
            "Set REPLICATE_API_TOKEN (https://replicate.com/account/api-tokens).",
            file=sys.stderr,
        )
        return 1

    model = str(cfg.get("replicate_model") or "cjwbw/sadtalker").strip()
    mode = str(cfg.get("replicate_mode") or "sadtalker").strip().lower()
    extra = cfg.get("replicate_input_extra") or {}
    if not isinstance(extra, dict):
        extra = {}

    edl = json.loads(edl_path.read_text(encoding="utf-8"))
    segs = sorted(edl.get("segments") or [], key=lambda s: float(s.get("t_start", 0.0)))
    dialogues = load_dialogues(root)

    seedance_cfg = cfg.get("seedance") if isinstance(cfg.get("seedance"), dict) else {}

    for seg in segs:
        sid = str(seg.get("shot_id") or "")
        scene = root / "visuals" / "scenes" / sid
        img = scene / "selected.png"
        wav = scene / "segment.wav"
        out_mp4 = scene / "driven.mp4"

        if not img.is_file():
            print(f"{sid}: missing {img}", file=sys.stderr)
            return 1
        if not wav.is_file():
            print(f"{sid}: missing {wav} (run without --skip-slice)", file=sys.stderr)
            return 1

        f_img = open(img, "rb")
        f_wav = open(wav, "rb")

        if mode == "seedance20":
            dtext = dialogues.get(sid, "")
            inp = build_seedance_input(
                seedance=seedance_cfg,
                dialogue=dtext,
                seg_dur=seg_duration(seg),
                f_img=f_img,
                f_wav=f_wav,
            )
        elif mode == "sadtalker":
            inp = {"source_image": f_img, "driven_audio": f_wav}
            inp.update(extra)
        else:
            print(f"Unknown replicate_mode: {mode!r} (use sadtalker | seedance20)", file=sys.stderr)
            f_img.close()
            f_wav.close()
            return 1

        print(f"\n[{sid}] mode={mode} model={model} …")
        try:
            output = replicate.run(model, input=inp)
        except ReplicateError as e:
            detail = str(e)
            if "402" in detail or "Insufficient credit" in detail or "insufficient credit" in detail.lower():
                print(
                    "\nReplicate: insufficient account credit (402).\n"
                    "Add credit: https://replicate.com/account/billing#billing\n"
                    "Then wait a few minutes and re-run this script.",
                    file=sys.stderr,
                )
                return 1
            print(
                f"\nReplicate call failed: {e}\n"
                "If this is a 422 / invalid input: open the model page on Replicate → API,\n"
                "copy the exact input field names, and update bible/phase_e.yaml "
                "(seedance.image_input_key / audio_input_key / params).",
                file=sys.stderr,
            )
            return 1
        except Exception as e:
            print(
                f"\nReplicate call failed: {e}\n"
                "If this is a 422 / invalid input: open the model page on Replicate → API,\n"
                "copy the exact input field names, and update bible/phase_e.yaml "
                "(seedance.image_input_key / audio_input_key / params).",
                file=sys.stderr,
            )
            raise
        finally:
            for fh in (f_img, f_wav):
                try:
                    fh.close()
                except OSError:
                    pass

        url = collect_replicate_output(output)
        print(f"[{sid}] output URL: {url[:80]}…")
        download_url(url, out_mp4)
        print(f"[{sid}] Wrote: {out_mp4}")

    print("\nDone. Next: python tools/render_final_video.py (uses driven.mp4 when present).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
