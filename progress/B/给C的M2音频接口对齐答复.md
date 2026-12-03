# 给 C 的 M2 音频接口对齐答复（B）

> 日期：2026-12-03　｜　阅读基线：远端 `origin/main` = `2e0187a`
> 已读代码：`storage/audio_store.py`、`services/tts_service.py`、`generation/providers/*`、
> `services/generation_service.py`、`tests/test_audio_stage.py`、`tests/test_tts_integration.py`、
> `tests/test_audio_store.py`、`docs/team/阶段二/M2-真实音频/任务书/{B,C}.md`
>
> **本轮未改动任何代码**，只对齐契约。涉及 C 接口的部分一律以 C 现有实现为准，B 不另立规则。

---

## 零、先说结论

C 的第一版已经把 B 的 `AudioManager` 接进生成服务（`e5101e1`「接 B 的 AudioManager，不重写」），
**B 侧不需要为这 6 点改代码**。逐条确认见第二节；其中第 6 点消息文字与 C 代码注释冲突，
需要 C 明确以哪个为准（见第三节 Q1）。

---

## 一、C 点名要确认的：`AudioReport`

### 1.1 从哪个函数返回

| 层 | 函数 | 签名 | 谁调用 |
|---|---|---|---|
| **定义** | `backend/generation/audio_manager.py` | `class AudioReport(BaseModel)` | — |
| **B 主入口** | `AudioManager.apply()` | `apply(script: Script, *, no_audio: bool = False) -> AudioReport` | 所有路径的最终来源 |
| B 便捷入口 | `generation.apply_audio()` | `apply_audio(script, adapter=None, *, no_audio=False, **manager_options) -> AudioReport` | 由 `generation/__init__.py` 导出 |
| **C 集成入口** | `services.tts_service.apply_audio()` | `apply_audio(script, *, provider_name, voice, no_audio, storage) -> AudioReport` | **生成服务实际调这个** |
| 生成服务落点 | `services/generation_service.py` | `stage == "generating_audio"` 分支：`audio_rep = apply_audio(sc, voice=..., no_audio=False)` | 目前只取 `audio_rep.status` |

**注意有两个同名 `apply_audio`**：B 的在 `generation/`，C 的在 `services/tts_service.py`。
C 的入口内部是 `build_audio_manager()` → `manager.apply(script)`，
返回的**就是同一个 `AudioReport` 类**（C 的 `tts_service.py` 里 `from generation.audio_manager import AudioReport`）。
**C 接 Trace 请直接用 `services.tts_service.apply_audio()` 的返回值**，不用自己统计帧数。

### 1.2 `AudioReport` 字段

Pydantic `BaseModel`，`model_config = ConfigDict(extra="forbid")`，可直接 `report.model_dump()` 转 JSON。

| 字段 | 类型 | 含义 |
|---|---|---|
| `status` | `Literal["completed", "partial_failed", "no_audio"]` | 整份脚本的音频状态 |
| `adapter` | `str` | `adapter.name`；无音频模式为 `"none"` |
| `voice` | `str` | 本次使用的音色 |
| `succeeded` | `int` | 本次新合成成功的帧数 |
| `cached` | `int` | 命中 B 内存缓存的帧数 |
| `skipped` | `int` | 跳过的帧数（空旁白 / 无音频模式） |
| `failed` | `int` | 失败的帧数 |
| `scenes` | `list[SceneAudioRecord]` | **逐帧**记录，见下 |
| `total_duration_ms` | `int` | 写回真实时长后 `recalc_timeline()` 得到的总时长 |

`SceneAudioRecord` 字段：

| 字段 | 类型 | 含义 |
|---|---|---|
| `scene_id` | `str` | 对应 `Scene.scene_id` |
| `order` | `int` | 对应 `Scene.order`（B 不改它） |
| `outcome` | `Literal["synthesized", "cached", "skipped", "failed"]` | 该帧结果 |
| `attempts` | `int` | 实际尝试次数 |
| `audio_id` | `str \| None` | **直接取 C 的 `StoredAudio.audio_id`**（`ProviderBackedAdapter` 已回填），可用于关联存储文件 |
| `duration_ms` | `int \| None` | 该帧真实音频时长 |
| `error` | `str \| None` | 失败原因，`f"{type(exc).__name__}: {exc}"` 截断 300 字符 |

### 1.3 接 Trace 时请 C 注意三点

1. **没有 `failed` 状态**：`status` 枚举只有三个值，**全部帧失败仍是 `partial_failed`**。
   C 的 `test_all_failed_status` 用 `in ("partial_failed", "failed")` 是兼容写法，实际只会是前者。
   若 C 需要区分「全失败」，属于契约扩展，B 不自行加枚举。
2. **`error` 需脱敏**：B 把异常文本原样收进 `error`。C 的 C.md 要求「凭证不进异常消息 / 不进 Trace」，
   请 C 落库前确认脱敏；B 侧不擅自截断或过滤，避免吞掉排查信息。
