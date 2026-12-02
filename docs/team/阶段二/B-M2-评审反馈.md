# B · M2 并行开发评审反馈

> 评审日期 2026-12-02　｜　范围：B2-4 / B2-7 / B2-8 / 播放器音频同步
> **结论：通过，不需要返工。** 有四处后续注意点，都不阻塞。

---

## 一、总体判断

四项工作都有**实质代码**，不是文档或 Mock 页面：

| 模块 | 结论 | 说明 |
|---|---|---|
| B2-4 API Client | ✅ **通过** | 六类错误区分到位 |
| B2-7 Scene Generator | ✅ **通过** | 引用校验和顺序/时间分离做得好 |
| B2-8 TTS Adapter | ✅ **独立实现通过** | 职责边界清晰，但仍是骨架 + Mock |
| Audio Manager | ✅ **独立实现通过** | 分段合成、失败隔离、时长回写都具备 |
| 播放器音频同步 | ✅ **算法通过** | 帧内偏移换算正确 |
| 真实 TTS 接入 | ⬜ **待 C** | `parse_response` 等 C 注入 |
| 真实音频端到端 | ⬜ **待联合验收** | 目前仍是 Mock JSON |

**符合并行开发的边界**——先把不依赖 C 的部分做完，这部分做到了。

---

## 二、B2-4 · API Client 健壮性 ✅

**改动**：`frontend/src/api/client.ts`

六类错误都区分了：`http` / `business` / `protocol` / `network` / `timeout` / `empty`。

### 几个做对的细节

**① HTTP 503 即使 `success: true` 也不算成功**

这个很容易漏——后端异常时可能返回 200 + `success: false`，
也可能被网关返回 503 但 body 里还带着 `success: true` 的旧结构。
按 HTTP 状态先拦一层是对的。

**② `retryable` 原样传递，不擅自改**

后端说不可重试就不重试。前端自作主张加自动重试，
在「创建生成任务」这种接口上会造出重复任务。

**③ 未知错误码保留后端原始 message**

不是统一换成"未知错误"。这样排查时能直接看到后端说了什么。

**④ 没有擅自添加自动重试**

与上一条呼应，正确。

### 一个建议（不阻塞）

超时和网络失败时**没有 `request_id` 是合理的**——请求可能根本没到后端。

**不要为了让结构统一而生成一个假 ID**。前端要允许追踪 ID 缺失。

```ts
// 正确
{ kind: 'timeout', message: '...', requestId: undefined }

// 错误：假 ID 会让人以为能查日志
{ kind: 'timeout', message: '...', requestId: 'req_unknown' }
```

---

## 三、B2-7 · Scene Generator ✅

**主要实现**

```python
generate_scenes(script, package) -> list[Scene]
prepare_playable_script(script, package) -> Script
```

### 做对的地方（八条）

1. `claim_ids` / `evidence_ids` 只保留 KnowledgePackage 里**真实存在的**
2. Evidence 可以从 ClaimEvidence 关系**反查补齐**
3. **pending 关系不当有效 Evidence** ← 这条最容易做错
4. `highlight_terms` 优先从 Glossary 取
5. Visual 类型限制在六种枚举内
6. 未知类型降级为 `text`（不是报错，也不是塞个新类型）
7. **Scene.order 与时间轴计算分离**
8. 音频时长变化后可重算时间轴

特别是这三个操作的职责切得很清楚：

```python
script.normalize_order()        # 定顺序
script.assert_orders_valid()    # 校验顺序
script.recalc_timeline()        # 算时间
```

顺序和时间是两件事——这个区分在 `CONTRACTS` 里写过，
真正落到代码里而且分得干净，是对的。

### 一个设计边界需要留意

**`generate_scenes()` 会过滤悬空引用。**

防前端崩溃是对的，但**静默丢弃会掩盖生成器的错误**：

```
上游脚本引用了不存在的 claim_id
  → 这里过滤掉
  → 前端正常渲染
  → 没人知道生成器出了 bug
```

**建议未来加**：

```python
report.dropped_references = [
    {"scene_id": "scene_003", "claim_id": "cl_missing", "reason": "不在包内"},
]
```

不阻塞 M2，但**这是"错误被静默吸收"的典型场景**，
和我们在 Q1 里避免的「没查完说成查了但不够」是同一类问题。

---

## 四、B2-8 · TTS Adapter + Audio Manager ✅ 独立实现通过

**代码位置**

```
backend/generation/tts_adapter.py
backend/generation/audio_manager.py
```

### 架构是对的

