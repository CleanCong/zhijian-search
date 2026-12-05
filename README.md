# Vibe 科普大赏

把一个问题讲清楚——不是给一堆链接，而是给一份**有依据、能追溯、有争议就直说**的科普内容。

用户问「为什么飞机那么重却能飞起来」，系统去检索真实材料、抽取出可判断真假的命题、判断每条命题被哪些材料支持或反驳，然后生成一段能播放的讲解，每个说法都能点开看来源。

---

## 当前状态

**阶段、测试基线与遗留事项以 [`docs/team/README.md`](docs/team/README.md) 为唯一来源**，
本文件不重复维护这些数字（重复写在多处必然有两处忘改）。

```
最新归档    docs/team/最终交付归档.md
状态        技术验收通过，进入正式归档
Schema      v1.0 冻结
```

已知限制与未覆盖项（inference 公网路径、生产级 TLS 未具备、仅邀请码访问控制等）在归档第六节披露。
内测阶段的实际入口为自签 HTTPS + 邀请码，见归档第十三节（H4）。

---

## 快速开始

```bash
# 后端
cd backend
pip install -r requirements-dev.txt
uvicorn main:app --reload --port 8000

# 前端（另开终端）
cd frontend
npm install
npm run dev             # http://localhost:5173
```

后端默认跑 mock 模式（假数据，不调外部服务），用于前端开发和测试。

跑真实链路：

```bash
PIPELINE_MODE=real uvicorn main:app --port 8000
```

需要配置知乎 CLI 和 DeepSeek Key，见 [`deploy/README.md`](deploy/README.md)。

---

## 这个产品在意什么

**不是"讲得多"，是"讲得准"。**

系统内部区分四种证据状态，界面上必须如实展示：

| 状态 | 含义 |
|---|---|
| `supported` | 多个独立来源支持，无反驳 |
| `partially_supported` | 只有单一来源支持 |
| `disputed` | 存在独立的反驳 |
| `insufficient` | 没有找到有效证据 |

**还有第五种，是别的产品不会做的**：`分析未完成`——
候选证据因为预算限制没查完，不能显示成"查了但证据不足"。

这条线贯穿整个设计：宁可说"我不知道"，不可说"我查过了，就是这样"。

---

## 架构

```
用户提问
  → Query Planner        拆成多个子查询，指定每个该搜知乎还是全网
  → 多源检索              知乎 + 全网，去重合并
  → Claim 抽取            拆成可判断真假的原子命题
  → 关系判断              每条命题被哪些材料支持/反驳/补充
  → KnowledgePackage     带证据状态、争议、共识、未解问题
  → Script Generator     转成可播放的讲解脚本（三档深度）
  → TTS + 播放器          音频与字幕同步
```

### 目录

```
backend/      后端：接口 / 编排 / 检索 / 知识构建 / 持久化
frontend/     前端：React + Vite + TypeScript
data/         数据：raw/day1（真实材料）· mock（假数据）· samples（包样例）
docs/         文档：team/（正式）· design/（历史参考）
deploy/       部署配置与说明
progress/     各成员的交付记录
archive/      历史归档（旧方案产物，不参与当前产品）
```

后端结构见 [`backend/README.md`](backend/README.md)。

---

## 文档从哪读

| 想了解 | 读 |
|---|---|
| 项目分几个阶段、怎么评审 | [`docs/team/项目总体规划.md`](docs/team/项目总体规划.md) |
| 当前阶段要做什么 | [`docs/team/阶段二/`](docs/team/阶段二/README.md) |
| 数据契约（字段定义） | [`docs/team/契约/CONTRACTS.md`](docs/team/契约/CONTRACTS.md) |
| 资源约束（LLM 预算等） | [`docs/team/契约/CONSTRAINTS.md`](docs/team/契约/CONSTRAINTS.md) |
| 已知问题 | [`docs/team/已知问题清单.md`](docs/team/已知问题清单.md) |
| 怎么部署 | [`deploy/README.md`](deploy/README.md) |
| 接口长什么样 | 起后端后看 `/docs` |

**团队文档入口**：[`docs/team/README.md`](docs/team/README.md)

---

## 开发约定

```bash
cd backend && python -m pytest tests -q     # 必须全绿才能合并
```

- 一人一分支，不直接推 main
- 契约改字段需三人确认
- 发现问题记进 [`已知问题清单`](docs/team/已知问题清单.md)，不要只写在聊天里

---

## 历史：这个仓库的前身

这个仓库最早是「知鉴 Search」——一个把知乎上各说各话的经验压成决策卡片的搜索聚合工具，参加过 2026 年 11 月的比赛。

它和当前产品是**两条完全不同的技术路线**：

```
旧：五阶段检索（改写 → 多路召回 → 去重 → 时效 → 质检）→ 归并成三段卡片
新：知识构建（抽取 → 关系判断 → 证据状态）→ 讲解脚本 → 音视频
```

旧方案的代码、文档、原型、PRD、部署记录全部归档在 [`archive/`](archive/README.md)，
**不参与当前产品，也不应被重新接入**。

只有想查「以前是怎么做的」时才需要看。
