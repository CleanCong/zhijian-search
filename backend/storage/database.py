"""SQLite 连接与建表。

## 两个设计决定

**① 存 JSON 而不是拆字段**

KnowledgePackage 有 30+ 字段且还会变。拆成表要维护「模型字段 ↔ 列」的映射，
每加一个字段就要写迁移，很容易漏。

存成 JSON blob：契约由 Pydantic 保证，SQLite 只负责持久化。
代价是按字段查询不便，但 MVP 不需要。

**② 每次操作开新连接**

生成任务跑在后台线程里，sqlite3 的连接默认不能跨线程。
用 `check_same_thread=False` + 全局锁能解决，但竞争时容易死锁。

每次开新连接最简单，SQLite 打开的开销是微秒级，不值得优化。
"""

from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

_DEFAULT_DB = Path(__file__).parent.parent / "_data" / "app.db"


def db_path() -> Path:
    """数据库路径。测试通过 VIBE_DB_PATH 环境变量隔离。

    每次调用时读取，这样同一进程内改环境变量也能生效。
    """
    override = os.environ.get("VIBE_DB_PATH")
    return Path(override) if override else _DEFAULT_DB

SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    task_id       TEXT PRIMARY KEY,
    query         TEXT NOT NULL,
    depth         TEXT NOT NULL,
    status        TEXT NOT NULL,
    progress      INTEGER NOT NULL DEFAULT 0,
    current_stage TEXT NOT NULL DEFAULT 'queued',
    message       TEXT NOT NULL DEFAULT '',
    stages        TEXT NOT NULL DEFAULT '[]',
    package_id    TEXT,
    script_id     TEXT,
    warnings      TEXT NOT NULL DEFAULT '[]',
    notes         TEXT NOT NULL DEFAULT '[]',
    error         TEXT,
    cancelled     INTEGER NOT NULL DEFAULT 0,
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks(status);
CREATE INDEX IF NOT EXISTS idx_tasks_created ON tasks(created_at DESC);

CREATE TABLE IF NOT EXISTS knowledge_packages (
    package_id     TEXT PRIMARY KEY,
    schema_version TEXT NOT NULL,
    query          TEXT NOT NULL,
    payload        TEXT NOT NULL,
    created_at     TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_pkg_query ON knowledge_packages(query);

CREATE TABLE IF NOT EXISTS scripts (
    script_id  TEXT PRIMARY KEY,
    package_id TEXT NOT NULL,
    depth      TEXT NOT NULL,
    payload    TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(package_id, depth)
);

CREATE INDEX IF NOT EXISTS idx_script_pkg ON scripts(package_id);

CREATE TABLE IF NOT EXISTS trace_events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id     TEXT NOT NULL,
    stage       TEXT NOT NULL,
    status      TEXT NOT NULL,
    duration_ms INTEGER,
    detail      TEXT,
    created_at  TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_trace_task ON trace_events(task_id, id);

CREATE TABLE IF NOT EXISTS cache_entries (
    cache_key  TEXT PRIMARY KEY,
    kind       TEXT NOT NULL,
    value      TEXT NOT NULL,
    meta       TEXT,
    hit_count  INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_cache_kind ON cache_entries(kind);

-- 候选级轨迹：一个任务一行，payload 是该任务全部候选的 JSON。
-- 独立于 KnowledgePackage，不动 Schema v1.0。
CREATE TABLE IF NOT EXISTS candidate_traces (
    task_id    TEXT PRIMARY KEY,
    package_id TEXT,
    payload    TEXT NOT NULL,
    created_at TEXT NOT NULL
);

-- 内测埋点：最小事件表，不接第三方分析平台。
CREATE TABLE IF NOT EXISTS usage_events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    event_name  TEXT NOT NULL,
    session_id  TEXT,
    task_id     TEXT,
    package_id  TEXT,
    payload     TEXT,
    client_ts   TEXT,
    created_at  TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_events_name_time ON usage_events(event_name, created_at);
CREATE INDEX IF NOT EXISTS idx_events_task ON usage_events(task_id);
"""


def init_db(path: Path | None = None) -> Path:
    """建库建表。可重复调用。"""
    db = path or db_path()
    db.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db) as conn:
        conn.execute("PRAGMA journal_mode=WAL")      # 读写并发更好
        conn.execute("PRAGMA foreign_keys=ON")
        conn.executescript(SCHEMA)
        _migrate(conn)
        conn.commit()
    return db


def _migrate(conn: sqlite3.Connection) -> None:
    """轻量迁移：给已有库补新列。

    SQLite 的 ALTER TABLE 只支持 ADD COLUMN，够用。
    加列必须带默认值，否则已有行会变成 NULL 导致反序列化失败。
    """
    cols = {row[1] for row in conn.execute("PRAGMA table_info(tasks)")}
    if "notes" in cols:
        return
    try:
        conn.execute("ALTER TABLE tasks ADD COLUMN notes TEXT NOT NULL DEFAULT '[]'")
    except sqlite3.OperationalError as exc:
        # duplicate column：并发初始化时另一个连接先加了。
        # 这不是错误，忽略即可。
        if "duplicate column" not in str(exc).lower():
            raise


@contextmanager
def get_conn(path: Path | None = None) -> Iterator[sqlite3.Connection]:
    """取连接，自动提交/回滚。

    用法：
        with get_conn() as conn:
            conn.execute(...)
    """
    db = path or db_path()
    conn = sqlite3.connect(db, timeout=10.0)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def reset_db(path: Path | None = None) -> None:
    """清空所有表（测试用）。

    **文件或表不存在时要建出来，不能直接返回。**

    之前的实现是「文件存在 → DELETE，不存在 → return」，导致：
        本地有库文件  → 测试全过
        全新服务器    → 没建表 → 后续所有用例报 no such table

    这个问题在开发机上永远发现不了，因为开发机的库文件一直存在。
    部署到干净环境才第一次暴露 —— 属于「测试假设了本地状态」的典型。
    """
    db = path or db_path()
    # 文件不存在时 init_db 会建库建表；存在时也能幂等地补齐缺失的表
    init_db(db)
    with sqlite3.connect(db) as conn:
        for table in ("tasks", "knowledge_packages", "scripts", "trace_events",
                      "cache_entries", "candidate_traces", "usage_events"):
            conn.execute(f"DELETE FROM {table}")
        conn.commit()
