"""上传业务编排: 本地校验、目标路径解析与分片策略选择."""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from pathlib import Path

from baidu_automation.adapters.baidu.client import BaiduClient
from baidu_automation.adapters.baidu.progress import ProgressCallback
from baidu_automation.adapters.baidu.upload import DEFAULT_CHUNK_SIZE, UploadResult
from baidu_automation.core.exceptions import APIError, BaiduAutomationError, ConfigError

# 官方限制: 分片大小随授权用户身份变化, 分片总数不得超过 1024
CHUNK_SIZE_BY_VIP = {
    0: 4 * 1024 * 1024,
    1: 16 * 1024 * 1024,
    2: 32 * 1024 * 1024,
}


class UploadService:
    """上传流程的业务入口."""

    def __init__(self, client: BaiduClient) -> None:
        self._client = client
        self._chunk_size: int | None = None

    @property
    def chunk_size(self) -> int:
        """按会员身份决定分片大小, 查询失败时回落到 4 MB."""
        if self._chunk_size is None:
            vip_type = 0
            try:
                vip_type = self._client.user.uinfo().vip_type
            except BaiduAutomationError:
                vip_type = 0
            self._chunk_size = CHUNK_SIZE_BY_VIP.get(vip_type, DEFAULT_CHUNK_SIZE)
        return self._chunk_size

    def upload_file(
        self,
        local_path: str | Path,
        remote_dir: str | None = None,
        *,
        name: str | None = None,
        overwrite: bool = False,
        skip_existing: bool = False,
        progress: ProgressCallback | None = None,
        is_cancelled: Callable[[], bool] | None = None,
        resume: bool = True,
        chunk_concurrency: int | None = None,
    ) -> UploadResult:
        """上传本地文件到远端目录."""
        path = Path(local_path).expanduser()
        if not path.exists():
            raise ConfigError("本地文件不存在", detail=str(path))
        if not path.is_file():
            raise ConfigError("不是普通文件", detail=str(path))

        remote_path = self.target_path(path, remote_dir, name)

        if skip_existing and not overwrite:
            skipped = self._check_skip_existing(path, remote_path)
            if skipped is not None:
                return skipped

        kwargs: dict[str, object] = {
            "chunk_size": self.chunk_size,
            "single_upload_limit": self._client.settings.single_upload_limit,
            "rtype": 3 if overwrite else 1,
            "progress": progress,
        }
        if is_cancelled is not None:
            kwargs["is_cancelled"] = is_cancelled
        if not resume:
            kwargs["resume"] = False
        concurrency = (
            chunk_concurrency
            if chunk_concurrency is not None
            else self._client.settings.max_concurrency
        )
        if concurrency > 1:
            kwargs["chunk_concurrency"] = concurrency
        return self._client.upload.upload_file(path, remote_path, **kwargs)  # type: ignore[arg-type]

    def _check_skip_existing(self, local_path: Path, remote_path: str) -> UploadResult | None:
        files_api = getattr(self._client, "files", None)
        if files_api is None:
            return None
        try:
            entry = files_api.meta(remote_path)
        except APIError:
            return None
        if entry.isdir:
            return None
        local_size = local_path.stat().st_size
        if entry.size != local_size:
            return None
        if entry.md5 and entry.md5.lower() != self._file_md5(local_path):
            return None
        return UploadResult(
            path=entry.path or remote_path,
            size=entry.size,
            fs_id=entry.fs_id,
            md5=entry.md5,
            part_count=0,
            skipped=True,
        )

    @staticmethod
    def _file_md5(path: Path, chunk_size: int = 1024 * 1024) -> str:
        digest = hashlib.md5()
        with path.open("rb") as handle:
            while chunk := handle.read(chunk_size):
                digest.update(chunk)
        return digest.hexdigest()

    def target_path(
        self,
        local_path: str | Path,
        remote_dir: str | None = None,
        name: str | None = None,
    ) -> str:
        """计算上传后的远端绝对路径."""
        directory = remote_dir or self._default_dir()
        if not directory.startswith("/"):
            raise ConfigError("远端目录必须是绝对路径", detail=directory)
        filename = name or Path(local_path).name
        target = f"{directory.rstrip('/')}/{filename}"
        self._client.settings.assert_path_allowed(target)
        return target

    def _default_dir(self) -> str:
        app_dir = self._client.settings.app_dir
        if not app_dir:
            raise ConfigError(
                "未配置 BD_APP_NAME, 请用 --remote 指定上传目录",
                detail="或上传时显式传入远端路径",
            )
        return app_dir
