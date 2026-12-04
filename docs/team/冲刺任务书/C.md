# C · 最终交付冲刺任务书

> 负责：后端集成、部署与最终交付　｜　最终集成负责人　｜　周期：Day 1–Day 2
> 原则：**把 A/B 的模块真正组合成能在目标环境跑起来的产品**

## 一、目标

负责后端、API、任务编排、存储、配置、Trace、部署与 ABC 全链路集成。

本阶段不加复杂后端功能，重点是集成、环境验证、阻塞修复和最终部署。

## 二、任务

### C-1 M3 正式收尾（P0）

```
1. 确认 A/B/C 三方交付状态
2. 完成 ABC 联合签认
3. 更新阶段进度总览
4. M3 标记功能完成并归档
5. 检索相关性优化保留为技术债
6. M2 密钥轮换保留为独立遗留，不误标完成
```

### C-2 后端 API 与服务集成（P0）

模块：Generation / KnowledgePackage / Package Question / QuestionAnswerService /
PackageQuestionRetriever / QuestionTraceService / Audio / Task 状态 / Cache / Storage。

验证：

```
1. 生成任务能创建、执行、返回结果
2. KnowledgePackage 能正确传给 Script Generator
3. A 的包内检索被正确调用
4. 追问接口返回 answer / grounding / evidence_ids / claim_ids
5. grounding 由确定性规则判定，不由模型决定
6. Evidence / Claim ID 属于当前 Package
7. refutes 不作为支持性 Evidence 返回
8. Trace 记录支持、反驳、背景 Evidence
9. unknown 场景正常降级
10. 缓存命中不丢必要字段
```

### C-3 配置与密钥（P0）

```
DASHSCOPE_API_KEY / LLM 供应商 / TTS Provider / TTS_VOICE_ID
DIALOGUE_ENABLED / LLM_DISABLED / TTS_ENABLED / VITE_API_TARGET
```

要求：启动时正确加载、Provider 能初始化、缺配置有明确报错、
开关与演示要求一致、日志/响应/前端不暴露密钥、部署用 Key 已确认有效。

> **程序能读到非空 Key ≠ 供应商认证成功 ≠ 密钥轮换完成。**
> M2 轮换状态单独确认，没完成就如实记为未完成。

### C-4 音频存储与访问（P0）

```
合成 → 下载 → 格式识别 → 时长检查 → 存储 → 平台 URL → 浏览器播放
```

重点：

```
不暴露供应商临时 URL
平台音频 URL 可访问，GET 正常
Range 请求正常，支持 206
格式与 Content-Type 一致
单帧失败不导致整任务崩溃
下载/合成超时预算合理
失败保留清晰错误信息
```

不重写已通过的 TTS Provider 与 AudioStore。

### C-5 完整端到端（P0）

至少一次真实问题跑完整链路：

```
提问 → 检索规划 → 多源检索 → Claim/Evidence 提取 → 关系分析
→ 知识包 → Script/Scene → TTS → 前端播放 → 包内追问
→ grounding 判定 → Trace 记录
```

检查：每环节有真实输入输出、上下游数据传递正确、Task 状态与实际一致、
completed / partial_failed / failed 不混用、warnings 与 notes 不混用、
缓存命中与正常生成都返回完整结果、失败能定位到模块。

### C-6 部署环境（P0）

```
依赖完整 / 环境变量正确 / 数据库与存储可写 / 后端能启动
前端能连后端 / 音频目录可读 / 路由正常 / 重启后数据可用 / 跑一次真实任务
```

没有独立环境时，至少从**干净进程 + 明确配置 + 清晰启动步骤**验证，
不能只依赖开发期间遗留的运行状态。

### C-7 Trace 与问题定位（P1）

Trace 要能回答：执行了哪些步骤、哪些渠道检索成功、提取了哪些 Claim、
采用了哪些 Evidence、追问依据了哪些 ID、grounding 为什么是这三类之一、
是否发生降级、音频是否合成成功。

不要求新平台，只要求现有 Trace 足以定位主要问题。

### C-8 文档与归档（P1）

阶段总览 / M3 归档 / 部署说明 / 测试结果 / 已知问题与技术债 /
M2 密钥状态 / 演示操作说明。

**测试结果必须标明来源**：实际运行、团队报告、还是历史验收，不混为一谈。

## 三、验收标准

```
1. 后端能在目标环境正常启动
2. 生成任务能完成
3. 知识包与脚本能正确传递
4. 真实音频能存储与访问
5. 包内追问正常
6. 三态判定符合规则
7. Trace 能记录必要依据
8. ABC 完整主流程真实运行
9. 配置与密钥状态明确
10. 部署、测试、归档文档齐全
```

## 四、禁止

```
不新增复杂业务功能
不重新设计 Schema v1.0
不重写 A 的知识分析模块
不重写 B 的 Script Generator 与播放器
不重新实现已通过的 TTS Provider
不为测试通过而绕过业务校验
不把 Key 非空当作轮换完成
不把开发环境成功当作部署验收通过
```

## 五、交付

可运行后端 + ABC 集成结果 + 部署验证记录 + 最终 Trace 与测试结果 +
M3 归档与总览更新 + 可用于演示的运行环境。

**C 对「系统能否稳定运行和完成演示」负责。**
