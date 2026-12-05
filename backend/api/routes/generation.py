"""生成相关接口。

设计要点：
- 创建任务立即返回 202 + task_id，不等生成完成
- 状态查询返回阶段列表，前端据此显示进度
- 切深度只重生成脚本，复用知识包
"""

from __future__ import annotations

from fastapi import APIRouter, Request

from api.errors import ApiException, GENERATION_FAILED, INVALID_QUERY, TASK_NOT_READY
from api.schemas.generation import (
    GenerationResultData,
    GenerationResultResponse,
    GenerationTaskData,
    GenerationTaskResponse,
    SwitchDepthData,
    SwitchDepthResponse,
    StageInfo,
    CancelData,
    CancelResponse,
)
from api.schemas.response import CreateGenerationRequest, SwitchDepthRequest, ok
from generation import generate_script, validate_script
from services.generation_service import start_generation
from services.store import get_package, get_script, get_script_by_pkg_depth, save_script
from services.task_service import task_service
from storage.repositories import trace_repo

router = APIRouter(tags=["generation"])


def _rid(request: Request) -> str:
    return getattr(request.state, "request_id", "")


@router.post("/generations", status_code=202, response_model=GenerationTaskResponse)
def create_generation(payload: CreateGenerationRequest, request: Request) -> GenerationTaskResponse:
    if not payload.query.strip():
        raise ApiException(INVALID_QUERY, "问题不能为空")
    task_id = start_generation(payload.query, payload.depth)
    return GenerationTaskResponse(
        data=GenerationTaskData(task_id=task_id, status="queued", progress=0, message="任务已创建"),
        request_id=_rid(request),
    )


@router.get("/generations/{task_id}", response_model=GenerationTaskResponse)
def get_generation(task_id: str, request: Request) -> GenerationTaskResponse:
    snap = task_service.get(task_id).snapshot()
    snap["stages"] = [StageInfo(**st) for st in snap.get("stages", [])]
    return GenerationTaskResponse(data=GenerationTaskData(**snap), request_id=_rid(request))


@router.get("/generations/{task_id}/result", response_model=GenerationResultResponse)
def get_result(task_id: str, request: Request) -> GenerationResultResponse:
    """返回完整结果。

    package 和 script 使用真实 Pydantic 模型，
    OpenAPI 会生成对 KnowledgePackage / Script 的 $ref，
    前端因此能静态访问 package.claims、script.scenes 等嵌套字段。
    """
    task = task_service.get(task_id)
    if task.status not in ("completed", "partial_failed"):
        raise ApiException(TASK_NOT_READY, f"任务尚未完成（当前 {task.status}）",
                           detail={"status": task.status, "progress": task.progress})

    pkg = get_package(task.package_id) if task.package_id else None
    script = get_script(task.script_id) if task.script_id else None

    return GenerationResultResponse(
        data=GenerationResultData(
            task_id=task.task_id,
            package_id=task.package_id,
            script_id=task.script_id,
            depth=task.depth,
            status=task.status,
            warnings=task.warnings,
            notes=task.notes,
            package=pkg,
            script=script,
            trace=[StageInfo(**st) for st in task.stages],
        ),
        request_id=_rid(request),
    )


@router.post("/generations/{task_id}/script", response_model=SwitchDepthResponse)
def switch_depth(task_id: str, payload: SwitchDepthRequest, request: Request) -> SwitchDepthResponse:
    """切换讲解深度：只重生成脚本，不重新检索、不重建知识包。"""
    task = task_service.get(task_id)
    if not task.package_id:
        raise ApiException(TASK_NOT_READY, "知识包尚未生成，无法切换深度")

    # 同一 package + depth 已生成过就直接复用
    cached = get_script_by_pkg_depth(task.package_id, payload.depth)
    if cached is not None:
        return SwitchDepthResponse(
            data=SwitchDepthData(
                script_id=cached.script_id, package_id=cached.package_id,
                depth=cached.depth, status="completed", cached=True,
                scenes=[s.model_dump() for s in cached.scenes],
            ), request_id=_rid(request))

    pkg = get_package(task.package_id)
    if pkg is None:
        raise ApiException(TASK_NOT_READY, "知识包不存在")
    script = generate_script(pkg, payload.depth)
    try:
        validate_script(script, pkg)
    except ValueError as exc:
        raise ApiException(GENERATION_FAILED, f"生成的脚本未通过校验：{exc}") from exc
    save_script(script)
    task_service.set_fields(task_id, depth=payload.depth, script_id=script.script_id)

    return SwitchDepthResponse(
        data=SwitchDepthData(
            script_id=script.script_id, package_id=script.package_id,
            depth=script.depth, status="completed", cached=False,
            scenes=[s.model_dump() for s in script.scenes],
        ), request_id=_rid(request))


@router.get("/generations/{trace_id}/trace")
def get_trace(trace_id: str, request: Request):
    """执行轨迹。

    用户问「为什么这条没证据」时看这个：
    能回答候选多少对、分析了几对、跳过几对、LLM 调了几次。

    也接受 package_id：追问的 Trace 以知识包为键（一个包可能被多个任务复用，
    挂到某个任务下反而会串）。以前只认 task_id，导致「为什么这题判 inference」
    数据在库里却查不到 —— 只能翻 sqlite，现场没法解释。
    """
    record_id = trace_id
    try:
        task_service.get(trace_id)
    except Exception:
        # 不是任务就试知识包；两者都没有才报原来的错
        if not trace_repo.list_by_task(trace_id):
            raise
        record_id = trace_id
    return ok(trace_repo.summary(record_id), _rid(request))


@router.get("/generations/{trace_id}/candidates")
def get_candidates(trace_id: str, request: Request,
                   state: str | None = None, claim_id: str | None = None,
                   limit: int = 200, offset: int = 0):
    """候选级轨迹：每条候选在哪一环被丢、为什么。

    与 /trace 的区别：/trace 给的是「候选 80 对、分析 36 对」这类汇总，
    这里给到具体每一条 Evidence 的去向。A 测漏召回必须看这个 ——
    只有汇总数字时，只能判断「已召回的里哪些相关」，测不出「该召回却没召回」。

    也接受 package_id：一个包可能被多个任务复用，按包查最近一次的轨迹。
    """
    from knowledge.candidate_trace import filter_payload
    from storage.repositories import candidate_repo

    payload = candidate_repo.get(trace_id) or candidate_repo.get_by_package(trace_id)
    if payload is None:
        raise ApiException(
            TASK_NOT_READY,
            "该任务没有候选轨迹（mock 模式、缓存命中或追踪写入失败）",
            detail={"trace_id": trace_id},
        )
    return ok(
        filter_payload(payload, state=state, claim_id=claim_id,
                       limit=limit, offset=offset),
        _rid(request),
    )


@router.delete("/generations/{task_id}", response_model=CancelResponse)
def cancel_generation(task_id: str, request: Request) -> CancelResponse:
    task = task_service.cancel(task_id)
    return CancelResponse(
        data=CancelData(task_id=task.task_id, status=task.status),
        request_id=_rid(request),
    )
