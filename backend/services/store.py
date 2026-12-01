"""对象存储门面。

阶段一用内存字典，M1 换成 SQLite Repository。
调用方（路由、编排）的接口完全不变 —— 这是当初把存取抽出来的目的。
"""

from __future__ import annotations

from models import KnowledgePackage, Script
from storage.repositories import package_repo, script_repo


def save_package(pkg: KnowledgePackage) -> None:
    package_repo.save(pkg)


def get_package(package_id: str) -> KnowledgePackage | None:
    return package_repo.get(package_id)


def save_script(script: Script) -> None:
    script_repo.save(script)


def get_script(script_id: str) -> Script | None:
    return script_repo.get(script_id)


def get_script_by_pkg_depth(package_id: str, depth: str) -> Script | None:
    """切深度时复用：同一个 package 同一档只生成一次。"""
    return script_repo.get_by_pkg_depth(package_id, depth)


def clear() -> None:
    """测试用。"""
    from storage.database import reset_db
    reset_db()
