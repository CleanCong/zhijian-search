"""统一响应格式。

所有接口返回同一个形状，前端只按 success / data / error 三件事处理：

    {
      "success": true,
      "data": {...},
      "error": null,
      "request_id": "req_a1b2c3"
    }

失败时：

    {
      "success": false,
      "data": null,
      "error": {"code": "TASK_NOT_FOUND", "message": "...", "retryable": false},
      "request_id": "req_a1b2c3"
    }

**前端不允许依赖后端某个模块的内部异常文本**——只看 code。
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class ApiError(BaseModel):
    code: str
    message: str
    retryable: bool = False
    detail: dict | None = None


class ApiResponse(BaseModel):
    success: bool = True
    data: Any | None = None
    error: ApiError | None = None
    request_id: str = ""


def ok(data: Any, request_id: str = "") -> ApiResponse:
    return ApiResponse(success=True, data=data, error=None, request_id=request_id)


def fail(code: str, message: str, request_id: str = "",
         retryable: bool = False, detail: dict | None = None) -> ApiResponse:
    return ApiResponse(
        success=False,
        data=None,
        error=ApiError(code=code, message=message, retryable=retryable, detail=detail),
        request_id=request_id,
    )


class CreateGenerationRequest(BaseModel):
    """创建生成任务的请求体。"""

    query: str = Field(..., min_length=1, max_length=200)
    depth: str = Field(default="beginner", pattern="^(beginner|advanced|professional)$")
    options: dict = Field(default_factory=dict)


class SwitchDepthRequest(BaseModel):
    depth: str = Field(..., pattern="^(beginner|advanced|professional)$")


class AskRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=300)
    depth: str = Field(default="beginner", pattern="^(beginner|advanced|professional)$")
