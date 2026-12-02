# archive · 历史归档

> 这里放的是**不再参与当前产品**的历史产物。
> 保留是为了可追溯，**不是为了让谁重新接入**。

---

## 归档原则

1. **只归档，不删除**。用 `git mv` 保留完整历史，任何时候都能翻出原始版本。
2. **不清理重复文件**。三个 `demo.html` 内容相同也全部保留——归档的目标是保存历史，不是做去重。
3. **归档前必须做引用核查**：Python import、脚本调用、动态导入、配置文件、自动化配置，五项都查。
4. **归档不等于废弃**。有些东西只是"当前主链路不用"，可能还有参考价值（见下文）。

---

## 目录说明

### 知鉴Search-原型/

「知鉴 Search」阶段的前端原型（2026-11-23）。

```
prototype/
├── index.html / demo.html / 知鉴-Search-演示.html   同一个演示页的三份拷贝
├── app.js / seed.js                                  交互逻辑与假数据
├── t2_1.png / t2_2.png / t2_3.png                    界面截图
└── _ref/v2-外部版本.html                              外部参考版本

docs-demo.html                      从 docs/ 归档的同名文件
backend-static-index.html           从 backend/static/ 归档的同一个页面
```

页面标题：「知鉴 · 把各说各话的经验，压成一张能下决定的卡片」

**现在是「Vibe 科普大赏」，产品定位已经从"搜索聚合"变成"知识讲解"，这套原型不代表当前设计。**

### 知鉴Search-PRD/

旧产品的 PRD v1.1 生成产物（2026-11-21）。

```
prd-v11-20261121/
├── sources/    PRD 快照与视图
├── stage1/     整理稿
├── stage2/     排版 HTML
├── stage3/     最终 docx
└── build_html.py
```

**旧产品的需求文档。新产品的定位和要求可能完全不同，不要拿它当依据。**

### 旧后端管线/

「知鉴 Search」阶段的后端实现（2026-11-23 ~ 11-24）。

```
pipeline.py     五阶段编排：改写 → 多路召回 → 去重 → 时效 → 质检 → 归并
cache.py        本地缓存，24 小时 TTL
filters.py      时效与质量过滤
llm.py          LLM 调用（旧版，已被 llm_client.py 取代）
merge.py        归并三桶 + 生成卡片
evaluate.py     评估脚本
_cache/         运行时缓存文件
README-旧版架构.md   旧的后端说明，描述了上面这些模块
```

**引用核查结果（2026-12-02）**：

```
这 6 个模块只互相引用，形成闭环：
  pipeline.py  → cache / filters / llm / merge
  evaluate.py  → filters

当前代码（api/ services/ storage/ evidence/ knowledge/）一个都不引用。
测试不引用。部署配置不引用。pyproject / requirements 不引用。
```

**不要重新接入。** 新的编排在 `services/generation_service.py`，
新的缓存在 `services/cache_service.py` + `storage/repositories/cache_repo.py`。

### 旧任务清单/

`tasks/` 下 A / B / C 三份 txt（2026-11-23），已被
[`docs/team/阶段二/`](../docs/team/阶段二/) 的正式任务书取代。

### 旧运维脚本/

`warmup.py`（2026-11-24）。

它调的是 `POST /api/search` —— **这个接口在阶段 0-2 已经删除**，
所以脚本已失效，不是"暂时不用"而是"跑不起来"。

如果要新的预热脚本，应该打 `/api/v1/generations`。

**没有归档的**：`scripts/run_prod.sh` 保留在 `scripts/`。
它只是注释里提到 `cache.py`，实际执行的是 `uvicorn main:app`，启动的是新服务。

---

## 归档时点

| 日期 | 内容 | 原因 |
|---|---|---|
| 2026-12-02 | 上述五个目录 | 项目从「知鉴 Search」转向「Vibe 科普大赏」，旧方案产物与当前架构分离 |

---

## 给后来的人

如果你在找某个功能：

| 想找 | 去哪 |
|---|---|
| 当前架构 | [`docs/team/项目总体规划.md`](../docs/team/项目总体规划.md) |
| 数据契约 | [`docs/team/契约/CONTRACTS.md`](../docs/team/契约/CONTRACTS.md) |
| 接口定义 | `http://localhost:8000/docs` 或 [`docs/team/阶段二/接口契约清单.md`](../docs/team/阶段二/接口契约清单.md) |
| 已知问题 | [`docs/team/已知问题清单.md`](../docs/team/已知问题清单.md) |

**只有当你要查"以前是怎么做的"时，才需要看 archive/。**