3. **C 现在的 `stage_detail` 只落 `{"audio_mode", "status"}`**，注释写明「等 C-M2-3 按正式契约持久化」。
   建议落 `audio_report: audio_rep.model_dump()`（或挑 `status/succeeded/cached/skipped/failed/total_duration_ms` + 逐帧 `outcome`）。
   `generation_service.py` 是 C 的文件，B 不改，仅提供字段清单。

---

## 二、逐条确认 C 的 6 点

### 1 · `SynthesizedAudio` / `StoredAudio` 分层 ✅ 确认

- B 侧**不定义、不导入、不实现**这两个类型，它们是 C 的 `storage/audio_store.py` 领域对象。
- B 的 `TTSAdapter` 契约仍是 `synthesize(text, voice, options) -> AudioResult`。
- 生产链路的桥接由 C 的 `ProviderBackedAdapter` 完成：
  `Provider → SynthesizedAudio → storage.store() → StoredAudio → AudioResult`。
  B 只消费最终的 `AudioResult`。
- **一个措辞建议**：`audio_store.py` 里 `SynthesizedAudio` 的 docstring 写的是「B 的 adapter 解析后的统一结果」，
  但 B 的 adapter 返回的是 `AudioResult`。建议 C 改成「Provider 解析后的统一结果」，
  避免双方都以为对方持有该类型。

### 2 · 前端统一用 `StoredAudio.audio_url`，不拼 URL ✅ 确认

- `Player.tsx` 直接 `src={scene.audio_url}`，`audioSync.ts` 只做毫秒换算，**不碰 URL**。
- 前端拿到的是 `Scene.audio_url` 字符串；`StoredAudio` 是后端内部类型，**不进 API、不进前端**。
  完整转接链：`StoredAudio.audio_url → AudioResult.audio_url → Scene.audio_url → <audio src>`。
- B 侧出现 `/media/audio/...` 字面量的地方只有**测试桩**：`MockTTSAdapter(url_resolver=...)` 的注入函数、
  `test_tts_adapter.py` / `audio-sync.test.ts` 的常量。它们是模拟 C 的返回值，**不是运行时拼接，不进生产**。
- ⚠️ **契约文档不一致**：M0 决策 3（`docs/team/阶段二/接口契约清单.md` 第 107/121 行）
  仍写 `/media/audio/{audio_id}` **无扩展名**；C 现在 `get_url()` 返回带 `.mp3`。
  B 接受带扩展名（C 的 docstring 已说明是 Content-Type 与文件名一致所需），
  但请 C 把契约文档同步冻结，别让两处定案打架。B 不擅自改 C 的契约文档。

### 3 · C 负责存储与 URL，B 不碰 `data/audio/` ✅ 确认

- B 的 `tts_adapter.py` / `audio_manager.py` **零文件 IO**，无 `data/audio` 路径。
- B 的 `HttpTTSAdapter.url_resolver` 只是 C 注入的函数，B 不拼路径。
- 生产链路用的是 C 的 `ProviderBackedAdapter`；B 的 `HttpTTSAdapter` / `MockTTSAdapter`
  是 B 侧独立实现与 Mock 测试用，**不进生产**，不会形成两套 adapter。

### 4 · `AudioStoreError` 的处理 ✅ 确认，附一个改进建议

B 的 `AudioManager._synthesize_scene()` 用 `except Exception` 兜底，
靠 `retryable = getattr(exc, "retryable", True)` 判断是否重试（C 的 `tts_service.py` 注释已写明此机制）。
`AudioStoreError` 是普通 `Exception` 子类、**没有 `retryable` 属性**，所以 B 默认视为可重试，重试到 `max_attempts`（默认 3）。

失败后的完整状态（C 的 `test_storage_failure_marks_scene_failed` 已覆盖）：

```
Scene.audio_url          = None
Scene.audio_duration_ms  = None
SceneAudioRecord         = { outcome: "failed", attempts: <实际次数>,
                            error: "AudioStoreError: ..."[:300] }
AudioReport.status       = "partial_failed"（只要有任一帧失败）
其他帧                  继续合成，不受影响
最后                    script.recalc_timeline()，失败帧按旁白粗估补时间轴
```

**建议（对齐契约，B 不改代码）**：`SynthesizedAudio.validate()` 抛出的
「既无 bytes 也无 URL」「超过 5 MB」「不支持的格式」属于**确定性失败**，重试 3 次是白等。
请 C 给 `AudioStoreError` 加 `retryable` 属性区分（格式/超限/空内容 → `False`；磁盘/网络抖动 → `True`）。
B 侧已支持 `getattr(exc, "retryable", True)`，**无需改一行即可生效**。

### 5 · 下载超时 30 秒 ✅ B 接受，确认一处联动

