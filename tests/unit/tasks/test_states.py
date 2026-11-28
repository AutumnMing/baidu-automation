"""任务状态机测试."""

from __future__ import annotations

from baidu_automation.tasks.states import (
    TaskStatus,
    TaskType,
    can_transition,
    is_terminal,
)


def test_pending_can_start_or_cancel():
    assert can_transition(TaskStatus.PENDING, TaskStatus.RUNNING)
    assert can_transition(TaskStatus.PENDING, TaskStatus.CANCELLED)
    assert not can_transition(TaskStatus.PENDING, TaskStatus.COMPLETED)


def test_running_can_finish_or_pause():
    for target in (
        TaskStatus.COMPLETED,
        TaskStatus.FAILED,
        TaskStatus.CANCELLED,
        TaskStatus.PAUSED,
    ):
        assert can_transition(TaskStatus.RUNNING, target)


def test_terminal_states_have_no_outgoing(self=None):
    for status in (TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.CANCELLED):
        assert is_terminal(status)
        assert not can_transition(status, TaskStatus.RUNNING)


def test_failed_and_cancelled_can_requeue():
    assert can_transition(TaskStatus.FAILED, TaskStatus.PENDING)
    assert can_transition(TaskStatus.CANCELLED, TaskStatus.PENDING)


def test_task_types_are_strings():
    assert TaskType.UPLOAD == "UPLOAD"
    assert TaskType.COMPRESS == "COMPRESS"
    assert TaskStatus.RUNNING.value == "RUNNING"
