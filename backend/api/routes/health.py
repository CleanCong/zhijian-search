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


def _dialogue_enabled() -> bool:
    """追问功能开关。

    之前硬编码 False，M3 后端接好了前端还是灰的 ——
    和 TTS 同一个毛病，所以改成读环境变量。

    默认关闭：A 的包内检索还没接上，此时追问只会诚实回 unknown，
    功能可用但没有价值。等检索接入并通过三类验证后再打开
    （DIALOGUE_ENABLED=1），不需要改代码。
    """
    import os
    return os.environ.get("DIALOGUE_ENABLED", "0").strip().lower() in ("1", "true", "yes")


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
                # M3 才有。开关而非硬编码：检索未接入时前端不应放出追问
                "dialogue": _dialogue_enabled(),
                "tts": _tts_enabled(),
                # 前端是否已构建并挂载。B 用它判断 /app 能不能开
                "frontend": _frontend_mounted(),
                "audio": True,         # /media/audio 已挂载
            },
        ),
        request_id=getattr(request.state, "request_id", ""),
    )
