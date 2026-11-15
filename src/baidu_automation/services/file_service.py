"""文件管理业务: 路径校验与操作编排."""

from __future__ import annotations

from dataclasses import dataclass, field

from baidu_automation.adapters.baidu.client import BaiduClient
from baidu_automation.adapters.baidu.models import FileEntry
from baidu_automation.core.exceptions import APIError


@dataclass
class ListResult:
    """目录列举结果."""

    entries: list[FileEntry] = field(default_factory=list)
    fell_back_to_root: bool = False


class FileService:
    """列表、搜索与文件管理操作的统一入口."""

    def __init__(self, client: BaiduClient) -> None:
        self._client = client
        self._settings = client.settings

    def default_dir(self) -> str:
        return self._settings.app_dir or "/"

    def list_dir(
        self,
        path: str | None = None,
        *,
        order: str = "time",
        desc: bool = True,
        limit: int = 100,
    ) -> ListResult:
        """列出目录; 默认应用目录不存在时回落到根目录."""
        target = path or self.default_dir()
        self._settings.assert_path_allowed(target)
        try:
            entries = self._client.files.list_dir(target, order=order, desc=int(desc), limit=limit)
        except APIError as exc:
            if exc.errno == -9 and target == self._settings.app_dir:
                entries = self._client.files.list_dir("/", order=order, desc=int(desc), limit=limit)
                return ListResult(entries, fell_back_to_root=True)
            raise
        return ListResult(entries)

    def search(
        self,
        key: str,
        *,
        dir_path: str | None = None,
        recursion: bool = True,
    ) -> list[FileEntry]:
        if dir_path:
            self._settings.assert_path_allowed(dir_path)
        return self._client.files.search(key, dir_path=dir_path, recursion=int(recursion))

    def info(self, path: str) -> FileEntry:
        self._settings.assert_path_allowed(path)
        return self._client.files.meta(path)

    def mkdir(self, path: str) -> dict:
        self._settings.assert_path_allowed(path)
        return self._client.files.create_dir(path)

    def rename(self, path: str, newname: str) -> dict:
        self._settings.assert_path_allowed(path)
        return self._client.files.rename(path, newname)

    def move(self, path: str, dest: str, *, newname: str | None = None) -> dict:
        self._settings.assert_path_allowed(path)
        self._settings.assert_path_allowed(dest)
        return self._client.files.move(path, dest, newname=newname)

    def copy(self, path: str, dest: str, *, newname: str | None = None) -> dict:
        self._settings.assert_path_allowed(path)
        self._settings.assert_path_allowed(dest)
        return self._client.files.copy(path, dest, newname=newname)

    def delete(self, paths: list[str]) -> dict:
        for path in paths:
            self._settings.assert_path_allowed(path)
        return self._client.files.delete(paths)

    def list_files(self, remote_dir: str) -> list[FileEntry]:
        """递归列出目录下的文件(不含子目录)."""
        self._settings.assert_path_allowed(remote_dir)
        entries = self._client.files.list_all(remote_dir, recursion=1)
        return [entry for entry in entries if not entry.is_dir and entry.path]
