# 给 B：真实音频样本与接口变更

> 2026-12-03　｜　对应提交：CosyVoice 接入 + 超时口径 + Trace 逐帧
> 状态：真实音频已可用，1d/1e/1f 所需的依赖都在这里

---

## 一、可以直接用的真实音频样本

```
URL        http://127.0.0.1:8000/media/audio/tts_6b54c1cf1299932b.mp3
时长       50616 ms（50.6 秒）
格式       MP3 / 24kHz / 单声道 / 160kbps
体积       988 KB
```

**验证过的**：

```
GET            200  audio/mpeg
Range 0-99     206  bytes 0-99/1012411
Accept-Ranges  bytes
```

**这段足够做 1e（五种播放控制）**，不用等三种长度的完整 PoC。
50 秒也够测长音频，不用自己造假音频了。

---

## 二、1f 失败隔离：现在就能做

不用等真实供应商的失败。造一个坏 URL 就行：

```
① 跑一次任务拿到 script
② 找到某一帧，把它的 audio_url 改成一个不存在的路径
   比如 /media/audio/tts_does_not_exist.mp3
③ 前端拉这个任务
④ 期望：这一帧显示「加载失败」，第 1、3、4 帧照常播放
⑤ 期望：整体不卡死，不阻塞后续帧
```

**这个测的是 AudioManager 的失败隔离能力**，跟音频从哪来无关。
真实供应商的失败场景要等偶发，Mock 注入更快更可控。

如果你需要我提供"已经注入好失败帧"的固定任务，说一声，我造一个存库里。

---

## 三、接口变更（三项）

### 3.1 `AudioStoreError.retryable` 已加

按你的建议，现在每类错误都有明确的 `retryable`：

| 错误 | retryable | 理由 |
|---|---|---|
| 音频格式不支持 | `False` | 重试一百次还是不支持 |
| 音频超过 5MB | `False` | 同一个音频重试还是超限 |
| 音频内容为空 | `False` | 供应商返回空，重试也一样 |
| 磁盘写入失败 | `True` | 磁盘满/权限/锁，换个时候可能好 |
| 下载失败 | `True` | 网络抖动 |
| 没有 bytes 也没有 URL | `False` | 数据本身不对 |

**你的兜底逻辑可以保留**：

```ts
const retryable = getattr(exc, "retryable", True)   // 现在会拿到真实值
```

但不会再有「格式不支持被重试三次」的情况了。

### 3.2 超时口径统一（原来 120s，现在 60/30）

```python
SYNTH_TIMEOUT = 60      # 合成（原来 120）
DOWNLOAD_TIMEOUT = 30   # 下载（原来 120）
```

**定这两个数的依据**：

```
合成   270 字 → 50 秒音频，实测 35 秒。60 秒够，超了就是异常
下载   平台内网 OSS，1MB 正常 1-2 秒。30 秒下不了就是出问题
```

**你之前文档里写 30 秒，现在对上了**（下载 30s）。

整体预算：

```
单帧     合成 60 + 下载 30 = 90s
重试     2 次 → 单帧最多 180s
5 帧任务 正常 40-60s，最坏 15 分钟（有上限，不会无限拖）
```

### 3.3 Trace 加了逐帧音频信息

`generating_audio` 的 `stage_detail` 从 2 个字段扩到完整记录：

```json
{
  "audio_mode": "real",
  "status": "completed",
  "adapter": "cosyvoice",
  "succeeded": 4,
  "cached": 0,
  "skipped": 0,
  "failed": 0,
  "total_duration_ms": 33048,
  "scenes": [
    {
      "order": 0,
      "outcome": "synthesized",
      "attempts": 1,
      "audio_id": "tts_25b3c6ee52fe047d",
      "duration_ms": 7896,
      "error": null
    }
  ]
}
```

**排查时间轴错位时，现在能分清三种原因**：

```
duration_ms 对不上 Scene 的 end_ms   → 供应商时长问题
outcome = "failed" + error 有值      → 合成或存储问题
duration_ms 对得上但播放位置偏        → 播放器问题
```

---

## 四、一个需要你知道的事实

**供应商不返回时长。**

```
CosyVoice 响应里没有 duration 字段
只有 output.audio.url 和 usage.characters
```

所以 `SynthesizedAudio.duration_ms` 是**我们自己从音频字节算出来的**：

```
MP3   逐帧累加（按 MPEG 版本选比特率表）
WAV   按文件大小（流式头不可信）
```

**准确性验证**：三种长度交叉验证，按大小算和按帧算的结果完全一致，
且码率恒定 160kbps、语速稳定 5.3-5.6 字/秒。

```
短句 28 字  → 5.33s
中段 97 字  → 17.26s
长文 270 字 → 50.62s
```

**结论：`Scene.audio_duration_ms` 是可信的，可以直接用它对齐。**

---

## 五、你的 1d 现在可以开始了

之前卡在"不知道供应商时长准不准"，现在有结论了：

```
供应商不报时长 → 我们自己算 → 三长度交叉验证一致 → 可信
```

**所以你的时间轴方案不用等额外数据了**，直接用 `audio_duration_ms` 对齐。

如果实测发现某帧偏差超过 100ms，把 task_id 给我，我从 Trace 的
`scenes[].duration_ms` 看是哪个环节的问题。

---

## 六、还需要我做什么

```
[✓] 真实音频样本（50 秒，平台 URL，Range 正常）
[✓] 失败注入方法（改 audio_url 即可）
[✓] 超时口径统一
[✓] AudioStoreError.retryable
[✓] Trace 逐帧字段
[ ] 需要"已注入失败帧的固定任务"的话，告诉我
```

**没有其他阻塞了。** 1d/1e/1f 都可以开始。
