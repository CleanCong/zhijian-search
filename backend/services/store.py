"""内存对象存储（Mock 阶段的过渡实现）。

阶段 3 会换成 SQLite Repository，但调用方只依赖这里的三个函数，
换实现时路由层不用动。
"""

from __future__ import annotations

import threading

from models import KnowledgePackage, Script

_lock = threading.Lock()
_packages: dict[str, KnowledgePackage] = {}
_scripts: dict[str, Script] = {}


def save_package(pkg: KnowledgePackage) -> None:
    with _lock:
        _packages[pkg.package_id] = pkg


def get_package(package_id: str) -> KnowledgePackage | None:
    with _lock:
        return _packages.get(package_id)


def save_script(script: Script) -> None:
    with _lock:
        _scripts[script.script_id] = script


def get_script(script_id: str) -> Script | None:
    with _lock:
        return _scripts.get(script_id)


def get_script_by_pkg_depth(package_id: str, depth: str) -> Script | None:
    """切深度时复用：同一个 package 同一档只生成一次。"""
    with _lock:
        for s in _scripts.values():
            if s.package_id == package_id and s.depth == depth:
                return s
    return None


def clear() -> None:
    with _lock:
        _packages.clear()
        _scripts.clear()
