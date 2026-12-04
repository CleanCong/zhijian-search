# 交付冲刺 · C 侧部署与链路验证记录

> 日期：2026-12-05　｜　范围：C-3 配置与密钥、C-4 音频、C-5 端到端、C-6 部署、C-7 Trace
> 环境：干净进程启动，`PIPELINE_MODE=real`、`TTS_ENABLED=1`、`DIALOGUE_ENABLED=1`

## 一、一次真实任务（C-5）

```
任务      task_36fb3e94
问题      猫为什么喜欢钻纸箱
状态      completed（warnings 空、errors 空）
耗时      ~58s（检索 22s / 抽取 / 构建 / 音频 26s）
镜头      7 个
音频      5 帧真实合成 + 2 帧缓存命中，0 失败，总时长 76.7s
知识包    kp_6407973743，26 条 Claim，8 条 Glossary
```

notes 里的两条值得记：

```
查询计划由规则生成（LLM 未返回）   → 规划降级，仍跑通
cl_b1_00x: 5-7 条关系未采纳         → Matcher 预算未覆盖，见第四节
```

## 二、音频链路（C-4）

```
URL        /media/audio/tts_1a3a60187718af88.mp3   ← 平台地址，非供应商临时 URL
GET        200  audio/mpeg  accept-ranges: bytes  356251 字节
Range      206  content-range: bytes 0-1023/356251
时间轴     scene_001 0-17808 / scene_002 17808-26904 / scene_003 26904-33768（首尾相接）
```

顺带修的一处语义问题：缺失音频原来返回 `200 + JSON`，`<audio>` 会把 JSON 当音频解码，
监控也看不出 404。现在 `/media/audio` 保留真实状态码，API 侧仍是统一 200 信封。

## 三、重启持久化（C-6）

```
重启前  建任务 → completed → 记录 task_id / package_id / audio_url
重启后  GET /generations/{id}      completed
        GET /result                 package kp_6407973743，7 scenes
        GET /packages/{id}          26 claims / glossary 8
        GET /media/audio/...mp3     200 audio/mpeg 356251 字节
```

也就是说演示现场重启服务，任务、知识包、音频都还能读回来。

## 四、配置与密钥（C-3）

```
health.features   generations/packages/dialogue/tts/frontend/audio 全 true
日志泄露          srv8035.log 中无 sk- 片段
响应泄露          /health 响应无 key/secret 字段
Provider          adapter=cosyvoice，真实合成成功
```

**密钥状态要说清**：真实合成成功，说明当前 Key **有效可用**；
但「是否已完成轮换」是凭证管理动作，不是程序能证明的事。
本条仍记为**待负责人确认**，不写成已完成。

## 五、Trace 可解释性（C-7）

`/generations/{id}/trace` 逐阶段有 detail：

```
building_knowledge  {claims, evidence, relations, controversies, partially_supported, disputed}
generating_audio    {audio_mode: real, adapter: cosyvoice, succeeded: 5, cached: 2, failed: 0,
                     total_duration_ms: 76728, scenes:[{order, outcome, audio_id, duration_ms, error}]}
```

足以回答：音频是合成还是缓存、哪一帧失败、耗时多少、知识包规模多大。

**注意一处接口差异**：`/result` 里的 `trace` 只是阶段与状态，不含 detail；
要看 detail 必须调 `/trace`。演示排查时按这个走，别在 `/result` 里找。

## 六、包内追问（三态）

```
猫为什么喜欢钻纸箱       evidence  6 条 evidence / 3 条 claim
猫在纸箱里会觉得更安全吗  evidence  1 / 1
猫一天要睡多久           unknown   两个列表为空
```

inference 在真实包里没有自然触发（关系大多被采信），
确定性证据在 `M3-C-集成验收记录.md` 第五节（浏览器 5/5）。

## 七、发现的问题（不阻塞，需 A 知悉）

```
1. Matcher 预算未覆盖：每个 Claim 有 5-7 条关系标为「未采纳（待复核或已排除）」，
   计入 notes 但未计入状态。这是已有的 Q1 预算问题，不是本次回归引入。
   演示不影响，但如果受众追问「证据是不是都看了」，答案是否定的。

2. 音频去重按内容哈希：scene_004/005/006 共用同一 audio_url。
   播放正常，时间轴按各帧 audio_duration_ms 独立计算，不是缺陷。
```

## 八、结论

```
C-3 配置      通过（开关正确、无密钥泄露）
C-4 音频      通过（合成 / 存储 / 平台 URL / 206 / 重启可读）
C-5 端到端    通过（一次真实任务全链路 completed）
C-6 部署      通过（干净进程启动 + 重启持久化）
C-7 Trace     通过（detail 足以定位）
密钥轮换      待负责人确认（当前 Key 有效不等于已轮换）
```

**未做**：目标服务器部署（暂无独立环境）、前端浏览器回归（B 的 H3）。
