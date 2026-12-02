"""HTTP 传输层。

## 为什么单独抽出来

每家供应商的请求格式不同，但**失败方式大同小异**：
超时、401、429、5xx、返回的不是 JSON。

如果每个 provider 自己写 httpx 调用，这套判断要重复 N 遍，
而且迟早有一家漏掉某个分支。

这里统一做两件事：
    1. 把 httpx 的各种异常翻译成 TTSError 的具体子类
    2. 复用连接池，避免每次合成新建 TCP

## 错误映射表

| 情况 | 抛什么 | 可重试 |
|---|---|---|
| 连接超时 / 读超时 | `TTSTimeoutError` | ✓ |
| 401 / 403 | `TTSAuthError` | ✗ |
| 429 | `TTSRateLimitError` | ✓ |
| 5xx | `TTSProviderError` | ✓ |
| 响应不是 JSON | `TTSParseError` | ✗ |
| 其他 4xx | `TTSProviderError` | ✗ |

**注意**：没有任何一处会打印 headers 或 body —— 里面可能有 key。
"""

from __future__ import annotations

import json
from typing import Any

import httpx

from generation.providers.base import (
    TTSAuthError,
    TTSParseError,
    TTSProviderError,
    TTSRateLimitError,
    TTSTimeoutError,
)


class HttpTransport:
    """复用连接的 HTTP 客户端。

    用法：
        with HttpTransport() as t:
            data = t.post(url, headers=..., payload=...)

    或者由应用生命周期管理（推荐，避免每次请求新建连接池）。
    """

    def __init__(
        self,
        timeout_s: float = 30.0,
        client: httpx.Client | None = None,
    ) -> None:
        self.timeout_s = timeout_s
        self._own_client = client is None
        self._client = client or httpx.Client(
            timeout=httpx.Timeout(timeout_s),
            limits=httpx.Limits(max_connections=10, max_keepalive_connections=5),
        )

    # ---------- 对外 ----------

    def post(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """发一次 POST，返回解析后的 JSON。

        任何失败都抛 TTSError 子类，调用方按 retryable 决定要不要重试。
        """
        try:
            resp = self._client.post(url, headers=headers or {}, json=payload or {})
        except httpx.TimeoutException as exc:
            raise TTSTimeoutError(f"请求超时（{self.timeout_s}s）") from exc
        except httpx.NetworkError as exc:
            # 连接被拒、DNS 失败这类，重试有可能好
            raise TTSProviderError(f"网络错误：{type(exc).__name__}", retryable=True) from exc
        except httpx.HTTPError as exc:
            raise TTSProviderError(f"HTTP 异常：{type(exc).__name__}") from exc

        self._raise_for_status(resp)
        return self._parse_json(resp)

    def close(self) -> None:
        if self._own_client:
            self._client.close()

    def __enter__(self) -> "HttpTransport":
        return self

    def __exit__(self, *exc_info) -> None:
        self.close()

    # ---------- 内部 ----------

    @staticmethod
    def _raise_for_status(resp: httpx.Response) -> None:
        code = resp.status_code
        if 200 <= code < 300:
            return

        # 注意：不把 resp.text 拼进消息 —— 有些供应商会在错误体里回显 key
        if code in (401, 403):
            raise TTSAuthError(f"认证失败（HTTP {code}），检查 key 是否有效或过期")
        if code == 429:
            raise TTSRateLimitError(f"触发限流（HTTP {code}），需要退避后重试")
        if code >= 500:
            raise TTSProviderError(f"供应商内部错误（HTTP {code}）", retryable=True)
        raise TTSProviderError(f"请求被拒（HTTP {code}）", retryable=False)

    @staticmethod
    def _parse_json(resp: httpx.Response) -> dict[str, Any]:
        try:
            data = resp.json()
        except (json.JSONDecodeError, ValueError) as exc:
            raise TTSParseError(
                f"响应不是 JSON（Content-Type={resp.headers.get('content-type', '?')}）"
            ) from exc

        if not isinstance(data, dict):
            raise TTSParseError(f"响应顶层不是对象，而是 {type(data).__name__}")
        return data
