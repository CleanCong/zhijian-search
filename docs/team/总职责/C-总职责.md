# C · 后端、检索与系统集成 · 总职责

> 长期有效　｜　阶段任务见 `阶段二/C-阶段二任务书.md`
> 这份文档只回答一件事：**什么是 C 的活，什么不是。**

---

## 一、你负责什么

**一句话：让 A 和 B 的模块通过统一 API 跑起来，并且数据不丢。**

```
C 的产出不是"功能"，是"别人能用的底座"
  · A 的知识包要能存、能查、能交给 B
  · B 的前端要能通过接口拿到真实数据
  · 用户的问题要能变成一个可追踪的任务
```

C 是**系统集成负责人**，不是所有模块的代码代写人。

---

## 二、你的目录

```
backend/
├── api/
│   ├── routes/          health / generation / knowledge / discovery
│   ├── schemas/         response / generation（响应模型）
│   └── errors.py        错误码与异常处理器
│
├── services/
│   ├── task_service.py        任务状态机
│   ├── generation_service.py  生成编排
│   ├── store.py               对象存储门面
│   └── mock_data.py           假数据（离线开发用）
│
├── storage/
│   ├── database.py            SQLite 连接与建表
│   └── repositories/          task / package / script
│
├── retrieval/                 检索（已有，C 维护）
├── models/                    公共契约（C 维护，改动需三人确认）
└── main.py                    入口
```

**A 的 `evidence/` `knowledge/`、B 的 `generation/` 和 `frontend/` 不归你改。**

---

## 三、你对外只提供三个入口

```python
# ① 系统编排（前端调这个）
POST /api/v1/generations
GET  /api/v1/generations/{id}
GET  /api/v1/generations/{id}/result

# ② 知识包查询（B 用）
GET  /api/v1/packages/{id}

# ③ 任务状态（前端轮询用）
GET  /api/v1/generations/{id}
```

内部怎么实现随你，但**这三个的形状不能变**，变了要通知三方。

---

## 四、你不负责什么

| 不负责 | 谁负责 |
|---|---|
| Claim 抽取、关系判断、证据分析 | A |
| Script Generator、Depth Adapter、TTS 调用逻辑 | B |
| 前端页面、播放器、交互 | B |
| 公共 Schema 的业务语义 | 三人共同确认 |

**三条最容易越界的地方**：

1. **不要为了数据库方便改 Schema**
   比如"把 `qualifiers` 拆成单独表更好查"——那会让 A 的模型跟着变。

2. **不要在 API 路由里写业务逻辑**
   路由只做「校验 → 调 service → 返回」。算争议、拼脚本都该在 service 层或别人那一层。

3. **不要重写 A/B 的模块"顺手优化"**
   看到 `evidence_matcher` 有个地方能改好，先提 issue，别直接改。

---

## 五、三条资源约束（项目级，不能自己放宽）

详见 `../契约/CONSTRAINTS.md`。

```
知识构建 LLM 调用     ≤ 6 次（Planner 1 + Extractor 2 + Classifier 3）
Script 阶段           ≤ 3 次（含重试 6 次）
Python                3.10 为最低基线
```

预算是全局的，**C 在编排层要实现硬截断**，不能靠 A/B 自觉。

---

## 六、C 这个位置最容易犯的错

### ① 把"能跑"当成"能用"

阶段一的 API 全通、Mock 全链路、测试全绿——但数据在内存里，重启就没。

**能跑 ≠ 能用**。判断标准是："服务器重启后，用户还能查到他刚才的任务吗？"

### ② 为了类型好看而造第二套模型

`ApiResponse.data: Any` 很省事，但 OpenAPI 里就是空的 `{}`，前端拿到的类型没有约束力。

正确做法是定义具名响应模型（`GenerationResultData.package: KnowledgePackage`），
让 FastAPI 生成 `$ref`。

**代价是多写几十行模型，收益是 B 能在编译期发现字段不匹配。**

### ③ 在编排层偷偷兜底

A 的包不完整、B 的脚本失败，编排层很容易写成"出错了就用默认值"。

**但那会让错误消失，而不是被修复。**
该失败就失败，该 `partial_failed` 就标记，不要假装成功。

### ④ 忘了 Trace

一次任务跑了 20 秒、调了 4 次 LLM、截断了 44 对候选——
如果这些不记录，用户问"为什么这条没证据"时无法回答。

**Trace 不是调试工具，是产品的可解释性。**

---

## 七、每日交付什么

| 交付 | 形式 |
|---|---|
| 代码 | 推自己的分支 |
| 测试 | `pytest` 输出 |
| 接口样例 | 一次真实请求的 request / response |
| 库状态 | 关键表的记录数或一条查询结果 |

**每天 15 分钟同步回答**：

1. 今天完成了什么？
2. 接口有没有变？（变了要立刻通知 A/B）
3. 有没有卡住别人？
4. 明天需要谁给什么？
