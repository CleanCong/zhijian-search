"""数据访问层。业务模块只调这里，不直接写 SQL。"""

from storage.repositories.cache_repo import CacheRepository, cache_repo
from storage.repositories.candidate_repo import CandidateRepository, candidate_repo
from storage.repositories.event_repo import EventRepository, event_repo
from storage.repositories.package_repo import PackageRepository, package_repo
from storage.repositories.script_repo import ScriptRepository, script_repo
from storage.repositories.task_repo import TaskRepository, task_repo
from storage.repositories.trace_repo import TraceRepository, trace_repo

__all__ = ["TaskRepository", "task_repo",
           "CacheRepository", "cache_repo",
           "PackageRepository", "package_repo",
           "ScriptRepository", "script_repo",
           "TraceRepository", "trace_repo",
           "CandidateRepository", "candidate_repo",
           "EventRepository", "event_repo"]