- `DEFAULT_DOWNLOAD_TIMEOUT_S = 30` 在 C 的 `LocalAudioStorage._download()`，
  是 C 侧从供应商临时 URL 拉流的超时，与 B 无关，B 接受。
- B 的 `HttpTTSAdapter(timeout_s=30)` 那个参数是**未使用的占位**（transport 由 C 注入，B 不发起请求）。
  真实超时以 C 的 `TTS_TIMEOUT_S` / `download_timeout_s` 为准，两处 30 不是同一配置，别合并理解。
- ⚠️ 联动：B 的重试是「整次 `synthesize()` 重来」，超时会重复下载。
  单帧最坏 `30s × 3 = 90s`。请 C 确认这个上限可接受，或指定退避 / 更小的 `max_attempts`。
  B 不自行改默认值。

### 6 · `audio_id` 与 `tts_cache_key` 规则 ⚠️ 消息与代码冲突，请 C 定夺

**C 代码里的口径**（`audio_store.py` 的 `make_audio_id` docstring）明确写：

> **不要指望和 B 的 `tts_cache_key` 算出同一个值**。
> B 不知道 provider 和 model，C 也不该依赖 B 的缓存键。
> B 应该直接用 C 返回的 audio_url，而不是自己拼。

**C 消息里的口径**是「计算规则需要统一，避免缓存和存储重复」。两者不一致。

B 侧现状与理解：

| | B 的 `tts_cache_key` | C 的 `make_audio_id` |
|---|---|---|
| 算法 | `sha256(normalized_text + "\n" + voice + "\n" + fmt)[:16]` | `"tts_" + sha1("|".join([provider, model, text, voice, fmt, speed?, sr?]))[:16]` |
| 用途 | `AudioManager.cache`：**进程内内存 dict**，同一次 `apply()` 内去重 | **持久化内容寻址**：文件名 + URL |
| 生命周期 | 每次 `apply_audio` 新建 manager，不跨任务 | 落盘，跨任务幂等 |

**B 的建议**：不追求两个值相等，各自职责不同即可。
「重复存储」由 C 的 `store()` 里 `target.exists()` 幂等解决，「重复合成」由 B 的内存缓存解决，
两者不冲突；且 B 的 `AudioResult.audio_id` 已直接采用 C 的 `StoredAudio.audio_id`（`ProviderBackedAdapter` 已回填），
不会形成两套 ID 流传到 Trace。

**B 不自行实现另一套规则**，请 C 在第三节 Q1 明确「统一」指哪一种含义。

---

## 三、待 C 确认 / 澄清（B 不自行决定）

| # | 问题 | 阻塞什么 | 建议 |
|---|---|---|---|
| **Q1** | 第 6 点以**代码注释**（不要求相等）为准，还是以**消息**（要统一规则）为准？若「统一」= 把 `provider/model/speed/sample_rate` 纳入 B 的缓存键，B 需改 `tts_cache_key` 签名 —— 属契约变更，等 C 明确再动 | B 是否改缓存键 | 以代码注释为准，明确各自职责即可 |
| **Q2** | `AudioStoreError` 是否补 `retryable` 属性，区分确定性失败与抖动 | 重试次数与耗时 | 建议补，B 侧零改动生效 |
| **Q3** | 全帧失败是否要新增 `status="failed"` 枚举 | `AudioReport` 契约 | 当前只有 `partial_failed`，若需要请 C 提出扩展 |
| **Q4** | `30s × 3 = 90s` 单帧上限是否可接受，是否指定退避 | 任务耗时 | 请 C 给一个数 |
| **Q5** | 契约文档 M0 决策 3 的 URL 是否随 C 改为带 `.mp3`，由谁改 | 文档一致性 | C 冻结并同步，`StoredAudio` 类型 docstring 也建议同步 |
| **Q6** | `SynthesizedAudio` docstring 里「B 的 adapter」措辞是否修正为「Provider」 | 类型归属清晰度 | 建议 C 改 |

---

## 四、B 的冻结边界（C 答复前不动）

1. 不改 `tts_cache_key` 规则、不新建 audio_id 计算逻辑。
2. 不拼 `audio_url`、不读写 `data/audio/`、不引入 `SynthesizedAudio` / `StoredAudio`。
3. 不改 `AudioReport` 字段与枚举、不改 `generation_service.py`（C 的文件）。
4. 生产链路不接 Mock；B 的 Mock Adapter 只用于独立测试。
5. 继续推进**不依赖上述接口**的 M2 工作（新任务书 B-M2-1a / 1b / 1c）。

---

## 五、回复登记表

| 问题 | C 的答复 | 日期 |
|---|---|---|
| Q1 audio_id / 缓存键口径 | | |
| Q2 AudioStoreError.retryable | | |
| Q3 是否新增 failed 状态 | | |
| Q4 超时与重试上限 | | |
| Q5 URL 契约文档同步 | | |
| Q6 类型 docstring 措辞 | | |
