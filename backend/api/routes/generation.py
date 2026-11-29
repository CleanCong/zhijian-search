"""生成相关接口。

设计要点：
- 创建任务立即返回 202 + task_id，不等生成完成
- 状态查询返回阶段列表，前端据此显示进度
- 切深度只重生成脚本，复用知识包
"""

from __future__ import annotations

from fastapi import APIRouter, Request

from api.errors import ApiException, INVALID_QUERY, TASK_NOT_READY
from api.schemas.response import CreateGenerationRequest, SwitchDepthRequest, ok
from services.generation_service import start_generation
from services.mock_data import build_mock_script
from services.store import get_package, get_script, get_script_by_pkg_depth, save_script
from services.task_service import task_service

router = APIRouter(tags=["generation"])


def _rid(request: Request) -> str:
    return getattr(request.state, "request_id", "")


@router.post("/generations", status_code=202)
def create_generation(payload: CreateGenerationRequest, request: Request):
    if not payload.query.strip():
        raise ApiException(INVALID_QUERY, "问题不能为空")
    task_id = start_generation(payload.query, payload.depth)
    return ok({
        "task_id": task_id,
        "status": "queued",
        "progress": 0,
        "message": "任务已创建",
    }, _rid(request))


@router.get("/generations/{task_id}")
def get_generation(task_id: str, request: Request):
    return ok(task_service.get(task_id).snapshot(), _rid(request))


@router.get("/generations/{task_id}/result")
def get_result(task_id: str, request: Request):
    task = task_service.get(task_id)
    if task.status not in ("completed", "partial_failed"):
        raise ApiException(TASK_NOT_READY, f"任务尚未完成（当前 {task.status}）",
                           detail={"status": task.status, "progress": task.progress})

    pkg = get_package(task.package_id) if task.package_id else None
    script = get_script(task.script_id) if task.script_id else None

    return ok({
        "task_id": task.task_id,
        "package_id": task.package_id,
        "script_id": task.script_id,
        "depth": task.depth,
        "status": task.status,
        "warnings": task.warnings,
        "package": pkg.model_dump() if pkg else None,
        "script": script.model_dump() if script else None,
        "trace": task.stages,
    }, _rid(request))


@router.post("/generations/{task_id}/script")
def switch_depth(task_id: str, payload: SwitchDepthRequest, request: Request):
    """切换讲解深度：只重生成脚本，不重新检索、不重建知识包。"""
    task = task_service.get(task_id)
    if not task.package_id:
        raise ApiException(TASK_NOT_READY, "知识包尚未生成，无法切换深度")

    # 同一 package + depth 已生成过就直接复用
    cached = get_script_by_pkg_depth(task.package_id, payload.depth)
    if cached is not None:
        return ok({
            "script_id": cached.script_id,
            "package_id": cached.package_id,
            "depth": cached.depth,
            "status": "completed",
            "cached": True,
            "scenes": [s.model_dump() for s in cached.scenes],
        }, _rid(request))

    pkg = get_package(task.package_id)
    if pkg is None:
        raise ApiException(TASK_NOT_READY, "知识包不存在")
    script = build_mock_script(pkg, payload.depth)
    save_script(script)
    task_service.set_fields(task_id, depth=payload.depth, script_id=script.script_id)

    return ok({
        "script_id": script.script_id,
        "package_id": script.package_id,
        "depth": script.depth,
        "status": "completed",
        "cached": False,
        "scenes": [s.model_dump() for s in script.scenes],
    }, _rid(request))


@router.delete("/generations/{task_id}")
def cancel_generation(task_id: str, request: Request):
    task = task_service.cancel(task_id)
    return ok({"task_id": task.task_id, "status": task.status}, _rid(request))
