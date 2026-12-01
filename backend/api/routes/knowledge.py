"""知识包相关接口。"""

from __future__ import annotations

from fastapi import APIRouter, Request

from api.errors import ApiException, TASK_NOT_FOUND
from api.schemas.generation import (
    AskData,
    AskResponse,
    KnowledgePackageResponse,
    RelatedQuestionsData,
    RelatedQuestionsResponse,
)
from api.schemas.response import AskRequest
from services.store import get_package

router = APIRouter(tags=["knowledge"])


def _rid(request: Request) -> str:
    return getattr(request.state, "request_id", "")


@router.get("/packages/{package_id}", response_model=KnowledgePackageResponse)
def get_knowledge_package(package_id: str, request: Request) -> KnowledgePackageResponse:
    pkg = get_package(package_id)
    if pkg is None:
        raise ApiException(TASK_NOT_FOUND, f"知识包不存在：{package_id}")
    return KnowledgePackageResponse(data=pkg, request_id=_rid(request))


@router.get("/packages/{package_id}/related", response_model=RelatedQuestionsResponse)
def get_related(package_id: str, request: Request) -> RelatedQuestionsResponse:
    pkg = get_package(package_id)
    if pkg is None:
        raise ApiException(TASK_NOT_FOUND, f"知识包不存在：{package_id}")
    return RelatedQuestionsResponse(
        data=RelatedQuestionsData(items=[q.model_dump() for q in pkg.related_questions]),
        request_id=_rid(request),
    )


@router.post("/packages/{package_id}/questions", response_model=AskResponse)
def ask(package_id: str, payload: AskRequest, request: Request) -> AskResponse:
    """追问。阶段 4 接入真实模型，现在先返回结构化占位。

    刻意返回 need_more_retrieval=False 并注明「占位」，
    避免前端误以为追问已经能用。
    """
    pkg = get_package(package_id)
    if pkg is None:
        raise ApiException(TASK_NOT_FOUND, f"知识包不存在：{package_id}")
    return AskResponse(
        data=AskData(
            answer={
                "text": "追问功能尚未接入（M2 实现）。当前返回占位内容。",
                "key_points": [],
                "related_claims": [],
                "evidence_ids": [],
            },
            sources=[],
            need_more_retrieval=False,
            placeholder=True,
        ),
        request_id=_rid(request),
    )
