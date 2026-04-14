# 工程化流水线说明

## 总原则

1. **单一事实源**：角色外观以 `bible/character.yaml` + `bible/reference/master.png` 为准；时间轴以 `timeline/edit.edl.json` 为准；音轨以 `audio/master.wav` 为准。
2. **分镜级可重跑**：单镜失败只重跑该镜依赖链（D→E→F），避免全片重做。
3. **阶段门禁**：见 `PIPELINE_QC.md`；未通过不进入下一阶段。

## 阶段 DAG

```text
A Bible → B Shotlist → C Audio+EDL → D Visuals → E Weak motion → F Export
```

**建议**：在批量出图（D）前，**音频 master 与句级 edl 已定稿**（或仅允许 Type-2 变更），减少口型与剪辑返工。

## 弱同步（`sync_level: weak`）

- 口型以段落与观感为主，**不验收逐音素**。
- 每镜驱动类型：`jaw_only` | `head_micro` | `static`；难 ROI 时 **`static` 为正规降级**。
- 成片观感依赖：句级时间轴、字幕（与 edl 同源）、节奏与音效。

## 当前成片里嘴巴会不会动？

- **默认（只有 `selected.png`）**：嘴不动；`render_final_video.py` 按 EDL 时长静图拉片 + 叠整轨 `master.wav`。
- **已跑 Phase E（存在 `driven.mp4`）**：嘴/脸会随该镜音频被模型驱动。默认在 `bible/phase_e.yaml` 为 **Replicate · `bytedance/seedance-2.0`**（`replicate_mode: seedance20`）；可改回 **`cjwbw/sadtalker`**。`render_final_video.py` **优先使用 `driven.mp4`**，否则回退 `selected.png`；裁切时长仍服从 EDL，视频偏短时 `tpad` 克隆末帧补齐。

其它路线见 `docs/LIP_SYNC_OPTIONS.md`。

**一键编排**：`python tools/build_final.py`（自动读 `.env` / `.env.local` 中的 `REPLICATE_API_TOKEN`，有则跑 Phase E，再 `render_final_video.py`）。

## 变更类型

| 类型 | 说明 | 重跑范围 |
|------|------|----------|
| Type-1 | 改台词 / 重录 master | 自 Phase C 起下游 |
| Type-2 | 仅改某一镜画面 | 该镜 D→E→F |

在 `timeline/edit.edl.json` 中维护 `audio_revision`；改 master 后递增。

## 命名约定

- 分镜目录：`visuals/scenes/s01`、`s02`…（与 `script.yaml` 中 `id` 一致）
- 资产版本：`s03_v02.png`（可选）
