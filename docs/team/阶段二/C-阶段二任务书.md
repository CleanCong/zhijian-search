# C · 阶段二任务书

> 版本 v1.0　｜　所属阶段二　｜　负责人 C
> 上级文档：`阶段二总任务书.md`

## 一、阶段目标

> **建立稳定的任务管理、KnowledgePackage 持久化、API 和服务编排能力，让 A 的分析结果可靠保存，让 B 通过真实 API 获取使用。**

C 不重写 A 的知识分析逻辑，也不重写 B 的 Script Generator 和前端。

---

## 二、任务分解

### C2-1 · 公共 Schema 与 OpenAPI（P0 / M0–M1）

1. 维护公共 Schema 和 OpenAPI
2. 检查 API 请求响应与 Pydantic 模型一致
3. 提供前端类型生成入口
4. 记录 Schema 版本
5. 公共字段和枚举变更执行三方确认
6. **不擅自修改 Claim/Evidence 语义**

**验收**：前端能生成类型 / 关键响应结构明确 / Schema 与实际 API 一致

> 已知问题：`GenerationResult.package` 和 `script` 在 OpenAPI 里是 `unknown`。
> M0 要把这两个字段的具体类型确定下来，否则前端拿到的类型没有约束力。

---

### C2-2 · SQLite 与 Repository（P0 / M1）

1. SQLite 持久化基础（WAL）
2. Repository 访问层
3. 任务数据存取
4. KnowledgePackage 存取
5. **业务模块不直接操作数据库**
6. 明确数据版本与序列化规则
7. 处理数据库异常

**验收**

- [ ] 重启服务后数据可读
- [ ] 包能完整序列化/反序列化
- [ ] 数据访问不侵入 A/B 业务

**注意**：存储层不得改变 A 的业务语义。存进去什么，读出来还是什么。

---

### C2-3 · 任务状态管理（P0 / M1）

1. 任务创建
2. 状态查询
3. 明确状态使用规则
4. 保存错误信息和 `request_id`
5. 记录阶段与进度
6. 失败状态可查
7. **避免重复请求造成重复任务**

**状态机**（已在阶段一实现，本阶段落库）

```
queued → retrieving → extracting → building_knowledge
      → generating_script → generating_audio → completed
                                              ↘ partial_failed
                                              ↘ failed
      ↘ cancelled
```

---

### C2-4 · KnowledgePackage 存储与读取（P0 / M1）

1. 提供保存入口
2. 按 task 或 package_id 查询
3. 保存 `schema_version`
4. 保存构建状态和时间
5. **验证存储前后的 JSON 一致性**
6. 不在存储层改变 A 的业务语义

**验收**：A 的输出能完整保存 / B 能通过 API 获取完整对象 / Claim、Evidence、关系、争议都不丢

---

### C2-5 · 缓存机制（P1 / M1–M2）

1. 任务级缓存
2. KnowledgePackage 复用
3. B 的 Script/Depth 按 `package_id + depth` 缓存
4. **缓存键包含版本信息**
5. **避免不同输入错误命中同一缓存**
6. 明确失效策略
7. 记录命中和未命中

**验收**

- [ ] 深度切换不重复检索和知识分析
- [ ] 相同有效输入能复用
- [ ] 缓存不跨版本错误复用

> 缓存键必须含 `plan_version` / `schema_version` / prompt 版本。
> 改 prompt 不换键，会命中旧结果——这是最隐蔽的 bug。

---

### C2-6 · Trace 与预算记录（P1 / M1–M2）

**要记录的七项**

```
各阶段执行情况
检索调用次数和渠道
Matcher 候选数 / 已分析数 / pending 数
LLM 调用次数和耗时
缓存命中情况
错误和降级原因
可通过 request_id 或 task_id 追踪
```

**验收**

- [ ] 能解释一次任务的主要执行过程
- [ ] 预算约束可验证
- [ ] **pending 与 analyzed 数量关系正确**

> 最后这条是硬指标：`analyzed + deferred == total`，
> 且 `sum(relation_counts) == analyzed`。A 那边已经有两层测试守住，
> C 这边存 Trace 时也要保持同样的口径，不能把 pending 算进关系分布。

