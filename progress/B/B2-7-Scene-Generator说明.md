# B2-7 · Scene Generator 说明

> 阶段二 M2 / P1。目标：Script → 可播放 Scene，溯源完整、order 规范、时间轴可随音频重算。
> 实现位置：`backend/generation/scene_generator.py`，接入 `script_generator.py` 与 `generation/__init__.py`。

## 一、对外入口

```python
generate_scenes(script, package) -> list[Scene]
prepare_playable_script(script, package) -> Script
```

- `generate_scenes()`：只做 Scene 收口，**不改文案、不改 Claim 状态、不改争议结论**。
- `prepare_playable_script()`：规范 `order` → 校验连续唯一 → 调 `Script.recalc_timeline()` 重算时间轴。

`generate_script()` 和降级路径 `_fallback_script()` 现在都统一经过 `prepare_playable_script()`，所以产出的脚本天然可播放。

## 二、七条要求的落地

| 要求 | 实现 |
|---|---|
| Script → 可播放 Scene | 新增两个入口；`evidence_ids` 从关系表反查补齐，悬空 id 丢弃 |
| 保留 `claim_ids` / `evidence_ids` | 已有有效 id 保留并稳定排序，再从 Claim 反查补缺；降级争议的帧也补上证据 |
| `order` 唯一且从 0 起 | `normalize_order()` + `assert_orders_valid()`，与时间轴分开管理 |
| Visual 六种枚举 | `Visual(**model_dump)` 重跑校验器，未知类型降为 `text` |
| 不在前端重新推断关系 | 证据只从 `claim_evidences`（accepted）+ Claim 冗余 id 反查；前端只读 |
| 时间轴与逻辑顺序分离 | 收口阶段不碰 `start_ms/end_ms`，只由 `Script.recalc_timeline()` 算 |
| 音频时长变化可重算 | 音频写入 `Scene.audio_duration_ms` 后重调入口即可，幂等且 `order` 不动 |

额外保证：`scene_id` 缺失或重复时按列表位置确定性补全；高亮词只取 `glossary`，为空时才从字幕补，避免二次生成语义漂移。

## 三、验证

- 新增 `backend/tests/test_scene_generator.py`，**11/11**。
  覆盖：accepted 关系补证据、pending 不混入、悬空 id 过滤、高亮词来源、六种 Visual、未知类型降级、重复 scene_id、order 规范、时间轴重算、音频时长变化、幂等、降级帧溯源、不改知识包与文案。
- 后端全量：**332 passed**（原 321 + 11）。
- M1 的 `validate_script()` / `generate_all_depths()` 全部保持通过。

## 状态

未提交 / 未推送，按用户节奏统一处理。
