"""发现类接口（热榜、关联问题）。"""

from __future__ import annotations

from fastapi import APIRouter, Request

from api.schemas.generation import HotData, HotResponse

router = APIRouter(tags=["discovery"])


@router.get("/discovery/hot", response_model=HotResponse)
def hot(request: Request) -> HotResponse:
    """知乎热榜。M3 接 hot 适配器，现在返回占位。"""
    return HotResponse(
        data=HotData(items=[], placeholder=True, note="热榜接口将在 M3 接入"),
        request_id=getattr(request.state, "request_id", ""),
    )
