"""Vibe 科普大赏 API 入口。

旧版「知鉴 Search」的 /api/search 已移除，重心放在新方案。
旧代码（pipeline.py / merge.py / filters.py）保留在仓库里，
阶段 4 接检索时会复用其中的 zhihu 封装与判据。

启动：
    uvicorn main:app --host 0.0.0.0 --port 8000 --reload

文档：
    /docs          Swagger UI
    /openapi.json  给前端生成 TS 类型用
"""

from __future__ import annotations

import os

import uuid
from pathlib import Path

# 配置必须在任何业务模块导入之前注入进程环境。
#
# 原来只有 llm_client 在「第一次调模型」时才 load_env()，于是音频阶段能不能
# 拿到 DASHSCOPE_API_KEY，取决于流水线有没有先跑过 LLM —— 顺序凑巧就成功，
# 顺序一变就报「未配置凭证」。
#
# 放在这里而不是 init_db() 旁边，是因为下面这些模块导入时就会读配置
# （storage 的库路径、api 的限流参数、provider 的凭证）。等导入完再 load
# 就已经晚了：以后谁再加一个模块级读取，又会踩同一个坑。
from llm_client import load_env as _load_env  # noqa: E402

_load_env()

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from storage.database import init_db

from api.errors import (
    ApiException,
    api_exception_handler,
    http_exception_handler,
    unhandled_exception_handler,
    validation_exception_handler,
)
from api.routes import discovery, events, generation, health, knowledge

# 建库建表（幂等）。WAL 模式，重启数据不丢。
init_db()

def _bootstrap_tts_providers() -> None:
    """按环境变量注册 TTS 供应商。

    只自动注册 mock（本地开发/验收用）。真实供应商的注册在
    C-M2-2B 里做 —— 那时会有具体的 provider 类和凭证要求。

    没配 TTS_PROVIDER 时什么都不做，服务照常起。
    """
    name = os.environ.get("TTS_PROVIDER", "").strip()
    if name != "mock":
        return
    from generation.providers import register, set_active
    from generation.providers import mock as mock_mod

    register("mock", mock_mod.build, requires_credentials=False)
    set_active("mock")


_bootstrap_tts_providers()

app = FastAPI(
    title="Vibe 科普大赏 API",
    version="1.0.0",
    description="把社区里零散、矛盾、夹带营销的内容，整理成有依据、有争议、有边界的知识结构。",
)

API_PREFIX = "/api/v1"
FRONTEND_DIST = Path(__file__).parent.parent / "frontend" / "dist"
# 音频目录：供应商的临时 URL 一律转存到这里，前端只认 /media/audio/{audio_id}
# 音频目录从 audio_store 取 —— 保证「写入」和「HTTP 访问」是同一个目录
from storage.audio_store import AUDIO_ROOT


@app.middleware("http")
async def attach_request_id(request: Request, call_next):
    """每个请求都有 request_id，出错时前端能把它贴给后端排查。"""
    rid = request.headers.get("X-Request-Id") or f"req_{uuid.uuid4().hex[:8]}"
    request.state.request_id = rid
    response = await call_next(request)
    response.headers["X-Request-Id"] = rid
    return response


# 开发期允许 Vite 直接访问（生产走同源挂载，不需要跨域）
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.add_exception_handler(ApiException, api_exception_handler)
app.add_exception_handler(StarletteHTTPException, http_exception_handler)
app.add_exception_handler(RequestValidationError, validation_exception_handler)
app.add_exception_handler(Exception, unhandled_exception_handler)

app.include_router(health.router, prefix=API_PREFIX)
app.include_router(generation.router, prefix=API_PREFIX)
app.include_router(knowledge.router, prefix=API_PREFIX)
app.include_router(discovery.router, prefix=API_PREFIX)
app.include_router(events.router, prefix=API_PREFIX)


@app.get("/")
def root():
    return {
        "service": "vibe-science",
        "docs": "/docs",
        "api": API_PREFIX,
        "frontend": "/app" if FRONTEND_DIST.exists() else "未构建（npm run build 后生效）",
    }


# 生产：前端打包产物挂同一端口，避免跨域与额外 nginx
if FRONTEND_DIST.exists():
    app.mount("/app", StaticFiles(directory=str(FRONTEND_DIST), html=True), name="frontend")

# 音频静态挂载。目录不存在就建 —— 否则第一次合成音频时会 404
AUDIO_ROOT.mkdir(parents=True, exist_ok=True)
app.mount("/media/audio", StaticFiles(directory=str(AUDIO_ROOT)), name="audio")
