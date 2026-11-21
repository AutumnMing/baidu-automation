"""跨进程文件锁.

Windows 使用 msvcrt.locking, 其他平台使用 fcntl.flock, 统一为上下文管理器。
用于令牌刷新等需要互斥的短临界区。
"""

from __future__ import annotations

import contextlib
import sys
import time
from pathlib import Path
from types import TracebackType
from typing import IO

from baidu_automation.core.exceptions import StorageError

if sys.platform == "win32":
    import msvcrt
else:
    import fcntl


class LockTimeout(StorageError):
    """在超时时间内未能获得文件锁."""


class FileLock:
    """基于锁文件的跨进程互斥锁."""

    def __init__(
        self,
        path: Path,
        *,
        timeout: float = 30.0,
        poll_interval: float = 0.05,
    ) -> None:
        self._path = path
        self._timeout = timeout
        self._poll_interval = poll_interval
        self._handle: IO[bytes] | None = None

    def __enter__(self) -> FileLock:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        handle = self._path.open("a+b")
        deadline = time.monotonic() + self._timeout
        while True:
            try:
                self._acquire(handle)
            except OSError:
                if time.monotonic() >= deadline:
                    handle.close()
                    raise LockTimeout("等待文件锁超时", detail=str(self._path)) from None
                time.sleep(self._poll_interval)
            else:
                self._handle = handle
                return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        handle = self._handle
        if handle is None:
            return
        try:
            self._release(handle)
        finally:
            handle.close()
            self._handle = None

    @staticmethod
    def _acquire(handle: IO[bytes]) -> None:
        if sys.platform == "win32":
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)

    @staticmethod
    def _release(handle: IO[bytes]) -> None:
        if sys.platform == "win32":
            handle.seek(0)
            with contextlib.suppress(OSError):
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
