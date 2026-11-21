"""跨进程文件锁测试."""

from __future__ import annotations

import pytest

from baidu_automation.core.lock import FileLock, LockTimeout


def test_lock_can_be_reused(tmp_path):
    path = tmp_path / "sub" / "token.lock"

    with FileLock(path):
        assert path.exists()

    with FileLock(path):
        pass


def test_timeout_when_lock_is_held(tmp_path):
    path = tmp_path / "token.lock"

    with (
        FileLock(path),
        pytest.raises(LockTimeout),
        FileLock(path, timeout=0.1, poll_interval=0.01),
    ):
        pass
