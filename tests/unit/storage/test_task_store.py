"""任务持久化测试."""

from __future__ import annotations

import sqlite3

from baidu_automation.storage.task_store import TaskStore
from baidu_automation.tasks.models import Task
from baidu_automation.tasks.states import TaskStatus, TaskType


def make_store(tmp_path) -> TaskStore:
    store = TaskStore(tmp_path / "tasks.db")
    store.initialize()
    return store


def test_add_assigns_id(tmp_path):
    store = make_store(tmp_path)
    task = store.add(Task(type=TaskType.UPLOAD, source="a.txt", target="/apps/a.txt"))
    assert task.id == 1
    assert store.get(1) is not None


def test_roundtrip_fields(tmp_path):
    store = make_store(tmp_path)
    created = store.add(
        Task(type=TaskType.DOWNLOAD, source="/apps/a.bin", target="a.bin", size=100)
    )
    loaded = store.get(created.id or 0)
    assert loaded is not None
    assert loaded.type is TaskType.DOWNLOAD
    assert loaded.source == "/apps/a.bin"
    assert loaded.size == 100
    assert loaded.status is TaskStatus.PENDING


def test_update_persists_status(tmp_path):
    store = make_store(tmp_path)
    task = store.add(Task(type=TaskType.UPLOAD, source="a", target="/apps/a"))
    task.status = TaskStatus.RUNNING
    task.transferred = 50
    store.update(task)

    loaded = store.get(task.id or 0)
    assert loaded is not None
    assert loaded.status is TaskStatus.RUNNING
    assert loaded.transferred == 50


def test_reopen_keeps_data(tmp_path):
    make_store(tmp_path).add(Task(type=TaskType.UPLOAD, source="a", target="/apps/a"))

    reopened = TaskStore(tmp_path / "tasks.db")
    reopened.initialize()
    tasks = reopened.list()
    assert len(tasks) == 1


def test_list_filters_by_status(tmp_path):
    store = make_store(tmp_path)
    store.add(Task(type=TaskType.UPLOAD, source="a", target="/apps/a"))
    done = store.add(Task(type=TaskType.UPLOAD, source="b", target="/apps/b"))
    done.status = TaskStatus.COMPLETED
    store.update(done)

    pending = store.list(status=TaskStatus.PENDING)
    completed = store.list(status=TaskStatus.COMPLETED)
    assert len(pending) == 1
    assert len(completed) == 1
    assert len(store.list()) == 2


def test_list_is_newest_first(tmp_path):
    store = make_store(tmp_path)
    for index in range(3):
        store.add(Task(type=TaskType.UPLOAD, source=str(index), target="/apps/x"))
    ids = [task.id for task in store.list()]
    assert ids == [3, 2, 1]


def test_get_missing_returns_none(tmp_path):
    assert make_store(tmp_path).get(999) is None


def test_owner_pid_roundtrip(tmp_path):
    store = make_store(tmp_path)
    task = store.add(Task(type=TaskType.UPLOAD, source="a", target="/apps/a", owner_pid=1234))

    assert store.get(task.id or 0).owner_pid == 1234  # type: ignore[union-attr]


def test_initialize_adds_owner_pid_to_old_database(tmp_path):
    db = tmp_path / "tasks.db"
    conn = sqlite3.connect(db)
    conn.executescript(
        """
        CREATE TABLE tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            type TEXT NOT NULL,
            source TEXT NOT NULL,
            target TEXT NOT NULL,
            size INTEGER NOT NULL DEFAULT 0,
            transferred INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL,
            error TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        """
    )
    conn.execute(
        "INSERT INTO tasks (type, source, target, status, created_at, updated_at)"
        " VALUES ('UPLOAD', 'a', '/apps/a', 'PENDING', 'now', 'now')"
    )
    conn.commit()
    conn.close()

    store = TaskStore(db)
    store.initialize()

    task = store.get(1)
    assert task is not None
    assert task.owner_pid == 0
