"""任务状态管理。

阶段 0–2 先用内存字典，阶段 3 换成 SQLite（Repository 接口保持不变）。
这样换存储时，路由和编排层不用动。

状态机：

    queued → retrieving → extracting → building_knowledge
           → generating_script → generating_audio → completed
                                                    ↘ partial_failed
                                                    ↘ failed
           ↘ cancelled（任意阶段可取消）
"""

from __future__ import annotations

import logging
import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone

from api.errors import ApiException, TASK_CANCELLED, TASK_NOT_FOUND
from storage.repositories import task_repo

logger = logging.getLogger(__name__)

# 阶段定义：(阶段名, 进度值, 默认说明)
# 进度是「阶段映射值」，不是精确百分比，前端不要用它推算剩余时间
STAGES: list[tuple[str, int, str]] = [
    ("retrieving", 15, "正在检索知乎和全网"),
    ("extracting", 40, "正在提取知识点"),
    ("building_knowledge", 65, "正在整理知识包"),
    ("generating_script", 85, "正在生成讲解"),
    ("generating_audio", 95, "正在合成配音"),
    ("completed", 100, "已完成"),
]
STAGE_MAP = {name: (p, msg) for name, p, msg in STAGES}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:8]}"


@dataclass
class Task:
    task_id: str
    query: str
    depth: str
    status: str = "queued"
    progress: int = 0
    current_stage: str = "queued"
    message: str = "任务已创建"
    stages: list[dict] = field(default_factory=list)
    package_id: str | None = None
    script_id: str | None = None
    result: dict | None = None
    error: dict | None = None
    # 影响任务状态的降级原因（渠道失败、音频部分失败）
    warnings: list[str] = field(default_factory=list)
    # 不影响状态的提示（知识包的质量提示等）。
    # 分开的原因：pkg.warnings 里「6 条关系未采纳」是正常业务结果，
    # 不能因为它把任务判成 partial_failed。
    notes: list[str] = field(default_factory=list)
    cancelled: bool = False
    created_at: str = field(default_factory=_now)
    updated_at: str = field(default_factory=_now)

    def snapshot(self) -> dict:
        """给 GET /generations/{id} 用的状态视图。"""
        return {
            "task_id": self.task_id,
            "query": self.query,
            "depth": self.depth,
            "status": self.status,
            "progress": self.progress,
            "current_stage": self.current_stage,
            "message": self.message,
            "stages": list(self.stages),
            "warnings": list(self.warnings),
            "notes": list(self.notes),
            "notes": list(self.notes),
            "error": self.error,
            "package_id": self.package_id,
            "script_id": self.script_id,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


class TaskService:
    """任务状态管理。

    内存缓存 + 写穿：每次修改都落库，读取优先走内存。
    重启后内存为空，`get()` 会从库懒加载 —— 任务不丢。
    """

    def __init__(self) -> None:
        self._tasks: dict[str, Task] = {}
        self._lock = threading.Lock()

    def _persist(self, task: Task) -> None:
        """写穿到数据库。

        失败**不阻塞状态更新**（内存仍是准的，API 返回不会失败），
        但**不能静默吞掉** —— 否则重启后任务消失，而日志里什么都没有。

        当前处理：
            记一条 **notes** 到任务上（不是 warnings），让 GET /generations/{id}
            能看到「持久化失败」，同时不改变任务的业务状态。

        为什么不进 warnings：持久化失败是运维问题，不该让任务在业务上
        显示成 partial_failed。更关键的是会形成恶性循环 ——
        持久化失败 → warning → partial_failed → 下次还失败 → 再加一条。
        """
        try:
            task_repo.save(task)
        except Exception as exc:                           # noqa: BLE001
            # 记到 notes 而不是 warnings —— 持久化失败是运维问题，
            # 不该让任务在业务上显示成 partial_failed。
            # 更关键的是：放 warnings 会造成恶性循环
            # （持久化失败 → warning → partial_failed → 下次还失败 → 再加一条）。
            msg = f"状态持久化失败（{type(exc).__name__}），重启后该任务可能丢失"
            if msg not in task.notes:
                task.notes.append(msg)
            logger.error("task %s 持久化失败: %s", task.task_id, exc)

    def create(self, query: str, depth: str) -> Task:
        task = Task(task_id=new_id("task"), query=query.strip(), depth=depth)
        with self._lock:
            self._tasks[task.task_id] = task
        self._persist(task)
        return task

    def get(self, task_id: str) -> Task:
        with self._lock:
            task = self._tasks.get(task_id)
        if task is not None:
            return task

        # 内存没有 → 从库懒加载（服务重启后走这条路）
        row = task_repo.get(task_id)
        if row is None:
            raise ApiException(TASK_NOT_FOUND, f"任务不存在：{task_id}")
        task = Task(**{k: v for k, v in row.items() if k in Task.__dataclass_fields__})
        with self._lock:
            self._tasks[task_id] = task
        return task

    def enter_stage(self, task_id: str, stage: str, message: str | None = None) -> bool:
        """进入某阶段。任务已取消时返回 False，调用方应当终止。"""
        progress, default_msg = STAGE_MAP.get(stage, (None, ""))
        with self._lock:
            task = self._tasks.get(task_id)
            if task is None or task.cancelled:
                return False
            prev = next((s for s in task.stages if s["status"] == "running"), None)
            if prev is not None:
                prev["status"] = "completed"
            task.stages.append({
                "stage": stage,
                "status": "running",
                "started_at": _now(),
                "duration_ms": None,
            })
            task.status = "generating_audio" if stage == "completed" else stage
            task.current_stage = stage
            task.progress = progress if progress is not None else task.progress
            task.message = message or default_msg
            task.updated_at = _now()
            self._persist(task)
            return True

    def finish_stage(self, task_id: str, duration_ms: int) -> None:
        with self._lock:
            task = self._tasks.get(task_id)
            if task is None:
                return
            running = [s for s in task.stages if s["status"] == "running"]
            if running:
                running[-1]["status"] = "completed"
                running[-1]["duration_ms"] = duration_ms
                self._persist(task)

    def complete(self, task_id: str, result: dict, warnings: list[str] | None = None) -> None:
        """收尾。

        `warnings` 的语义：
            None  → **沿用任务上已有的 warning**（默认，别传 None 又指望清空）
            []    → 明确清空
            [...] → 覆盖

        为什么不能写成 `task.warnings = warnings or []`：
            检索、音频阶段都用 set_fields(warnings=[...]) 往任务上写过 warning，
            complete() 如果不带参数就把它们抹掉，结果是
            渠道失败 / 音频部分失败的任务最后显示 completed，warnings 也丢了。
        """
        with self._lock:
            task = self._tasks.get(task_id)
            if task is None or task.cancelled:
                return
            for s in task.stages:
                if s["status"] == "running":
                    s["status"] = "completed"

            effective = task.warnings if warnings is None else warnings
            task.status = "partial_failed" if effective else "completed"
            task.progress = 100
            task.current_stage = "completed"
            task.message = "已完成（部分来源未响应）" if effective else "已完成"
            task.result = result
            task.warnings = list(effective or [])
            task.package_id = result.get("package_id")
            task.script_id = result.get("script_id")
            task.updated_at = _now()
            self._persist(task)

    def fail(self, task_id: str, code: str, message: str) -> None:
        with self._lock:
            task = self._tasks.get(task_id)
            if task is None:
                return
            for s in task.stages:
                if s["status"] == "running":
                    s["status"] = "failed"
            task.status = "failed"
            task.current_stage = "failed"
            task.message = message
            task.error = {"code": code, "message": message, "retryable": False}
            task.updated_at = _now()
            self._persist(task)

    def cancel(self, task_id: str) -> Task:
        with self._lock:
            task = self._tasks.get(task_id)
            if task is None:
                raise ApiException(TASK_NOT_FOUND, f"任务不存在：{task_id}")
            if task.status in ("completed", "failed", "partial_failed"):
                raise ApiException(TASK_CANCELLED, f"任务已结束，无法取消（{task.status}）")
            task.cancelled = True
            task.status = "cancelled"
            task.current_stage = "cancelled"
            task.message = "已取消"
            task.updated_at = _now()
            self._persist(task)
        return task

    def set_fields(self, task_id: str, **fields) -> None:
        """安全地更新字段（避免外部直接访问 _tasks）。"""
        with self._lock:
            task = self._tasks.get(task_id)
            if task is None:
                return
            for k, v in fields.items():
                if hasattr(task, k):
                    setattr(task, k, v)
            task.updated_at = _now()
            self._persist(task)

    # ---------- 两个统一入口 ----------
    #
    # 用方法而不是直接 set_fields(warnings=...) 的原因：
    # 已经踩过两次同类错误 —— 把正常业务信息写进 warnings，
    # 导致所有阶段都成功的任务被标成 partial_failed。
    #
    #   第一次：「N 条关系未采纳」（知识构建的复核结果）
    #   第二次：「检索 3 个查询×2 渠道 → 29 条来源」（检索摘要）
    #
    # 语义分界只有一条：**这件事会让用户拿不到完整结果吗？**
    #   会   → add_warning（任务落成 partial_failed）
    #   不会 → add_note（只是信息）

    def add_note(self, task_id: str, message: str, *, limit: int = 24) -> None:
        """记录**不影响任务状态**的信息。

        用于：检索结果摘要、缓存命中、关系待复核、音频全部成功等。
        """
        if not message:
            return
        with self._lock:
            task = self._tasks.get(task_id)
            if task is None or message in task.notes:
                return
            task.notes = [*task.notes, message][-limit:]
            task.updated_at = _now()
            self._persist(task)

    def add_warning(self, task_id: str, message: str, *, limit: int = 8) -> None:
        """记录**影响任务状态**的降级原因。

        用于：检索渠道失败、音频部分/全部失败、真实阶段异常。
        写了这个，任务收尾时会落成 partial_failed。
        """
        if not message:
            return
        with self._lock:
            task = self._tasks.get(task_id)
            if task is None or message in task.warnings:
                return
            task.warnings = [*task.warnings, message][-limit:]
            task.updated_at = _now()
            self._persist(task)

    def add_notes(self, task_id: str, messages: list[str], *, limit: int = 24) -> None:
        for m in messages or []:
            self.add_note(task_id, m, limit=limit)

    def is_cancelled(self, task_id: str) -> bool:
        with self._lock:
            task = self._tasks.get(task_id)
        return bool(task and task.cancelled)

    def clear(self) -> None:
        """测试用。"""
        with self._lock:
            self._tasks.clear()


# 进程内单例（阶段 3 换成带持久化的实现，接口不变）
task_service = TaskService()
