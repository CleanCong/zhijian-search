"""发现类接口（热榜、关联问题）。"""

from __future__ import annotations

from fastapi import APIRouter, Request

from api.schemas.response import ok

router = APIRouter(tags=["discovery"])


@router.get("/discovery/hot")
def hot(request: Request):
    """知乎热榜。阶段 4 接 hot 适配器，现在返回占位。"""
    return ok({"items": [], "placeholder": True,
               "note": "热榜接口将在阶段 4 接入"}, getattr(request.state, "request_id", ""))
