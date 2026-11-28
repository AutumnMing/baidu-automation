"""任务管理器测试: 状态流转、取消与恢复."""

from __future__ import annotations

import pytest

from baidu_automation.core.exceptions import TaskError
from baidu_automation.storage.task_store import TaskStore
from baidu_automation.tasks.manager import TaskManager
from baidu_automation.tasks.states import TaskStatus, TaskType


def make_manager(tmp_path) -> TaskManager:
    return TaskManager(TaskStore(tmp_path / "tasks.db"))


def test_create_starts_pending(tmp_path):
    manager = make_manager(tmp_path)
    task = manager.create(TaskType.UPLOAD, "a.txt", "/apps/a.txt", size=10)
    assert task.id is not None
    assert task.status is TaskStatus.PENDING
    assert manager.get(task.id).source == "a.txt"


def test_lifecycle_complete(tmp_path):
    manager = make_manager(tmp_path)
    task = manager.create(TaskType.UPLOAD, "a", "/apps/a", size=100)

    manager.start(task)
    assert manager.get(task.id or 0).status is TaskStatus.RUNNING

    manager.complete(task)
    loaded = manager.get(task.id or 0)
    assert loaded.status is TaskStatus.COMPLETED
    assert loaded.transferred == 100


def test_update_persists_progress_without_status_change(tmp_path):
    manager = make_manager(tmp_path)
    task = manager.create(TaskType.COMPRESS, "a", "a.7z", size=100)
    manager.start(task)

    task.transferred = 40
    manager.update(task)

    loaded = manager.get(task.id or 0)
    assert loaded.transferred == 40
    assert loaded.status is TaskStatus.RUNNING


def test_invalid_transition_raises(tmp_path):
    manager = make_manager(tmp_path)
    task = manager.create(TaskType.UPLOAD, "a", "/apps/a")
    with pytest.raises(TaskError):
        manager.complete(task)


def test_fail_records_error(tmp_path):
    manager = make_manager(tmp_path)
    task = manager.create(TaskType.UPLOAD, "a", "/apps/a")
    manager.start(task)
    manager.fail(task, "容量不足")
    assert manager.get(task.id or 0).error == "容量不足"


def test_cancel_pending(tmp_path):
    manager = make_manager(tmp_path)
    task = manager.create(TaskType.UPLOAD, "a", "/apps/a")

    cancelled = manager.cancel(task.id or 0)

    assert cancelled.status is TaskStatus.CANCELLED
    assert cancelled.error == "用户取消"


def test_cancel_running_only_signals(tmp_path):
    manager = make_manager(tmp_path)
    task = manager.create(TaskType.UPLOAD, "a", "/apps/a")
    manager.start(task)

    manager.cancel(task.id or 0)

    # 运行中的任务不会被强行改状态, 由执行方在下一个检查点收尾
    assert manager.get(task.id or 0).status is TaskStatus.RUNNING
    assert manager.is_cancelled(task) is True


def test_cancel_running_is_visible_to_other_manager(tmp_path):
    store = TaskStore(tmp_path / "tasks.db")
    runner = TaskManager(store)
    task = runner.create(TaskType.COMPRESS, "a", "a.7z")
    runner.start(task)

    TaskManager(store).cancel(task.id or 0)

    assert runner.is_cancelled(task) is True
    assert runner.get(task.id or 0).status is TaskStatus.RUNNING


def test_terminal_transition_clears_cancel_marker(tmp_path):
    manager = make_manager(tmp_path)
    task = manager.create(TaskType.UPLOAD, "a", "/apps/a")
    manager.start(task)
    manager.cancel(task.id or 0)
    marker = tmp_path / "cancel" / f"{task.id}.cancel"
    assert marker.exists()

    manager.transition(task, TaskStatus.CANCELLED)

    assert not marker.exists()


def test_resume_clears_stale_cancel_marker(tmp_path):
    manager = make_manager(tmp_path)
    task = manager.create(TaskType.UPLOAD, "a", "/apps/a")
    manager.start(task)
    manager.cancel(task.id or 0)
    manager.pause(task, "中断")
    marker = tmp_path / "cancel" / f"{task.id}.cancel"
    assert marker.exists()

    resumed = manager.resume(task.id or 0)

    assert resumed.status is TaskStatus.RUNNING
    assert not marker.exists()


def test_cancel_completed_raises(tmp_path):
    manager = make_manager(tmp_path)
    task = manager.create(TaskType.UPLOAD, "a", "/apps/a")
    manager.start(task)
    manager.complete(task)

    with pytest.raises(TaskError):
        manager.cancel(task.id or 0)


def test_recover_marks_running_as_paused(tmp_path):
    store = TaskStore(tmp_path / "tasks.db")
    manager = TaskManager(store)
    task = manager.create(TaskType.DOWNLOAD, "/apps/a.bin", "a.bin")
    manager.start(task)
    # 模拟持有进程已经退出(0 表示旧版本记录或未知持有者)
    task.owner_pid = 0
    store.update(task)

    # 新进程启动
    recovered = TaskManager(store).recover()

    assert [item.id for item in recovered] == [task.id]
    loaded = manager.get(task.id or 0)
    assert loaded.status is TaskStatus.PAUSED
    assert "上次运行未完成" in loaded.error


def test_recover_skips_task_owned_by_live_process(tmp_path):
    store = TaskStore(tmp_path / "tasks.db")
    manager = TaskManager(store)
    task = manager.create(TaskType.DOWNLOAD, "/apps/a.bin", "a.bin")
    manager.start(task)

    # 持有者就是当前进程, 说明任务仍在运行
    recovered = TaskManager(store).recover()

    assert recovered == []
    assert manager.get(task.id or 0).status is TaskStatus.RUNNING


def test_resume_paused_task(tmp_path):
    manager = make_manager(tmp_path)
    task = manager.create(TaskType.DOWNLOAD, "/apps/a.bin", "a.bin")
    manager.start(task)
    manager.pause(task, "中断")

    resumed = manager.resume(task.id or 0)

    assert resumed.status is TaskStatus.RUNNING


def test_resume_failed_task(tmp_path):
    manager = make_manager(tmp_path)
    task = manager.create(TaskType.DOWNLOAD, "/apps/a.bin", "a.bin")
    manager.start(task)
    manager.fail(task, "网络错误")

    resumed = manager.resume(task.id or 0)
    assert resumed.status is TaskStatus.RUNNING


def test_resume_completed_task_raises(tmp_path):
    manager = make_manager(tmp_path)
    task = manager.create(TaskType.UPLOAD, "a", "/apps/a")
    manager.start(task)
    manager.complete(task)

    with pytest.raises(TaskError):
        manager.resume(task.id or 0)


def test_resumable_lists_paused(tmp_path):
    manager = make_manager(tmp_path)
    paused = manager.create(TaskType.UPLOAD, "a", "/apps/a")
    manager.start(paused)
    manager.pause(paused, "中断")
    manager.create(TaskType.UPLOAD, "b", "/apps/b")

    resumable = manager.resumable()
    assert [task.id for task in resumable] == [paused.id]


def test_list_tasks_filters(tmp_path):
    manager = make_manager(tmp_path)
    first = manager.create(TaskType.UPLOAD, "a", "/apps/a")
    manager.start(first)
    manager.complete(first)
    manager.create(TaskType.UPLOAD, "b", "/apps/b")

    assert len(manager.list_tasks(status=TaskStatus.PENDING)) == 1
    assert len(manager.list_tasks()) == 2
