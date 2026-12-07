"""令牌持久化.

Windows 下使用 DPAPI(CryptProtectData) 加密, 只能由同一用户在同一台机器解密;
其他平台降级为 0600 权限的明文文件, 并在文档中标注限制.
"""

from __future__ import annotations

import time
from pathlib import Path

from pydantic import BaseModel, ConfigDict, ValidationError

from baidu_automation.core.config import Settings, get_settings
from baidu_automation.core.exceptions import StorageError
from baidu_automation.storage._crypto import (
    DPAPI_MAGIC,
    PLAIN_MAGIC,
    read_protected_json,
    write_protected_json,
)

__all__ = ["DPAPI_MAGIC", "PLAIN_MAGIC", "TokenData", "TokenStore"]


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
        return cls(settings.profile_dir / "token.dat")

    @property
    def path(self) -> Path:
        return self._path

    def exists(self) -> bool:
        return self._path.exists()

    def load(self) -> TokenData | None:
        """读取令牌; 文件不存在返回 None."""
        payload = read_protected_json(self._path, label="令牌文件")
        if payload is None:
            return None
        try:
            return TokenData.model_validate(payload)
        except ValidationError as exc:
            raise StorageError("令牌文件字段不完整, 请重新登录", detail=str(exc)) from exc

    def save(self, data: TokenData) -> None:
        write_protected_json(self._path, data.model_dump(), label="令牌文件")

    def clear(self) -> None:
        try:
            self._path.unlink(missing_ok=True)
        except OSError as exc:
            raise StorageError("删除令牌文件失败", detail=str(exc)) from exc
