"""知识包相关接口。"""

from __future__ import annotations

from fastapi import APIRouter, Request

from api.errors import ApiException, TASK_NOT_FOUND
from api.schemas.response import AskRequest, ok
from services.store import get_package

router = APIRouter(tags=["knowledge"])


def _rid(request: Request) -> str:
    return getattr(request.state, "request_id", "")


@router.get("/packages/{package_id}")
def get_knowledge_package(package_id: str, request: Request):
    pkg = get_package(package_id)
    if pkg is None:
        raise ApiException(TASK_NOT_FOUND, f"知识包不存在：{package_id}")
    return ok(pkg.model_dump(), _rid(request))


@router.get("/packages/{package_id}/related")
def get_related(package_id: str, request: Request):
    pkg = get_package(package_id)
    if pkg is None:
        raise ApiException(TASK_NOT_FOUND, f"知识包不存在：{package_id}")
    return ok({"items": [q.model_dump() for q in pkg.related_questions]}, _rid(request))


@router.post("/packages/{package_id}/questions")
def ask(package_id: str, payload: AskRequest, request: Request):
    """追问。阶段 4 接入真实模型，现在先返回结构化占位。

    刻意返回 need_more_retrieval=False 并注明「占位」，
    避免前端误以为追问已经能用。
    """
    pkg = get_package(package_id)
    if pkg is None:
        raise ApiException(TASK_NOT_FOUND, f"知识包不存在：{package_id}")
    return ok({
        "answer": {
            "text": "追问功能尚未接入（阶段 4 实现）。当前返回占位内容。",
            "key_points": [],
            "related_claims": [],
            "evidence_ids": [],
        },
        "sources": [],
        "need_more_retrieval": False,
        "placeholder": True,
    }, _rid(request))
