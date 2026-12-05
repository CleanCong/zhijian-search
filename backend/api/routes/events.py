"""内测埋点上报与汇总。

接口契约（B 按这个接线，不要自己另起一套）：

    POST /api/v1/events
        { "events": [ { "event": "source_viewed", "session_id": "s-xxx",
                        "task_id": "task_xxx", "package_id": "kp_xxx",
                        "ts": "1767225600000", "props": {"source_type": "zhihu"} } ] }
        → { "accepted": 1, "rejected": [], "total": 1 }

    GET /api/v1/events/summary?days=7&limit=20
        → 按事件名计数 + 最近若干条

事件名白名单见 services/event_service.py。
单批超过 20 条整批拒绝；单条非法只丢该条，并在 rejected 里给 index 与原因。
"""

from __future__ import annotations

from fastapi import APIRouter, Request

from api.schemas.events import EventBatch
from api.schemas.response import ok
from services import event_service

router = APIRouter(tags=["events"])


def _rid(request: Request) -> str:
    return getattr(request.state, "request_id", "")


@router.post("/events", status_code=202)
def submit_events(payload: EventBatch, request: Request):
    result = event_service.submit([item.model_dump() for item in payload.events])
    return ok(result, _rid(request))


@router.get("/events/summary")
def events_summary(request: Request, days: int = 7, limit: int = 20):
    return ok(event_service.summary(days=days, recent_limit=limit), _rid(request))
