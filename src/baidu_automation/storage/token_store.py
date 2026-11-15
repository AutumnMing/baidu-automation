"""令牌持久化.

Windows 下使用 DPAPI(CryptProtectData) 加密, 只能由同一用户在同一台机器解密;
其他平台降级为 0600 权限的明文文件, 并在文档中标注限制.
"""

from __future__ import annotations

import ctypes
import json
import os
import sys
import time
from pathlib import Path

from pydantic import BaseModel, ConfigDict, ValidationError

from baidu_automation.core.config import Settings, get_settings
from baidu_automation.core.exceptions import StorageError

DPAPI_MAGIC = b"BDDPAPI1\n"
PLAIN_MAGIC = b"BDPLAIN1\n"

# CryptProtectData / CryptUnprotectData 的 UI 策略: 禁止弹窗
_CRYPTPROTECT_UI_FORBIDDEN = 0x1


class TokenData(BaseModel):
    """落盘的令牌内容."""

    model_config = ConfigDict(extra="ignore")

    access_token: str
    refresh_token: str = ""
    scope: str = ""
    expires_at: int = 0
    obtained_at: int = 0

    @property
    def is_expired(self) -> bool:
        return self.expires_at > 0 and self.expires_at <= int(time.time())

    def expires_in_seconds(self) -> int:
        """距离过期还有多少秒, 已过期返回 0."""
        if self.expires_at <= 0:
            return 0
        return max(0, self.expires_at - int(time.time()))


class TokenStore:
    """令牌文件的读写与加密."""

    def __init__(self, path: Path) -> None:
        self._path = path

    @classmethod
    def default(cls, settings: Settings | None = None) -> TokenStore:
        settings = settings or get_settings()
        return cls(settings.user_config_dir / "token.dat")

    @property
    def path(self) -> Path:
        return self._path

    def exists(self) -> bool:
        return self._path.exists()

    def load(self) -> TokenData | None:
        """读取令牌; 文件不存在返回 None."""
        if not self._path.exists():
            return None
        try:
            blob = self._path.read_bytes()
        except OSError as exc:
            raise StorageError("读取令牌文件失败", detail=str(exc)) from exc

        raw = _unprotect(blob)
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as exc:
            raise StorageError("令牌文件内容损坏, 请重新登录", detail=str(exc)) from exc
        try:
            return TokenData.model_validate(payload)
        except ValidationError as exc:
            raise StorageError("令牌文件字段不完整, 请重新登录", detail=str(exc)) from exc

    def save(self, data: TokenData) -> None:
        raw = json.dumps(data.model_dump(), ensure_ascii=False).encode("utf-8")
        blob = _protect(raw)
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            # 直接覆盖写入: 部分 Windows 环境(受策略或安全软件影响)不允许同目录 rename,
            # 会报 WinError 17. 令牌文件很小, 写入中断最多导致需要重新登录.
            self._path.write_bytes(blob)
            if sys.platform != "win32":
                os.chmod(self._path, 0o600)
        except OSError as exc:
            raise StorageError("保存令牌失败", detail=str(exc)) from exc

    def clear(self) -> None:
        try:
            self._path.unlink(missing_ok=True)
        except OSError as exc:
            raise StorageError("删除令牌文件失败", detail=str(exc)) from exc


# ---------------------------------------------------------------- 加密实现


def _protect(raw: bytes) -> bytes:
    if sys.platform == "win32":
        return DPAPI_MAGIC + _dpapi_call("CryptProtectData", raw)
    return PLAIN_MAGIC + raw


def _unprotect(blob: bytes) -> bytes:
    if blob.startswith(DPAPI_MAGIC):
        if sys.platform != "win32":
            raise StorageError("令牌由 DPAPI 加密, 当前平台无法解密, 请重新登录")
        return _dpapi_call("CryptUnprotectData", blob[len(DPAPI_MAGIC) :])
    if blob.startswith(PLAIN_MAGIC):
        return blob[len(PLAIN_MAGIC) :]
    raise StorageError("令牌文件格式无法识别, 请重新登录")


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
