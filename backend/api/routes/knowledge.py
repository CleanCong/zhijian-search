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
from services.question_service import question_answer_service
from services.question_service import question_answer_service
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
    """追问。 grounding 由 C 确定性判定，模型只组织答案。

    A 的包内检索接口尚未接入，当前 Retriever 返回空 context，
    因此真实调用会得到 grounding=unknown 的诚实回答，而不是编造。
    """
    pkg = get_package(package_id)
    if pkg is None:
        raise ApiException(TASK_NOT_FOUND, f"知识包不存在：{package_id}")

    data = question_answer_service.ask(
        package_id=package_id,
        question=payload.question,
        request_id=_rid(request),
    )
    return AskResponse(data=data, request_id=_rid(request))
