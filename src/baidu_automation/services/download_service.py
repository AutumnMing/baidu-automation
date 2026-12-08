"""下载业务编排: 目标路径解析、下载路线选择与目录递归."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path, PurePosixPath

from baidu_automation.adapters.baidu.client import BaiduClient
from baidu_automation.adapters.baidu.download import DownloadResult
from baidu_automation.adapters.baidu.progress import DownloadProgressCallback
from baidu_automation.core.exceptions import BaiduAutomationError, ConfigError


class DownloadService:
    """下载流程的业务入口."""

    def __init__(self, client: BaiduClient) -> None:
        self._client = client
        self._user_id: int | None = None

    def download_file(
        self,
        remote_path: str,
        local_dir: str | Path | None = None,
        *,
        name: str | None = None,
        resume: bool = True,
        overwrite: bool = False,
        expected_size: int | None = None,
        expected_md5: str | None = None,
        progress: DownloadProgressCallback | None = None,
        is_cancelled: Callable[[], bool] | None = None,
        multipart: bool = True,
        concurrency: int | None = None,
    ) -> DownloadResult:
        """下载单个文件到本地目录."""
        self._client.settings.assert_path_allowed(remote_path)
        local_path = self.local_path(remote_path, local_dir, name)

        app_id = self._client.settings.app_id
        user_id = self._resolve_user_id() if app_id else None

        return self._client.download.download(
            remote_path,
            local_path,
            app_id=app_id,
            user_id=user_id,
            resume=resume,
            overwrite=overwrite,
            expected_size=expected_size,
            expected_md5=expected_md5,
            progress=progress,
            is_cancelled=is_cancelled,
            multipart=multipart,
            concurrency=concurrency,
        )

    def download_dir(
        self,
        remote_dir: str,
        local_dir: str | Path,
        *,
        resume: bool = True,
        overwrite: bool = False,
        progress: DownloadProgressCallback | None = None,
    ) -> list[DownloadResult]:
        """递归下载目录下的所有文件, 保留相对目录结构."""
        self._client.settings.assert_path_allowed(remote_dir)
        entries = self._client.files.list_all(remote_dir, recursion=1)
        base = remote_dir.rstrip("/")
        results: list[DownloadResult] = []
        for entry in entries:
            if entry.is_dir or not entry.path:
                continue
            relative = (
                entry.path[len(base) :].lstrip("/")
                if entry.path.startswith(base)
                else entry.path.lstrip("/")
            )
            target = Path(local_dir).expanduser() / relative
            results.append(
                self.download_file(
                    entry.path,
                    target.parent,
                    name=target.name,
                    resume=resume,
                    overwrite=overwrite,
                    expected_size=entry.size,
                    progress=progress,
                )
            )
        return results

    def local_path(
        self,
        remote_path: str,
        local_dir: str | Path | None = None,
        name: str | None = None,
    ) -> Path:
        """计算本地落盘路径.

        优先级: 显式目录 > download_root/<账户> > 当前目录.
        账户子目录避免不同账号的同名文件互相续传或覆盖。
        """
        if local_dir is not None:
            directory = Path(local_dir).expanduser()
        else:
            root = self._client.settings.download_root
            directory = (
                root.expanduser() / self._client.settings.profile_name
                if root is not None
                else Path.cwd()
            )
        filename = name or PurePosixPath(remote_path).name
        if not filename:
            raise ConfigError("无法从远端路径推断文件名, 请用 --name 指定", detail=remote_path)
        return directory / filename

    def _resolve_user_id(self) -> int | None:
        """method=download 需要 user_id; 查询失败时临时回落到 dlink 路线."""
        if self._user_id is None:
            try:
                uk = self._client.user.uinfo().uk
            except BaiduAutomationError:
                return None
            if uk:
                self._user_id = uk
        return self._user_id
