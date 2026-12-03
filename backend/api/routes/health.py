"""健康检查。B 联调前先打这个确认后端活着。"""

from __future__ import annotations

import sys
from datetime import datetime, timezone

from fastapi import APIRouter, Request

from api.schemas.generation import HealthData, HealthResponse

router = APIRouter(tags=["health"])

VERSION = "1.0.0"


def _frontend_mounted() -> bool:
    """前端是否已构建并挂载。

    路径要从 backend/ 的上一级算 —— 之前少写了一层 parent，
    查的是 backend/frontend/dist（不存在），一直返回 False。
    """
    from pathlib import Path
    dist = Path(__file__).parent.parent.parent.parent / "frontend" / "dist"
    return (dist / "index.html").exists()


def _tts_enabled() -> bool:
    """TTS 是否真的启用。

    之前硬编码 False，服务明明开着 TTS 也报没开 ——
    前端据此判断要不要显示音频控件，报错就会误判。
    """
    import os
    return os.environ.get("TTS_ENABLED", "0").strip().lower() in ("1", "true", "yes")


@router.get("/health", response_model=HealthResponse)
def health(request: Request) -> HealthResponse:
    return HealthResponse(
        data=HealthData(
            status="ok",
            service="vibe-science",
            version=VERSION,
            schema_version="1.0",
            python=f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
            server_time=datetime.now(timezone.utc).isoformat(),
            # 前端可以用这个判断「后端是新版还是旧版」
            features={
                "generations": True,
                "packages": True,
                "dialogue": False,     # M3 才有（M2 范围冻结，明确延期）
                "tts": _tts_enabled(),
                # 前端是否已构建并挂载。B 用它判断 /app 能不能开
                "frontend": _frontend_mounted(),
                "audio": True,         # /media/audio 已挂载
            },
        ),
        request_id=getattr(request.state, "request_id", ""),
    )
