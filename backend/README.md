# backend

> 当前正式文档在 [`docs/team/`](../docs/team/README.md)。
> 这份 README 只说明目录结构和启动方式，不重复契约内容。

## 启动

```bash
cd backend
pip install -r requirements-dev.txt
uvicorn main:app --reload --port 8000
```

首次启动会自动建库（`_data/app.db`，SQLite + WAL）。

```bash
python -m pytest tests -q
```

测试基线不写死在这里——数字会变，写死必然过期。
当前基线见 [`docs/team/README.md`](../docs/team/README.md)。

## 目录

```
backend/
├── main.py              入口（FastAPI + request_id 中间件 + 静态挂载）
├── llm_client.py        DeepSeek 调用封装
├── zhihu.py             知乎 CLI 封装（search zhihu / global）
│
├── api/                 接口层
│   ├── routes/          health · generation · knowledge · discovery
│   ├── schemas/         response · generation（OpenAPI 模型）
│   └── errors.py        11 个错误码 + 三类异常处理器
│
├── services/            业务编排
│   ├── task_service.py      任务状态机（内存 + 写穿）
│   ├── generation_service.py 生成编排（mock / real 双模式）
│   ├── retrieval_service.py  多查询多渠道检索
│   ├── cache_service.py      缓存键与查询
│   ├── store.py              对象存储门面
│   └── mock_data.py          假数据（离线开发用）
│
├── storage/             持久化
│   ├── database.py      SQLite 连接与建表
│   └── repositories/    task · package · script · trace · cache
│
├── retrieval/           检索计划（Query Planner）与标准化
├── evidence/            抽取 · 合并 · 候选召回 · 关系判断
├── knowledge/           知识包构建入口
├── generation/          B 的脚本生成（Script / Scene / TTS）
└── models/              公共契约（改动需三人确认）
```

## 两种运行模式

```bash
# 默认：假数据，不调外部服务，用于前端开发和测试
uvicorn main:app --port 8000

# 真实：检索 + 抽取 + 关系判断，约 20 秒/任务
PIPELINE_MODE=real uvicorn main:app --port 8000
```

## 旧版代码

「知鉴 Search」阶段的 `pipeline.py` / `cache.py` / `merge.py` 等已归档到
[`archive/旧后端管线/`](../archive/旧后端管线/)，**不被当前代码引用**，请勿重新接入。
