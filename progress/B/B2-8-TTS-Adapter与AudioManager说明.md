# B2-8 · TTS Adapter 与 Audio Manager（M2 独立实现）

## 状态

已完成独立实现与 Mock 测试，**未接入生产链路**（等 C 提供凭证、存储、URL 解析器）。
按用户节奏，本批改动尚未提交 / 推送。

## 责任边界（三方契约第六节）

| 事项 | B 做了什么 | 留给 C |
|---|---|---|
| `tts_adapter.py` | 接口、参数组装、缓存键、重试错误类型 | 服务配置 |
| 服务商调用 | `HttpTTSAdapter` 骨架，参数/分段由 B 定 | `token_provider`、`transport`、`parse_response` |
| 凭证 | 不读取、不保存、不打印 | AccessKey 由 C 后端管理 |
| 音频存储 | 不写文件 | Local / COS 存储 |
| `audio_url` | **不拼路径**，只接受注入的 `url_resolver` 返回值 | `/media/audio/{audio_id}` 由 C 生成 |
| 音频元数据 | 定义 `AudioResult` / `AudioReport` 字段 | 持久化 |
| 生产链路 | 不自动启用 Mock | 在 `generating_audio` 阶段注入 Adapter |

**安全约束已落实**：`HttpTTSAdapter` 构造时若缺少 C 的注入项直接抛错；实例状态里不保存密钥，
测试断言 `repr(vars(adapter))` 不含密钥字符串。

## 新增文件

- `backend/generation/tts_adapter.py`
  - `AudioResult`：`{ audio_url, duration_ms, format }` + `audio_id` / `cached`（契约 B-3）
  - `TTSAdapter` Protocol：换服务商只换实现
  - `tts_cache_key(text, voice, format)`：`hash(narration_text + voice + format)`
  - `MockTTSAdapter`：确定性 Mock，不联网、不写文件、无解析器时返回 `audio_url=None`
  - `HttpTTSAdapter`：CosyVoice 等服务商的调用骨架，四处依赖注入
  - `estimated_duration_ms()`：与 `Script.recalc_timeline()` 同样使用 2000ms 下限
- `backend/generation/audio_manager.py`
  - `AudioManager.apply(script, no_audio=False) -> AudioReport`
  - `apply_audio(script, adapter=None, ...)`：C 集成便捷入口
  - `SceneAudioRecord` / `AudioReport`：`synthesized / cached / skipped / failed` 与
    `completed / partial_failed / no_audio` 状态，供 C 写 Trace
- `backend/tests/test_tts_adapter.py`（11 项）
- `backend/tests/test_audio_manager.py`（10 项）
- `backend/generation/__init__.py`：导出上述入口

## 关键行为

1. **按帧合成**：一帧一次 `synthesize`，不整段生成后猜时间点。
2. **真实时长**：`audio_duration_ms` 取适配器返回值，不用旁白字数推断。
3. **时间轴**：写回后只调 `Script.recalc_timeline()`；`Scene.order` 快照比对，改动即报错。
4. **无音频模式**：`adapter=None` 或 `no_audio=True` 时清空音频元数据、按旁白粗估时间，播放器照常可用。
5. **失败隔离**：单帧失败清空该帧 URL/时长、记入报告并继续；整份脚本报 `partial_failed`。
6. **重试**：`max_attempts` 默认 3，`TTSError.retryable=False` 立即停；`retry_delay_s` 可配。
7. **缓存**：同 `text + voice + format` 命中缓存不再调用服务商，报告记 `cached`。

## C 的集成方式（等 M3 / C2-8 收口后再接）

```python
from generation import AudioManager  # 或 apply_audio

# adapter 由 C 用真实配置构造；B 不接触 AccessKey
adapter = build_c_adapter()  # C 提供：含 token_provider / transport / parser / url_resolver
report = AudioManager(adapter).apply(script)
task_trace.update({"audio_status": report.status, "audio_scenes": report.scenes.model_dump()})
save_script(script)  # 写回 audio_url / audio_duration_ms / 新时间轴
```

注意：不要在生产链路里放 `MockTTSAdapter`；`PIPELINE_MODE=mock` 只用于 Mock HTTP 证据。

## 验证结果

- `test_tts_adapter.py` + `test_audio_manager.py`：**21/21 通过**
- 后端全量：**353 passed**（原 332 + 21），M1 的 Script / Depth / Scene 测试全保持通过
- 前端本步未改动，不重复跑 `check:types` / `build`

## 尚未完成 / 不越界事项

- 真实 CosyVoice v3-flash 返回结构与音质试听（需 C 的服务配置、账号、存储）
- `health.features.tts` 仍为 `false`（属 C 的文件，未改）
- 播放器帧内偏移同步（下一步单独做）
- 未纳入深度分析的 Claim、完整性字段、`not_selected_claim_ids` 契约：仍等 A/C 答复，不越界改规则
