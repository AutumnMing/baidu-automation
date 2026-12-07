"""账户级开放平台应用凭据持久化.

使用与 TokenStore 相同的 DPAPI / 0600 保护机制, 将每账户专属的
app_key / app_secret / app_id / app_name 存储在 profiles/<alias>/credentials.dat.
"""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel, ConfigDict, ValidationError

from baidu_automation.core.exceptions import StorageError
from baidu_automation.storage._crypto import read_protected_json, write_protected_json

CREDENTIALS_FILE = "credentials.dat"


class AppCredentials(BaseModel):
    """落盘的账户级开放平台应用凭据."""

    model_config = ConfigDict(extra="ignore")

    app_key: str
    app_secret: str
    app_id: str | None = None
    app_name: str | None = None


class CredentialStore:
    """账户级应用凭据文件的读写与加密."""

    def __init__(self, path: Path) -> None:
        self._path = path

    @classmethod
    def for_profile(cls, profile_dir: Path) -> CredentialStore:
        return cls(profile_dir / CREDENTIALS_FILE)

    @property
    def path(self) -> Path:
        return self._path

    def exists(self) -> bool:
        return self._path.exists()

    def load(self) -> AppCredentials | None:
        """读取应用凭据; 文件不存在返回 None."""
        payload = read_protected_json(self._path, label="应用凭据文件")
        if payload is None:
            return None
        try:
            return AppCredentials.model_validate(payload)
        except ValidationError as exc:
            raise StorageError("应用凭据文件字段不完整", detail=str(exc)) from exc

    def save(self, data: AppCredentials) -> None:
        write_protected_json(self._path, data.model_dump(), label="应用凭据文件")

    def clear(self) -> None:
        try:
            self._path.unlink(missing_ok=True)
        except OSError as exc:
            raise StorageError("删除应用凭据文件失败", detail=str(exc)) from exc
