"""任务持久化: SQLite.

每次操作独立打开连接, 避免多线程共享同一连接; 使用 WAL 提升并发读写表现。
"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

from baidu_automation.core.config import Settings, get_settings
from baidu_automation.core.exceptions import StorageError
from baidu_automation.tasks.models import Task
from baidu_automation.tasks.states import TaskStatus, TaskType

_SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    type        TEXT NOT NULL,
    source      TEXT NOT NULL,
    target      TEXT NOT NULL,
    size        INTEGER NOT NULL DEFAULT 0,
    transferred INTEGER NOT NULL DEFAULT 0,
    status      TEXT NOT NULL,
    error       TEXT NOT NULL DEFAULT '',
    owner_pid   INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks(status);
"""


class TaskStore:
    """任务记录的增删改查."""

    def __init__(self, path: Path) -> None:
        self._path = path

    @classmethod
    def default(cls, settings: Settings | None = None) -> TaskStore:
        settings = settings or get_settings()
        return cls(settings.profile_dir / "tasks.db")

    @property
    def path(self) -> Path:
        return self._path

    def initialize(self) -> None:
        """创建表结构, 幂等."""
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            with closing(self._connect()) as conn:
                conn.executescript(_SCHEMA)
                # 旧库没有 owner_pid 列, 幂等补齐
                columns = {row[1] for row in conn.execute("PRAGMA table_info(tasks)")}
                if "owner_pid" not in columns:
                    conn.execute(
                        "ALTER TABLE tasks ADD COLUMN owner_pid INTEGER NOT NULL DEFAULT 0"
                    )
                conn.commit()
        except sqlite3.Error as exc:
            raise StorageError("初始化任务库失败", detail=str(exc)) from exc

    def add(self, task: Task) -> Task:
        """插入任务并回填 id."""
        try:
            with closing(self._connect()) as conn:
                cursor = conn.execute(
                    "INSERT INTO tasks (type, source, target, size, transferred, status,"
                    " error, owner_pid, created_at, updated_at)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        task.type.value,
                        task.source,
                        task.target,
                        task.size,
                        task.transferred,
                        task.status.value,
                        task.error,
                        task.owner_pid,
                        task.created_at,
                        task.updated_at,
                    ),
                )
                conn.commit()
                task.id = int(cursor.lastrowid or 0)
        except sqlite3.Error as exc:
            raise StorageError("写入任务失败", detail=str(exc)) from exc
        return task

    def update(self, task: Task) -> None:
        if task.id is None:
            raise StorageError("任务尚未持久化, 无法更新")
        try:
            with closing(self._connect()) as conn:
                conn.execute(
                    "UPDATE tasks SET size=?, transferred=?, status=?, error=?, owner_pid=?,"
                    " updated_at=? WHERE id=?",
                    (
                        task.size,
                        task.transferred,
                        task.status.value,
                        task.error,
                        task.owner_pid,
                        task.updated_at,
                        task.id,
                    ),
                )
                conn.commit()
        except sqlite3.Error as exc:
            raise StorageError("更新任务失败", detail=str(exc)) from exc

    def get(self, task_id: int) -> Task | None:
        try:
            with closing(self._connect()) as conn:
                row = conn.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
        except sqlite3.Error as exc:
            raise StorageError("读取任务失败", detail=str(exc)) from exc
        return _row_to_task(row) if row else None

    def list(
        self,
        *,
        status: TaskStatus | None = None,
        limit: int = 50,
    ) -> list[Task]:
        query = "SELECT * FROM tasks"
        params: list[object] = []
        if status is not None:
            query += " WHERE status=?"
            params.append(status.value)
        query += " ORDER BY id DESC LIMIT ?"
        params.append(limit)
        try:
            with closing(self._connect()) as conn:
                rows = conn.execute(query, params).fetchall()
        except sqlite3.Error as exc:
            raise StorageError("读取任务列表失败", detail=str(exc)) from exc
        return [_row_to_task(row) for row in rows]

    def _connect(self) -> sqlite3.Connection:
        try:
            conn = sqlite3.connect(self._path, timeout=10)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL")
            return conn
        except sqlite3.Error as exc:
            raise StorageError("打开任务库失败", detail=str(exc)) from exc


def _row_to_task(row: sqlite3.Row) -> Task:
    return Task(
        id=int(row["id"]),
        type=TaskType(row["type"]),
        source=str(row["source"]),
        target=str(row["target"]),
        size=int(row["size"]),
        transferred=int(row["transferred"]),
        status=TaskStatus(row["status"]),
        error=str(row["error"]),
        owner_pid=int(row["owner_pid"]),
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
    )
