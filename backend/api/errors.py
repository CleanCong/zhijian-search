"""错误码与统一异常。

规矩：接口永远返回 200 + success=false，**不用 HTTP 状态码表达业务错误**。
原因是前端只需要判断 success，不需要同时处理状态码和响应体两套逻辑。

但 404 / 422 这类框架级错误仍会走 HTTP 状态码（FastAPI 默认行为），
我们在异常处理器里统一抹平。
"""

from __future__ import annotations

from fastapi import Request
from fastapi.responses import JSONResponse

from api.schemas.response import fail


class ApiException(Exception):
    """业务异常。路由里直接 raise，由处理器转成统一响应。"""

    def __init__(self, code: str, message: str, retryable: bool = False,
                 detail: dict | None = None):
        self.code = code
        self.message = message
        self.retryable = retryable
        self.detail = detail
        super().__init__(message)


# ---- 错误码常量（前端按这些字符串分支，不要改）----
INVALID_QUERY = "INVALID_QUERY"
INVALID_DEPTH = "INVALID_DEPTH"
TASK_NOT_FOUND = "TASK_NOT_FOUND"
TASK_NOT_READY = "TASK_NOT_READY"
TASK_CANCELLED = "TASK_CANCELLED"
GENERATION_FAILED = "GENERATION_FAILED"
QUOTA_EXCEEDED = "QUOTA_EXCEEDED"
LLM_FAILED = "LLM_FAILED"
RETRIEVAL_FAILED = "RETRIEVAL_FAILED"
TASK_TIMEOUT = "TASK_TIMEOUT"
INTERNAL_ERROR = "INTERNAL_ERROR"


def _rid(request: Request) -> str:
    return getattr(request.state, "request_id", "")


async def api_exception_handler(request: Request, exc: ApiException) -> JSONResponse:
    return JSONResponse(
        status_code=200,
        content=fail(exc.code, exc.message, _rid(request), exc.retryable, exc.detail).model_dump(),
    )


async def http_exception_handler(request: Request, exc) -> JSONResponse:
    """把框架级 HTTP 错误（404/405/422）也转成统一格式。

    否则前端要同时处理两种错误形状，很容易漏。
    """
    status = getattr(exc, "status_code", 500)
    code_map = {
        404: "NOT_FOUND",
        405: "METHOD_NOT_ALLOWED",
        422: "VALIDATION_ERROR",
    }
    code = code_map.get(status, "HTTP_ERROR")
    detail = getattr(exc, "detail", "")
    message = detail if isinstance(detail, str) else "请求参数不合法"

    # 静态音频例外：/media/audio 是给 <audio> 标签和 nginx 用的，
    # 缺文件回 200 会让播放器拿到一段 JSON 当音频、让监控看不出 404。
    # 这里保留真实状态码，其余接口仍统一 200 + code（前端按 code 判断）。
    if request.url.path.startswith("/media/audio"):
        return JSONResponse(
            status_code=status,
            content=fail(code, message, _rid(request), detail={"http_status": status}).model_dump(),
        )

    return JSONResponse(
        status_code=200,
        content=fail(code, message, _rid(request), detail={"http_status": status}).model_dump(),
    )


async def validation_exception_handler(request: Request, exc) -> JSONResponse:
    """请求体校验失败（RequestValidationError）。

    注意它**不是** StarletteHTTPException 的子类，必须单独注册，
    否则前端会收到 FastAPI 默认的 {'detail': [...]} 形状。
    """
    errors = getattr(exc, "errors", lambda: [])() or []
    first = errors[0] if errors else {}
    loc = ".".join(str(x) for x in first.get("loc", []) if x != "body")
    message = f"{loc} 不合法：{first.get('msg', '参数错误')}" if loc else "请求参数不合法"
    return JSONResponse(
        status_code=200,
        content=fail("VALIDATION_ERROR", message, _rid(request),
                     detail={"errors": errors[:3]}).model_dump(),
    )


async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    return JSONResponse(
        status_code=200,
        content=fail(INTERNAL_ERROR, f"服务内部错误：{type(exc).__name__}", _rid(request)).model_dump(),
    )
