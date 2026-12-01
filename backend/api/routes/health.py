"""健康检查。B 联调前先打这个确认后端活着。"""

from __future__ import annotations

import sys
from datetime import datetime, timezone

from fastapi import APIRouter, Request

from api.schemas.generation import HealthData, HealthResponse

router = APIRouter(tags=["health"])

VERSION = "1.0.0"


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
                "dialogue": False,     # M2 才有
                "tts": False,          # 等 B 接
            },
        ),
        request_id=getattr(request.state, "request_id", ""),
    )