---

### C2-7 · 检索与服务编排（P1 / M2）

1. 整合现有 Query Planner 与 Retrieval
2. 串联 Normalizer → Claim Extractor → Matcher → KnowledgeBuilder
3. 保持模块边界
4. 支持阶段失败和错误传播
5. 支持任务进度更新
6. 支持预算耗尽的明确降级
7. **不重复实现 A 的知识分析模块**

**验收**：统一入口能触发知识构建 / 状态与实际执行一致 / 预算耗尽有可解释结果

---

### C2-8 · 生成服务集成（P1 / M2）

1. 为 B 的 Script Generator 提供后端调用入口
2. 管理 Script 和 Scene 的保存读取
3. **接入 TTS 服务**
4. 保存音频地址和元数据
5. 管理生成阶段状态
6. 处理生成失败和重试
7. **不重写 B 的生成业务逻辑**

#### TTS 的职责边界（需要三方确认）

| 事项 | 负责 |
|---|---|
| `tts_adapter.py` 的调用逻辑、分段策略 | **B** |
| 阿里云账号、AccessKey 配置 | **C** |
| 音频文件存储（本地 / COS） | **C** |
| 前端可访问的 URL 生成 | **C** |
| 合成失败重试策略 | **B 定策略，C 提供重试基础设施** |

> 这条与 `契约/CONSTRAINTS.md` 第 1 节的关系：
> 那里写的是"B 负责 TTS Adapter"，这里补充"C 负责账号、存储、URL"。
> **不冲突，是分层**：B 写调用代码，C 提供运行条件。

---

### C2-9 · 真实全链路与部署（P0 / M3）

1. 统一任务创建入口
2. 任务状态查询
3. KnowledgePackage 查询
4. Script 查询
5. 前后端真实接口联调
6. 部署配置检查
7. **验证重启、失败、恢复场景**
8. 形成可重复运行的端到端测试

**验收**

- [ ] 真实 API 全链路通过
- [ ] 重启后任务和包仍可读
- [ ] 失败任务有可追踪信息
- [ ] 部署说明可复现

---

## 三、与 A / B 的交接

### 从 A 获取

包构建入口 · Schema v1.0 对象 · 成功失败状态 · 质量校验结果 · 测试用 JSON 样例

**C 负责保存和提供读取，不得改变 A 的 Claim/Evidence 关系和状态。**

### 向 B 提供

任务创建与状态 API · 包查询 API · Script/Scene 存取 API · TTS 服务调用接口 · OpenAPI 文档 · TS 类型生成方式

---

## 四、节奏

| 里程碑 | 内容 |
|---|---|
| M0 | API 与 Schema 盘点 · 存储与任务状态设计 · 与 A/B 确认交接契约 |
| M1 | SQLite · Repository · 任务状态 · 包存取 · OpenAPI 与类型生成 |
| M2 | 缓存 · Trace · 服务编排 · Script/Scene/TTS 集成 |
| M3 | 真实全链路 · 部署 · 错误恢复 · 端到端验收 |

---

## 五、验收标准

- [ ] SQLite 持久化正常
- [ ] Repository 边界清晰
- [ ] 任务状态流转正确
- [ ] 包存取完整
- [ ] OpenAPI 与实际响应一致
- [ ] TS 类型可生成
- [ ] 缓存复用和失效正确
- [ ] Trace 能解释任务执行过程
- [ ] 检索预算可追踪
- [ ] Script/Scene/音频元数据可保存
- [ ] 真实 API 全链路通过
- [ ] 服务部署与重启正常

---

## 六、禁止事项

```
不得重写 A 的 Claim Extractor / Matcher / Conflict Detector
不得重写 B 的 Script Generator / Depth Adapter / 播放器
不得为数据库方便改变公共 Schema 语义
不得把业务逻辑塞进 API 路由
不得让前端直接访问数据库或 LLM
不得让生产流程依赖 Mock
不得未经三方确认修改公共契约
```
