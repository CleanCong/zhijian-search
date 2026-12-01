# C · 阶段一交付报告

> 记录时间 2026-12-01　｜　对应阶段：阶段一（基础能力与契约建立）
> 定位：**历史记录，不覆盖**。阶段二的活见 `../阶段二/C-阶段二任务书.md`

---

## 一、交付概要

阶段一 C 的目标是"提供基础 API，让 A 和 B 能按契约协作"。

**结论：接口层完成，数据层没做。**

| 能力 | 状态 | 说明 |
|---|---|---|
| FastAPI 骨架 | ✅ | 新 `main.py`，旧的 `/api/search` 已移除 |
| 统一响应格式 | ✅ | `{success, data, error, request_id}`，三类异常都抹平 |
| 任务状态机 | ✅ | 五阶段 + 取消，内存实现 |
| 生成编排 | ✅ | 后台线程跑，接口立即返回 `task_id` |
| Mock 全链路 | ✅ | 创建 → 轮询 → 取结果 → 切深度，4 秒跑通 |
| **数据持久化** | ❌ | 全在内存，重启就丢（M1 补） |
| **真实检索** | ❌ | 用假数据（M1 补） |
| **Trace** | ❌ | 只有阶段耗时，没有预算和统计（M1 补） |
| **OpenAPI 完整** | 🔶 | 有 10 个接口，但响应结构是空的（M0 修） |

---

## 二、实际产物

### 接口（10 个）

```
GET    /api/v1/health
POST   /api/v1/generations
GET    /api/v1/generations/{id}
GET    /api/v1/generations/{id}/result
POST   /api/v1/generations/{id}/script
DELETE /api/v1/generations/{id}
GET    /api/v1/packages/{id}
GET    /api/v1/packages/{id}/related
POST   /api/v1/packages/{id}/questions     （占位）
GET    /api/v1/discovery/hot               （占位）
```

### 代码

```
backend/api/
├── schemas/response.py     统一响应 + 请求模型
├── errors.py               11 个错误码 + 三类异常处理器
└── routes/                 health / generation / knowledge / discovery

backend/services/
├── task_service.py         状态机（五阶段 + 取消 + 幂等）
├── generation_service.py   编排（后台线程 + 每阶段检查取消）
├── mock_data.py            假知识包 + 三档假脚本
└── store.py                对象存储门面

backend/main.py             新入口，request_id 中间件 + CORS + 静态挂载
```

### 测试

```
tests/test_api.py    17 个用例
  基础：health / request_id 双处一致 / openapi 可访问
  错误：404 / 422 / 非法 depth / 任务不存在，四种都统一形状
  链路：创建 → 轮询 → 结果 → 切深度 → 取消
  契约：schema_version=1.0、order 连续、disputed→low、
       三档旁白不同、切同档命中缓存、关联问题标 source
```

---

## 三、三个刻意的决定

**① 统一响应不用 HTTP 状态码表达业务错误**

```json
{"success": false, "error": {"code": "TASK_NOT_FOUND", ...}, "request_id": "req_xxx"}
```

始终 200。理由：前端只需要判断 `success`，不用同时处理状态码和响应体两套逻辑。

框架级的 404/422 也在异常处理器里抹平了 —— **包括 `RequestValidationError`**，
它不是 `StarletteHTTPException` 子类，必须单独注册，否则前端会收到 `{"detail": [...]}`。

**② Mock 数据用 Pydantic 构造，不手写 dict**

```python
pkg = KnowledgePackage(...).finalize()
json.dump(pkg.model_dump(mode="json"), ...)
```

好处：假数据天然符合契约。B 拿它做播放器，等真数据到位直接替换，不用改代码。

**③ 切深度复用知识包**

`POST /generations/{id}/script` 按 `package_id + depth` 查缓存，不重新检索。
这是产品要求（三档不重复跑检索），也是测试项。

---

## 四、阶段一留下的坑（带入阶段二）

### P0 · OpenAPI 里响应结构是空的

```json
{"description": "Successful Response", "content": {"application/json": {"schema": {}}}}
```

根因：`ApiResponse.data` 声明为 `Any`，FastAPI 推断不出结构。

后果：B 跑 `gen:types` 生成后，`package` 是 `unknown`，访问 `pkg.claims` 不报错但也没约束。

**已经在 M0 修复**：定义了 `GenerationResultData` 等具名模型，36 个模型全注册，
`package` 变成 `$ref: KnowledgePackage`。

**当时的判断失误**：我以为"接口能返回数据"就够了，没意识到 OpenAPI 的空 schema
会让类型检查失效——而类型检查正是这套方案唯一能提前发现契约不一致的手段。

### P0 · 数据全在内存

重启即失。M1 已补 SQLite。

### P1 · 没有 Trace

只有阶段耗时，没有记录 LLM 调用次数、候选对数、pending 数。
用户问"为什么这条没证据"时无法回答。

M1 的 C2-6 补。

### P1 · 检索是假的

阶段一用 `mock_data.build_mock_package`。M1 已接真实检索（`PIPELINE_MODE=real`）。

---

## 五、阶段一的真实收获

不是"按时交付了 API"，而是**通过 Mock 全链路提前暴露了三处跨模块问题**：

```
① ApiResponse.data: Any
   → OpenAPI 空 schema → 前端类型失效
   （阶段一没发现，M0 才发现）

② scripts 表两个唯一约束
   → mock 的 script_id 固定，跑两次撞主键
   （M1 落库后才暴露）

③ pending 占位的 relation
   → 统计时把占位当成真实 mentions
   （A 那边先发现，C 这里也受影响）
```

**这三个问题在各自模块内都"测试通过"，只有拼起来才出现。**

这也是改成阶段制的理由：单看个人完成度，看不出交接会不会崩。

---

## 六、给阶段二的提醒

1. **落库之后要验证"重启可读"**，不是"写入成功"就算完
2. **OpenAPI 要保证每个接口都有 schema**，空 schema 等于没有类型
3. **Trace 从第一版就要记**，等出问题再补，历史数据就没了
4. **编排层不要偷偷兜底**，该失败就失败，`partial_failed` 要如实标记
