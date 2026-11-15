"""上传业务编排: 本地校验、目标路径解析与分片策略选择."""

from __future__ import annotations

from pathlib import Path

from baidu_automation.adapters.baidu.client import BaiduClient
from baidu_automation.adapters.baidu.progress import ProgressCallback
from baidu_automation.adapters.baidu.upload import DEFAULT_CHUNK_SIZE, UploadResult
from baidu_automation.core.exceptions import BaiduAutomationError, ConfigError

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
        progress: ProgressCallback | None = None,
    ) -> UploadResult:
        """上传本地文件到远端目录."""
        path = Path(local_path).expanduser()
        if not path.exists():
            raise ConfigError("本地文件不存在", detail=str(path))
        if not path.is_file():
            raise ConfigError("不是普通文件", detail=str(path))

        remote_path = self.target_path(path, remote_dir, name)

        return self._client.upload.upload_file(
            path,
            remote_path,
            chunk_size=self.chunk_size,
            rtype=3 if overwrite else 1,
            progress=progress,
        )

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
