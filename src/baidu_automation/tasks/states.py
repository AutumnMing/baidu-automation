"""任务状态与合法状态转换."""

from __future__ import annotations

from enum import StrEnum


class TaskStatus(StrEnum):
    """任务生命周期状态."""

    PENDING = "PENDING"
    RUNNING = "RUNNING"
    PAUSED = "PAUSED"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class TaskType(StrEnum):
    """任务类型."""

    UPLOAD = "UPLOAD"
    DOWNLOAD = "DOWNLOAD"
    COMPRESS = "COMPRESS"


TERMINAL_STATUSES = frozenset({TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.CANCELLED})

_ALLOWED: dict[TaskStatus, frozenset[TaskStatus]] = {
    TaskStatus.PENDING: frozenset({TaskStatus.RUNNING, TaskStatus.CANCELLED}),
    TaskStatus.RUNNING: frozenset(
        {
            TaskStatus.COMPLETED,
            TaskStatus.FAILED,
            TaskStatus.CANCELLED,
            TaskStatus.PAUSED,
        }
    ),
    TaskStatus.PAUSED: frozenset({TaskStatus.RUNNING, TaskStatus.CANCELLED}),
    TaskStatus.COMPLETED: frozenset(),
    TaskStatus.FAILED: frozenset({TaskStatus.PENDING}),
    TaskStatus.CANCELLED: frozenset({TaskStatus.PENDING}),
}


def can_transition(current: TaskStatus, target: TaskStatus) -> bool:
    """判断状态转换是否合法."""
    return target in _ALLOWED.get(current, frozenset())


def is_terminal(status: TaskStatus) -> bool:
    return status in TERMINAL_STATUSES
