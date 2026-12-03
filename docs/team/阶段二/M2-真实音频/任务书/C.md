# C · M2 任务书

> 下发日期：2026-12-03　｜　上游文档：[`../总任务书.md`](../总任务书.md)
> 基线：M1 已验收（`52d1e41`，426 passed）
> 启动时机：**立即**（供应商调研是 M2 关键路径）

---

## 一、你的 M2 范围

```
纳入    C-M2-1  真实 TTS Provider（含供应商选型）
        C-M2-2  评估脚本支持（配合 A）
        C-M2-3  全链路收口（M2-6 组织）
不纳入  追问接口（延期至 M3）
```

`health.features.dialogue` 保持 `False`，接口占位保留但不实现。

---

## 二、为什么你在关键路径上

```
C 供应商选型 ──→ C 实现 Provider ──→ B 真实音频调优 ──→ ABC 验收
                        ↑
                    B 的时间轴方案
                    依赖你的时长数据
```

**你卡住的是 B。** 所以第一件事不是写代码，是出数据。

---

## 三、C-M2-1a · 供应商调研（P0，第一周）

### 候选范围

至少对比三家：

```
阿里云 CosyVoice（原计划用的）
火山引擎（抖音同源）
OpenAI TTS / Azure TTS
其他（讯飞、腾讯云）
```

### 六个维度

| 维度 | 怎么验 | 为什么重要 |
|---|---|---|
| **中文自然度** | 同一段科普文案，试听后评分 | 读起来像机器，产品就废了 |
| **限流** | QPS 上限、并发数、429 行为 | 一次任务 5-10 段，限流直接卡住 |
| **音频规格** | 格式、采样率、声道、编码 | 影响播放器兼容性和文件大小 |
| **时长准确性** | **重点，见下** | 不准会毁掉时间轴 |
| **成本** | 单字/千字价格、免费额度 | 演示和压测都要花钱 |
| **商用合规** | 授权范围、数据处理条款 | 用户提问可能涉及隐私 |

### 时长准确性 PoC（最关键）

**必须用多种长度的文本测**：

```
短句     8 字左右
中段     50 字
长文     300 字以上
```

**测量口径**（不能偷懒）：

```
❌ 错误：供应商返回 duration_ms  vs  平台记录的 duration_ms
        两个都是元数据，可能同源，比出来永远是 0

✅ 正确：用 ffprobe / 播放器解码音频拿到真实时长
        与供应商返回值对比
        与播放器时间轴对比
```

**输出一张表**：

| 文本长度 | 供应商报告 | 实际解码 | 误差 | 误差率 |
|---|---|---|---|---|
| 8 字 | 2100ms | ? | ? | ? |
| 50 字 | 12500ms | ? | ? | ? |
| 300 字 | 72000ms | ? | ? | ? |

**判定**：误差 > 100ms 的供应商，在 M2 里要自带补偿逻辑，或者直接排除。

### 交付

`docs/team/阶段二/M2-TTS供应商调研.md`

```
· 三家对比表（六维度）
· 时长准确性数据（三种长度）
· 推荐结论 + 理由
· 成本估算（一次完整任务约多少字）
· 备选方案
```

**没有这份文档，不要开始写 Provider。**

---

## 四、C-M2-1b · 实现 Provider（P0，第二周）

### 复用现有抽象，不加新接口

```python
class TTSProvider(Protocol):
    name: str
    def synthesize(text, voice, options: TTSOptions) -> SynthesizedAudio: ...
    def is_configured() -> bool: ...
```

**实现要点**：

| 项 | 要求 |
|---|---|
| 返回 `SynthesizedAudio` | `audio_bytes` 或 `source_url` 至少一个 |
| 时长 | 优先用供应商值；**没有则解析音频头，不准估** |
| 错误 | 抛 `TTSError` 子类，`retryable` 正确 |
| 凭证 | 不打印、不进异常消息、不进 Trace |
| 注册 | `register("cosyvoice", factory, requires_credentials=True)` |
| **保留 Mock** | `TTS_PROVIDER=mock` 必须仍然可用 |

### 时长不准时的补偿

