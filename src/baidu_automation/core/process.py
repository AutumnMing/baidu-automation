"""进程存活检测, 用于判断任务是否仍由某个进程持有."""

from __future__ import annotations

import ctypes
import os
import sys

# Windows 的 ERROR_ACCESS_DENIED: 无权打开通常意味着进程仍然存在
_ERROR_ACCESS_DENIED = 5


def pid_alive(pid: int) -> bool:
    """判断 PID 是否仍存活; 0 或负数视为无效."""
    if pid <= 0:
        return False
    if pid == os.getpid():
        return True
    if sys.platform == "win32":
        return _pid_alive_windows(pid)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        # 进程存在但没有权限发送信号
        return True
    return True


def _pid_alive_windows(pid: int) -> bool:
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    process_query_limited_information = 0x1000
    kernel32.OpenProcess.argtypes = [ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong]
    kernel32.OpenProcess.restype = ctypes.c_void_p
    handle = kernel32.OpenProcess(process_query_limited_information, 0, pid)
    if handle:
        kernel32.CloseHandle(handle)
        return True
    return ctypes.get_last_error() == _ERROR_ACCESS_DENIED
