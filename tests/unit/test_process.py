"""进程存活检测测试."""

from __future__ import annotations

import os

from baidu_automation.core.process import pid_alive


def test_current_process_is_alive():
    assert pid_alive(os.getpid()) is True


def test_invalid_pid_is_not_alive():
    assert pid_alive(0) is False
    assert pid_alive(-1) is False
