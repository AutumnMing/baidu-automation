"""文件管理业务: 路径校验与操作编排."""

from __future__ import annotations

import posixpath
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum

from baidu_automation.adapters.baidu.client import BaiduClient
from baidu_automation.adapters.baidu.models import FileEntry
from baidu_automation.core.enums import ErrorCode
from baidu_automation.core.exceptions import APIError


@dataclass
class ListResult:
    """目录列举结果."""

    entries: list[FileEntry] = field(default_factory=list)
    fell_back_to_app_dir: bool = False


class PathScope(StrEnum):
    """应用可访问的网盘目录范围."""

    FULL = "full"  # 可访问应用目录以外的路径
    APP_ONLY = "app_only"  # 受 2026-06-03 目录限制, 仅 /apps/{appname}
    UNKNOWN = "unknown"  # 探测失败, 无法判定


@dataclass
class ScopeProbe:
    """目录范围探测结果.

    `list_scope` 来自 `method=list`, 决定 `files list` 能浏览到哪;
    `restricted_scope` 来自 `method=listall` 等受限接口.
    两者可能不同: 旧应用常见「列表可见全盘, 受限接口仅应用目录」.
    """

    list_scope: PathScope
    restricted_scope: PathScope


class FileService:
    """列表、搜索与文件管理操作的统一入口."""

    def __init__(self, client: BaiduClient) -> None:
        self._client = client
        self._settings = client.settings

    def default_dir(self) -> str:
        return "/"

    def _can_fallback_to_app_dir(
        self, exc: APIError, path: str | None, current: str, fell_back: bool
    ) -> bool:
        return (
            exc.errno in (ErrorCode.PATH_OUT_OF_SCOPE, ErrorCode.UPLOAD_PATH_ERROR)
            and path is None
            and current == "/"
            and bool(self._settings.app_dir)
            and not fell_back
        )

    def probe_scope(self) -> ScopeProbe:
        """联网探测列表与受限接口各自可访问的目录范围.

        `method=list` 不受 2026-06-03 条款约束, 旧应用能读根目录;
        但同一应用的 `listall`/`meta` 等受限接口仍可能只允许应用目录.
        网络或其它接口错误不在此处吞掉, 由调用方按 UNKNOWN 处理.
        """
        return ScopeProbe(
            list_scope=self._probe_call(lambda: self._client.files.list_dir("/", limit=1)),
            restricted_scope=self._probe_call(lambda: self._client.files.probe_path("/")),
        )

    def _probe_call(self, operation: Callable[[], object]) -> PathScope:
        """执行一次探测请求并把结果归类为目录范围."""
        try:
            operation()
        except APIError as exc:
            if exc.errno in (ErrorCode.PATH_OUT_OF_SCOPE, ErrorCode.UPLOAD_PATH_ERROR):
                return PathScope.APP_ONLY
            return PathScope.UNKNOWN
        return PathScope.FULL

    def list_tree(
        self,
        path: str | None = None,
        *,
        dirs_only: bool = False,
        max_depth: int | None = None,
        order: str = "time",
        desc: bool = True,
        page_size: int = 1000,
    ) -> ListResult:
        """逐目录递归列出内容(广度优先).

        `listall` 是受限接口, 对只能访问应用目录的应用无法用于全盘递归,
        因此这里改用 `method=list` 逐层展开, 每层按 `page_size` 翻页.
        `max_depth` 相对起始目录计算, 直接子项为 1; None 表示不限制.
        默认未指定路径时列出根目录; 若服务端拒绝根目录且配置了应用目录则回落到应用目录, 与 `list_dir` 一致.
        """
        target = path or self.default_dir()
        if path is not None:
            self._settings.assert_path_allowed(target)
        fell_back = False
        result: list[FileEntry] = []
        queue: deque[tuple[str, int]] = deque([(target, 1)])
        while queue:
            current, child_depth = queue.popleft()
            try:
                entries = self._list_all_pages(current, order=order, desc=desc, page_size=page_size)
            except APIError as exc:
                if self._can_fallback_to_app_dir(exc, path, current, fell_back):
                    assert self._settings.app_dir is not None
                    target = self._settings.app_dir
                    fell_back = True
                    result.clear()
                    queue.clear()
                    queue.append((target, 1))
                    continue
                raise
            for entry in entries:
                if not entry.path:
                    continue
                if dirs_only and not entry.is_dir:
                    continue
                result.append(entry)
                if entry.is_dir and (max_depth is None or child_depth < max_depth):
                    queue.append((entry.path, child_depth + 1))

        if order == "time":
            result.sort(key=lambda item: (item.server_mtime, item.path), reverse=desc)
        elif order == "size":
            result.sort(key=lambda item: (item.size, item.path), reverse=desc)
        else:
            result.sort(key=lambda item: item.path, reverse=desc)
        return ListResult(result, fell_back_to_app_dir=fell_back)

    def _list_all_pages(
        self, path: str, *, order: str, desc: bool, page_size: int
    ) -> list[FileEntry]:
        """翻页取完单个目录的全部条目."""
        entries: list[FileEntry] = []
        start = 0
        while True:
            page = self._client.files.list_dir(
                path, order=order, desc=int(desc), start=start, limit=page_size
            )
            entries.extend(page)
            if len(page) < page_size:
                break
            start += len(page)
        return entries

    def list_dir(
        self,
        path: str | None = None,
        *,
        order: str = "time",
        desc: bool = True,
        limit: int = 100,
    ) -> ListResult:
        """列出目录; 默认根目录无权访问且配置了应用目录时回落到应用目录."""
        target = path or self.default_dir()
        if path is not None:
            self._settings.assert_path_allowed(target)
        try:
            entries = self._client.files.list_dir(target, order=order, desc=int(desc), limit=limit)
        except APIError as exc:
            if self._can_fallback_to_app_dir(exc, path, target, False):
                assert self._settings.app_dir is not None
                entries = self._client.files.list_dir(
                    self._settings.app_dir, order=order, desc=int(desc), limit=limit
                )
                return ListResult(entries, fell_back_to_app_dir=True)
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
        """查询单个文件元信息; 主路径用 filemetas(target), 失败时回退父目录 list."""
        self._settings.assert_path_allowed(path)
        try:
            entries = self._client.files.filemetas([path], dlink=True)
            if entries:
                return entries[0]
        except APIError as exc:
            if exc.errno not in (
                ErrorCode.PATH_OUT_OF_SCOPE,
                ErrorCode.UPLOAD_PATH_ERROR,
                ErrorCode.NO_PERMISSION,
            ):
                raise
        return self._info_from_parent_list(path)

    def _info_from_parent_list(self, path: str) -> FileEntry:
        """通过列出父目录并按路径或文件名匹配获取文件信息."""
        normalized = path.rstrip("/") or "/"
        if normalized == "/":
            raise APIError("未查询到文件信息", errno=ErrorCode.FILE_NOT_FOUND, detail=path)
        parent = posixpath.dirname(normalized)
        name = posixpath.basename(normalized)
        for entry in self._list_all_pages(parent, order="name", desc=False, page_size=1000):
            if entry.path == normalized or entry.server_filename == name:
                return entry
        raise APIError("未查询到文件信息", errno=ErrorCode.FILE_NOT_FOUND, detail=path)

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

    def _is_in_app_dir(self, remote_dir: str) -> bool:
        app_dir = self._settings.app_dir
        if not app_dir:
            return False
        normalized = remote_dir.rstrip("/") or "/"
        return normalized == app_dir or normalized.startswith(f"{app_dir}/")

    def list_files(self, remote_dir: str) -> list[FileEntry]:
        """递归列出目录下的文件(不含子目录).

        应用目录内优先用 listall 提速, 遇 20020/31064 回退逐层 list;
        应用目录外直接走逐层 list.
        """
        self._settings.assert_path_allowed(remote_dir)
        if self._is_in_app_dir(remote_dir):
            try:
                entries = self._client.files.list_all(remote_dir, recursion=1)
                return [entry for entry in entries if not entry.is_dir and entry.path]
            except APIError as exc:
                if exc.errno not in (ErrorCode.PATH_OUT_OF_SCOPE, ErrorCode.UPLOAD_PATH_ERROR):
                    raise
        result = self.list_tree(remote_dir, dirs_only=False, order="name", desc=False)
        return [entry for entry in result.entries if not entry.is_dir and entry.path]
