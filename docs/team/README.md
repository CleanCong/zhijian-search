# 三人分工任务书

> 生效 2026-11-29　｜　维护人：C

## 先读哪份

| 你是 | 先读 | 再读 |
|---|---|---|
| **A**（知识提取与组织） | [`CONTRACTS.md`](./CONTRACTS.md) 第 2 节 · [`CONSTRAINTS.md`](./CONSTRAINTS.md) | [`A-任务书.md`](./A-任务书.md) |
| **B**（内容生成与前端） | [`CONTRACTS.md`](./CONTRACTS.md) 第 2.4–2.5 节 · [`CONSTRAINTS.md`](./CONSTRAINTS.md) | [`B-阶段二任务书.md`](./B-阶段二任务书.md)（当前执行依据）<br>总职责见 [`B-任务书.md`](./B-任务书.md) |
| **C**（后端与集成） | 全部 | — |

**`CONTRACTS.md` 是唯一真相源，不分成两份。**
如果 A 和 B 各存一份契约，改字段时必然漏改一处——这正是这份规范要避免的事。

## 文档清单

**公共（三人共用）**

```
CONTRACTS.md          数据契约、ID 规范、Git 规则、验收标准  ← 改字段需三人确认
CONSTRAINTS.md        TTS 选型、LLM 预算、Python 3.10 基线   ← 项目级硬上限
```

**A 线**

```
A-任务书.md            职责边界、10 个任务、开发顺序
A-集成验收报告.md      A1/A2/Matcher 回归基线（v1.1）
```

**B 线（三层结构）**

```
B-任务书.md            总体职责与工作范围（仍然有效）
B-阶段一交付报告.md    阶段一做了什么、留下什么问题（历史记录，不覆盖）
B-阶段二任务书.md      ★ 当前执行依据：F1–F5 + B6–B10
```

**C 线**

```
frontend-setup.md      前端脚手架配置
```

## B 线的三层关系

| 文档 | 定位 | 什么时候看 |
|---|---|---|
| `B-任务书.md` | 职责边界 | 判断"这活是不是我的" |
| `B-阶段一交付报告.md` | 历史 | 想知道阶段一留了什么坑 |
| `B-阶段二任务书.md` | 执行依据 | **每天开工看这个** |

**冲突时**：先找 A、C 确认，不允许单方面改公共契约。阶段二任务书没列出的职责**不自动取消**。

## 三条铁律

1. **不重复实现对方的模块。** A 不做检索，B 不做 Claim，C 不重写 A/B 的业务逻辑。
2. **只通过公共 Schema 交接。** 任何人不得在自己目录里另定义一套相似模型。
3. **先过测试再合并。** `cd backend && python -m pytest tests -q` 必须全绿。

## 当前基线（开工前请自行确认）

```
测试基线：114 passed
已有模块：backend/models/、retrieval/、evidence/（详见 CONTRACTS 第 8 节）
未实现：claim_extractor(A)、script_generator(B)、api/storage(C)
```

## 技术栈（2026-11-29 最终确认）

| 层 | 选型 |
|---|---|
| 前端 | **React 18 + Vite + TypeScript** |
| 后端 | FastAPI + Pydantic |
| 数据库 | SQLite（WAL） |
| LLM | DeepSeek |
| 部署 | 阿里云 ECS + systemd |

## 三条资源硬上限（详见 CONSTRAINTS.md）

| 约束 | 数字 | 谁负责 |
|---|---|---|
| **LLM 调用** | 单次生成 **≤6 次**（Planner 1 + Extractor 2 + Classifier 3） | A 执行，C 记 Trace |
| **TTS** | 阿里云 CosyVoice v3-flash，Adapter 解耦 | B |
| **Python** | 3.10 为最低基线，合并前必须过 | C 建环境 |

突破任一项都要三人确认，不允许"先做，集成时再说"。

## 三条工程约定

| 约定 | 原因 |
|---|---|
| TS 类型从 OpenAPI 生成，不手工维护 | 手写一套 interface = 第二个真相源，后端改字段前端编译不报错 |
| C 分担前端脚手架（API client / 类型生成 / proxy / 生产挂载） | B 的活变重了，不分工会成为唯一瓶颈 |
| 生产由 FastAPI 挂载 `frontend/dist`，MVP 不用 react-router | 一个端口，无跨域；上路由就要处理 SPA fallback |

## 一处目录约定

公共模型沿用 `backend/models/`，不按原计划改名为 `schemas/`——避免大规模改 import。

## 每日同步（15 分钟）

每人回答四个问题：

1. 今天完成了什么？
2. 输出接口有没有变？
3. 有没有卡住别人？
4. 明天需要谁给什么？

**改了公共契约必须当天通知另外两人**，不能等集成时才发现。
