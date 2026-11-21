"""任务管理器: 状态流转、取消与中断恢复."""

from __future__ import annotations

import os
import threading
from datetime import datetime

from baidu_automation.core.exceptions import TaskError
from baidu_automation.core.process import pid_alive
from baidu_automation.storage.task_store import TaskStore
from baidu_automation.tasks.models import Task
from baidu_automation.tasks.states import (
    TaskStatus,
    TaskType,
    can_transition,
    is_terminal,
)


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


class TaskManager:
    """任务生命周期的唯一入口."""

    def __init__(self, store: TaskStore) -> None:
        self._store = store
        self._store.initialize()
        self._cancel_events: dict[int, threading.Event] = {}
        self._lock = threading.Lock()

    # --- 创建与查询

    def create(
        self,
        task_type: TaskType,
        source: str,
        target: str,
        *,
        size: int = 0,
    ) -> Task:
        return self._store.add(Task(type=task_type, source=source, target=target, size=size))

    def get(self, task_id: int) -> Task:
        task = self._store.get(task_id)
        if task is None:
            raise TaskError("任务不存在", detail=f"task_id={task_id}")
        return task

    def list_tasks(
        self,
        *,
        status: TaskStatus | None = None,
        limit: int = 50,
    ) -> list[Task]:
        return self._store.list(status=status, limit=limit)

    def resumable(self) -> list[Task]:
        return self._store.list(status=TaskStatus.PAUSED)

    # --- 状态流转

    def transition(
        self,
        task: Task,
        status: TaskStatus,
        *,
        error: str = "",
        transferred: int | None = None,
    ) -> Task:
        if not can_transition(task.status, status):
            raise TaskError(
                f"任务状态不能从 {task.status.value} 变为 {status.value}",
                detail=f"task_id={task.id}",
            )
        task.status = status
        task.updated_at = _now()
        if error:
            task.error = error
        if transferred is not None:
            task.transferred = transferred
        self._store.update(task)
        if is_terminal(status) and task.id is not None:
            with self._lock:
                self._cancel_events.pop(task.id, None)
        return task

    def start(self, task: Task) -> Task:
        # 记录持有者, 供其他进程判断该 RUNNING 任务是否仍然有效
        task.owner_pid = os.getpid()
        return self.transition(task, TaskStatus.RUNNING)

    def complete(self, task: Task, *, transferred: int | None = None) -> Task:
        return self.transition(
            task,
            TaskStatus.COMPLETED,
            transferred=transferred if transferred is not None else task.size,
        )

    def fail(self, task: Task, error: str) -> Task:
        return self.transition(task, TaskStatus.FAILED, error=error)

    def pause(self, task: Task, error: str = "") -> Task:
        return self.transition(task, TaskStatus.PAUSED, error=error)

    # --- 取消

    def cancel_event(self, task_id: int) -> threading.Event:
        """取任务的取消信号; 批量任务在每个文件开始前检查."""
        with self._lock:
            return self._cancel_events.setdefault(task_id, threading.Event())

    def is_cancelled(self, task: Task) -> bool:
        return task.id is not None and self.cancel_event(task.id).is_set()

    def cancel(self, task_id: int) -> Task:
        """取消任务: 运行中的只发信号, 未开始或已暂停的直接置为已取消."""
        task = self.get(task_id)
        if task.is_terminal:
            raise TaskError("任务已结束, 无法取消", detail=task.status.value)
        self.cancel_event(task_id).set()
        if task.status in (TaskStatus.PENDING, TaskStatus.PAUSED):
            return self.transition(task, TaskStatus.CANCELLED, error="用户取消")
        return task

    # --- 恢复

    def recover(self) -> list[Task]:
        """把上次进程中断的 RUNNING 任务标为 PAUSED, 返回这些任务.

        持有进程仍存活的任务(例如另一个终端正在跑)保持原状。
        """
        interrupted: list[Task] = []
        for task in self._store.list(status=TaskStatus.RUNNING, limit=1000):
            if pid_alive(task.owner_pid):
                continue
            self.transition(
                task,
                TaskStatus.PAUSED,
                error="上次运行未完成, 可执行 bd task resume 恢复",
            )
            interrupted.append(task)
        return interrupted

    def resume(self, task_id: int) -> Task:
        """把已暂停或失败的任务重新置为待执行."""
        task = self.get(task_id)
        if task.status == TaskStatus.PAUSED:
            return self.transition(task, TaskStatus.RUNNING)
        if task.status in (TaskStatus.FAILED, TaskStatus.CANCELLED):
            self.transition(task, TaskStatus.PENDING)
            return self.transition(task, TaskStatus.RUNNING)
        raise TaskError("该任务当前不可恢复", detail=task.status.value)
