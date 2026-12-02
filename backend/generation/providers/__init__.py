"""TTS 供应商适配层。

    base.py       抽象接口与错误分类
    config.py     环境配置（凭证脱敏）
    transport.py  HTTP 调用与异常翻译
    registry.py   注册与选择
    mock.py       假供应商（测试用）

**没有任何一家真实供应商的实现。** 那部分是 C-M2-2B，等选定供应商再做。
"""

from generation.providers.base import (
    ProviderNotConfiguredError,
    TTSAuthError,
    TTSError,
    TTSOptions,
    TTSParseError,
    TTSProvider,
    TTSProviderError,
    TTSRateLimitError,
    TTSTimeoutError,
)
from generation.providers.config import ProviderConfig
from generation.providers.registry import (
    available,
    get_active,
    get_provider,
    register,
    reset,
    set_active,
)
from generation.providers.transport import HttpTransport

__all__ = [
    "TTSProvider", "TTSOptions",
    "TTSError", "ProviderNotConfiguredError", "TTSAuthError",
    "TTSRateLimitError", "TTSTimeoutError", "TTSProviderError", "TTSParseError",
    "ProviderConfig", "HttpTransport",
    "register", "get_provider", "available", "set_active", "get_active", "reset",
]
