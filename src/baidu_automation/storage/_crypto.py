"""本地敏感数据加解密与受保护文件读写.

Windows 下使用 DPAPI(CryptProtectData) 加密, 只能由同一用户在同一台机器解密;
其他平台降级为 0600 权限的明文文件.
"""

from __future__ import annotations

import ctypes
import json
import os
import sys
from pathlib import Path
from typing import Any

from baidu_automation.core.exceptions import StorageError

DPAPI_MAGIC = b"BDDPAPI1\n"
PLAIN_MAGIC = b"BDPLAIN1\n"

# CryptProtectData / CryptUnprotectData 的 UI 策略: 禁止弹窗
_CRYPTPROTECT_UI_FORBIDDEN = 0x1


def protect(raw: bytes) -> bytes:
    """按当前平台对明文字节加密或添加格式头."""
    if sys.platform == "win32":
        return DPAPI_MAGIC + _dpapi_call("CryptProtectData", raw)
    return PLAIN_MAGIC + raw


def unprotect(blob: bytes, *, label: str = "敏感文件") -> bytes:
    """解密或校验格式头后返回明文字节."""
    if blob.startswith(DPAPI_MAGIC):
        if sys.platform != "win32":
            raise StorageError(f"{label}由 DPAPI 加密, 当前平台无法解密")
        return _dpapi_call("CryptUnprotectData", blob[len(DPAPI_MAGIC) :])
    if blob.startswith(PLAIN_MAGIC):
        return blob[len(PLAIN_MAGIC) :]
    raise StorageError(f"{label}格式无法识别")


def read_protected_json(path: Path, *, label: str) -> Any | None:
    """读取受保护的 JSON 文件; 文件不存在时返回 None."""
    if not path.exists():
        return None
    try:
        blob = path.read_bytes()
    except OSError as exc:
        raise StorageError(f"读取{label}失败", detail=str(exc)) from exc

    raw = unprotect(blob, label=label)
    try:
        return json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise StorageError(f"{label}内容损坏", detail=str(exc)) from exc


def write_protected_json(path: Path, payload: dict[str, Any], *, label: str) -> None:
    """将字典序列化并加密写入磁盘."""
    raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    blob = protect(raw)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        # 直接覆盖写入: 部分 Windows 环境(受策略或安全软件影响)不允许同目录 rename,
        # 会报 WinError 17. 凭据/令牌文件很小, 直接覆盖即可.
        path.write_bytes(blob)
        if sys.platform != "win32":
            os.chmod(path, 0o600)
    except OSError as exc:
        raise StorageError(f"保存{label}失败", detail=str(exc)) from exc


class _DataBlob(ctypes.Structure):
    _fields_ = [
        ("cbData", ctypes.c_ulong),
        ("pbData", ctypes.POINTER(ctypes.c_char)),
    ]


def _dpapi_call(function_name: str, raw: bytes) -> bytes:
    """调用 DPAPI 加解密, 仅 Windows 可用."""
    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    buffer = ctypes.create_string_buffer(raw, len(raw))
    blob_in = _DataBlob(len(raw), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char)))
    blob_out = _DataBlob()

    function = getattr(crypt32, function_name)
    function.argtypes = [
        ctypes.POINTER(_DataBlob),
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_ulong,
        ctypes.POINTER(_DataBlob),
    ]
    function.restype = ctypes.c_int

    ok = function(
        ctypes.byref(blob_in),
        None,
        None,
        None,
        None,
        _CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(blob_out),
    )
    if not ok:
        error = ctypes.WinError(ctypes.get_last_error())
        raise StorageError("DPAPI 加解密失败", detail=str(error))
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        kernel32.LocalFree(blob_out.pbData)
