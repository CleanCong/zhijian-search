"""数据访问层。业务模块只调这里，不直接写 SQL。"""

from storage.repositories.package_repo import PackageRepository, package_repo
from storage.repositories.script_repo import ScriptRepository, script_repo
from storage.repositories.task_repo import TaskRepository, task_repo

__all__ = ["TaskRepository", "task_repo",
           "PackageRepository", "package_repo",
           "ScriptRepository", "script_repo"]
