"""供应商注册表。

## 启动可以不配，调用来才报错

开发环境的服务要能起来（前端还没接音频）。
所以注册表允许「没有任何可用供应商」，
只有真正调用 `get_provider()` 时才抛 `ProviderNotConfiguredError`。

## 为什么用注册表而不是 if/elif

新接一家供应商只加一个文件 + 一次 register()，
不改这里的任何代码。
"""

from __future__ import annotations

from typing import Callable

from generation.providers.base import ProviderNotConfiguredError, TTSProvider
from generation.providers.config import ProviderConfig

# name -> 工厂函数（接收 config，返回 provider 实例）
_REGISTRY: dict[str, Callable[[ProviderConfig], TTSProvider]] = {}

# name -> 该供应商必需的配置字段。
# 空元组表示不需要凭证（比如 mock），get_provider 跳过 validate。
_REQUIREMENTS: dict[str, tuple[str, ...]] = {}

# 当前激活的供应商名。空字符串表示未配置。
_active: str = ""


def register(
    name: str,
    factory: Callable[[ProviderConfig], TTSProvider],
    *,
    requires_credentials: bool = True,
) -> None:
    """注册一家供应商。

    Args:
        requires_credentials: 是否要求 api_key / endpoint。
            mock 这类本地供应商传 False，否则本地开发必须先配一堆假变量。
    """
    _REGISTRY[name] = factory
    _REQUIREMENTS[name] = ("api_key", "endpoint") if requires_credentials else ()


def available() -> list[str]:
    return sorted(_REGISTRY)


def set_active(name: str) -> None:
    """设置当前使用的供应商。传空字符串表示禁用。"""
    if name and name not in _REGISTRY:
        raise ProviderNotConfiguredError(
            f"供应商 {name!r} 未注册，可选：{available() or '（无）'}"
        )
    global _active
    _active = name


def get_active() -> str:
    return _active


def get_provider(config: ProviderConfig | None = None) -> TTSProvider:
    """取当前供应商实例。

    三种失败情况：
        1. 没设 active   → ProviderNotConfiguredError（提示设 TTS_PROVIDER）
        2. active 未注册 → ProviderNotConfiguredError（提示可选列表）
        3. 配置不全      → ProviderNotConfiguredError（提示缺哪个环境变量）
    """
    cfg = config or ProviderConfig.from_env()

    name = _active or cfg.name
    if not name:
        raise ProviderNotConfiguredError(
            "未指定 TTS 供应商。设置环境变量 TTS_PROVIDER，或调用 set_active()。"
            f" 已注册：{available() or '（无）'}"
        )
    if name not in _REGISTRY:
        raise ProviderNotConfiguredError(
            f"供应商 {name!r} 未注册，已注册：{available() or '（无）'}"
        )

    cfg.name = name
    if _REQUIREMENTS.get(name, ("api_key", "endpoint")):
        cfg.validate()                   # 缺 key / endpoint 会在这里报
    return _REGISTRY[name](cfg)


def reset() -> None:
    """测试用：清空注册表和激活状态。"""
    global _active
    _REGISTRY.clear()
    _REQUIREMENTS.clear()
    _active = ""