**没有越界管理 AccessKey**，也没有擅自实现音频存储和 URL 拼接，
而是全部通过依赖注入交给 C：

```python
HttpTTSAdapter(
    provider_name=...,
    endpoint=...,
    token_provider=...,
    transport=...,
    parse_response=...,     # ← 留给 C 注入
    url_resolver=...,       # ← 留给 C 注入
)
```

这个边界划得对。**B 负责调用逻辑，C 负责账号、存储、URL**，
和 `接口契约清单` 第六节的 TTS 责任分层一致。

**AudioManager 具备的能力**

```
每个 Scene 独立合成
失败重试次数限制
单帧失败隔离
无音频模式
音频缓存
真实时长写回
时间轴重新计算
AudioReport 汇总
```

---

### 三个后续注意点

#### ① 缓存是进程内的，不是持久化的

```python
self.cache = cache if cache is not None else {}
```

进程重启后缓存消失，同一段文本会重新合成一次。

**MVP 可以先接受**（成本可控），但后期音频多了会明显费钱费时间。

**建议**：保持现在这个 `cache` 参数是注入的接口，
到 M3 由 C 传一个基于 SQLite 的持久化实现进来，**你的代码不用改**。

#### ② AudioReport 还没进 Trace

`AudioReport` 有 `status` / `attempts` / `outcome`，
但这些信息目前只在内存里，**C 的 Trace 拿不到**。

**需要明确**：由 C 在哪个阶段接收并写入。

我的建议是 `generating_audio` 阶段结束时写一条，
detail 里放：

```json
{
  "scenes_total": 3,
  "scenes_ok": 3,
  "scenes_failed": 0,
  "audio_mode": "real",
  "total_duration_ms": 16100
}
```

**这是 C 的活，你只需要把 `AudioReport` 从 `generate_audio()` 返回出来就行。**

#### ③ `parse_response` 留给 C 注入是对的，但也意味着还没真正接入

**现在不能认定"已完成 CosyVoice 真实接入"。**

准确的说法是：**适配器骨架完成，接入待 C 提供真实返回样例**。

这不是问题，是边界。但汇报时要说清楚，
避免"TTS 做完了"这种印象。

---

## 五、播放器音频同步 ✅ 算法通过

**改动**

```
frontend/src/components/player/audioSync.ts
frontend/src/components/player/usePlayer.ts
frontend/src/components/player/Player.tsx
```

### 之前的错误已经修掉了

```ts
// 错的：把全局时间直接写给音频
audio.currentTime = elapsedMs / 1000

// 对的：帧内偏移
const audioTime = (elapsedMs - scene.start_ms) / 1000
```

`audioSync.ts` 里换算函数的方向和边界都对。

**同时处理的六种情况**

```
有音频：由 audio.currentTime 驱动播放位置
无音频：用原来的计时器
跨帧跳转：重新定位音频
音频播放失败：退回无声播放
音频结束：推进下一帧
末帧结束：停止
```

### 但要注意这是"逻辑通过"，不是"听觉验收"

**播放器数据仍然来自 Mock JSON**，没有接 C 提供的真实音频 URL。

所以现在能确认的是：
- 换算公式对
- 状态机对

**不能确认的是**：
- 真实音频加载速度下的切换体验
- 音频和字幕的实际对齐
- 不同音频格式（mp3 / wav）的兼容

这些要等 C 的服务端音频就绪后联合验收。

---

## 六、需要你确认的三件事

**① `dropped_references` 要不要加**

我建议加（见第三节）。如果你认为 M2 不必，就记进已知问题清单，M3 再补。

**② `AudioReport` 的返回方式**

C 需要拿到它写 Trace。请在 `generate_audio()` 的返回值里带上，
不要只写到日志里。

**③ 播放器接真实音频的时机**

现在数据来自 Mock。什么时候切成真实 URL？
建议等 C 的 `/media/audio/*` 能访问之后，**用真实音频重跑一次播放器测试**，
不只是单元测试。

---

## 七、总结

这批 M2 工作可以接受，**不需要返工**。

做得最好的地方是**边界感**：

```
TTS 不碰 AccessKey，交给 C
存储不自己拼 URL，交给 C
Scene 不自己算时间轴顺序，用已有的三个方法
前端不重算 Claim 状态，消费后端字段
```

这四处都守住了自己该做的部分。

**下一阶段的重点不在 B**，而在：

```
C   持久化缓存、服务配置、AudioReport 进 Trace
A   未分析 Claim 的业务规则（Q1）
ABC 真实音频端到端联调
```

你的部分已经可以作为下一步的基础了。