如果 PoC 发现供应商时长有系统性偏差（比如恒定慢 200ms），
在 Provider 里做补偿，**不要在播放器里补**：

```python
# Provider 内部
measured = parse_audio_duration(audio_bytes)   # 以实际解码为准
return SynthesizedAudio(
    audio_bytes=audio_bytes,
    duration_ms=measured,                       # 用实测，不用供应商报的
    ...
)
```

**原则**：`duration_ms` 必须是「这段音频播多久」，不是「供应商说多久」。

### 验收

```
· 连续 10 次合成无失败
· 时长与实际解码误差 ≤ 100ms
· 429 时抛 TTSRateLimitError（retryable=True）
· 401 时抛 TTSAuthError（retryable=False）
· 日志里搜不到 key
· TTS_PROVIDER=mock 仍可用
```

---

## 五、C-M2-2 · 评估脚本支持 A（P1）

A 需要两件事：

### ① 标注集可配置

现在 `evaluate_matcher.py` 可能写死了标注文件路径。改成可传参：

```bash
python evaluate_matcher.py --annotations data/annotations/v2.jsonl
```

### ② no_relation 口径修正

现在 `no_relation` 标注 + 未召回 = 错误。应该是「正确排除」。

```python
# 判定逻辑
if gold == "no_relation" and predicted == "not_retrieved":
    outcome = "correctly_excluded"   # 不是错误
elif gold == "no_relation" and predicted != "no_relation":
    outcome = "wrongly_related"      # 才是错误
```

**这个改动要和 A 确认口径**，不要自己定。

---

## 六、C-M2-3 · 全链路收口（P1）

### 组织 M2-6 验收

按 M2 总任务书第七节六项：

```
Provider   连续 10 次无失败
存储       平台 URL，不暴露供应商临时 URL
时间轴     误差 ≤ 100ms
播放器     播放/暂停/拖动/跨帧，刷新可恢复
异常       单帧失败隔离，真失败才 partial_failed
知识       Matcher 有可复现指标
```

### 回归基线

```bash
cd backend && python -m pytest tests/ -q
# 426 passed 必须仍然成立
```

`tests/test_acceptance.py` 六项是 M1 冻结的语义，**改动不能破坏**。

### 手工验证记录要保留

预算截断场景目前只有单元测试 + 一次手工验证：

```
「天空为什么是蓝色」改前 partial_failed → 改后 completed
```

**不能因为没端到端自动化就当已覆盖。** 这条记在验收归档里。

---

## 七、不许做的事

| 不许 | 原因 |
|---|---|
| 没出调研文档就写 Provider | 时长不准会让 B 的工作白做 |
| 为了省钱用最便宜的供应商 | 中文自然度差的音频产品不能用 |
| 把时长当「供应商报的值」直接透传 | 那是元数据，不是实际播放时长 |
| 改 `SynthesizedAudio` / `StoredAudio` 接口 | 已冻结，改了要三方确认 |
| 删掉 Mock Provider | 测试不能依赖外网 |
| 实现追问接口 | M3 范围 |

---

## 八、交付物

```
docs/team/阶段二/M2-TTS供应商调研.md      第一周
backend/generation/providers/<vendor>.py  第二周
backend/tests/test_tts_real.py            真实 Provider 的错误分类测试
docs/team/阶段二/M2-验收报告.md            收口时
```

---

## 九、时间建议

| 周 | 内容 | 产出 |
|---|---|---|
| 第 1 周 | 三家调研 + 时长 PoC | 调研文档（**阻塞 B**） |
| 第 2 周 | 实现 Provider + 测试 | 能合成真实音频 |
| 第 3 周 | 配合 B 调时间轴、评估脚本改口径 | 联合调试 |
| 第 4 周 | 组织 M2-6 验收 | 验收报告 |

---

## 十、风险

| 风险 | 应对 |
|---|---|
| 三家时长都不准 | 自己做音频头解析，用实测时长 |
| 限流太严（QPS=1） | 串行合成，或选支持并发的供应商 |
| 成本超预算 | 长文本分段合成，复用缓存 |
| 商用授权不清晰 | 优先选条款明确的，写进调研文档 |
