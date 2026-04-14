# fun-project · 动物短剧工程化流水线

本仓库约定「文案 → 分镜 → 定稿音频 → 一致性出图 → 弱口型/动效 → 合成」的产物路径与验收门禁，便于分镜级重跑与变更控制。

## 目录说明

| 路径 | 用途 |
|------|------|
| `bible/` | 角色圣经、Phase E 云配置（`phase_e.yaml`）与母图参考 |
| `script/` | 分镜与台词 |
| `audio/` | 最终 master 音轨（权威） |
| `timeline/` | 句/子句级时间轴，与 master 对齐 |
| `visuals/scenes/sNN/` | 每镜提示词快照、候选图、选定图 |
| `export/` | 成片输出 |
| `docs/` | 流程说明与 Gate 验收表 |
| `tools/` | 校验与辅助脚本 |

## 快速开始

1. 填写 `bible/character.yaml`，将母图放到 `bible/reference/master.png`。
2. 编辑 `script/script.yaml` 分镜表。
3. 生成 `audio/master.wav`：联网安装依赖后执行  
   `python tools/generate_master_audio.py`（Edge TTS，无需 API Key；有 `ffmpeg` 时输出 WAV，否则为 `audio/master.mp3`）。  
   再用对齐工具按实际波形维护 `timeline/edit.edl.json`。
4. 按镜生成画面：  
   `python tools/generate_shot_images.py`（默认 **Pollinations**，无需 Key，需联网；失败可加 `--provider openai` 并配置 `OPENAI_API_KEY` + `pip install openai`）。  
   会写入 `visuals/scenes/sNN/selected.png`（与 `bible/character.yaml`、`script.yaml` 的 `visual_brief` 组合成 prompt）。`--dry-run` 可只打印 prompt。
5. `python -m venv .venv && .venv/bin/pip install -r requirements.txt`（或全局安装）后执行 `python tools/validate_pipeline.py`。
6. **（可选）Phase E · 云端（Replicate）**  
   - 在 [Replicate](https://replicate.com/account/api-tokens) 创建 API Token：`export REPLICATE_API_TOKEN=r8_...`（或写入 `.env`）  
   - `pip install replicate`（已写入 `requirements.txt`）  
   - 编辑 `bible/phase_e.yaml`：  
     - **`replicate_mode: seedance20`** + **`replicate_model: "bytedance/seedance-2.0"`**（当前默认）：多模态参考 `[Image1]` + `[Audio1]`，适合「整段会动的短视频」；`seedance` 块里可调 `prompt_template`、`params`、`duration_policy`（`segment` 会把时长夹到 4–15s）。  
     - **`replicate_mode: sadtalker`** + **`cjwbw/sadtalker`**：经典单图对口型。  
     - 若 Replicate 报 **422**：以模型页 **API** 里的字段名为准，改 `seedance.image_input_key` / `audio_input_key` / `image_as_list` 等。  
   - 运行：`python tools/run_phase_e_cloud.py` → 每镜 `segment.wav` + `driven.mp4`。  
   - **计费**：以 Replicate 官网当前标价为准（Seedance 2.0 与 SadTalker 不同）。  
   - 仅切片：`python tools/run_phase_e_cloud.py --only-slice` 或 `python tools/slice_shot_audio.py`。
7. 合成成片（需已安装 `ffmpeg` / `ffprobe`）：  
   `python tools/render_final_video.py`  
   **若存在 `driven.mp4` 则优先用作该镜画面**（口型随该镜 `segment.wav` 已由模型吃进）；否则用 `selected.png`。  
   暂无图时可加 `--allow-placeholders` 先看通流程。  
   **各段 `t_end` 之和应与 `master.wav` 时长一致**（重跑 TTS 后记得改 `timeline/edit.edl.json`）。  
   输出：`export/final.mp4`。

**一键出片（推荐）**：`python tools/build_final.py`  
会按顺序尝试 Phase E（若已配置 `REPLICATE_API_TOKEN`，可从环境变量或项目根目录 `.env` 读取）并调用 `render_final_video.py`。  
从零生成音频+图+口型+成片：`python tools/build_final.py --with-tts --with-images`（需联网与 Token）。  
复制 `.env.example` 为 `.env` 并填入 Token 即可，无需每次 `export`。

详细阶段与验收见 `docs/PIPELINE.md` 与 `docs/PIPELINE_QC.md`。  
口型/说话感可选路线对照：`docs/LIP_SYNC_OPTIONS.md`。
