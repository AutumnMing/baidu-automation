"""文件查询接口: 列表与元信息."""

from __future__ import annotations

import json
from typing import Any

from baidu_automation.adapters.baidu.models import FileEntry
from baidu_automation.api.base import BaseAPI
from baidu_automation.core.constants import PAN_BASE
from baidu_automation.core.exceptions import APIError

FILE_URL = f"{PAN_BASE}/rest/2.0/xpan/file"
MULTIMEDIA_URL = f"{PAN_BASE}/rest/2.0/xpan/multimedia"


class FilesAPI(BaseAPI):
    """`method=list` 与 `method=meta`."""

    def list_dir(
        self,
        dir_path: str,
        *,
        order: str = "time",
        desc: int = 1,
        start: int = 0,
        limit: int = 100,
    ) -> list[FileEntry]:
        """列出目录内容.

        `limit` 建议不超过 1000, 超过部分由调用方用 start 翻页.
        """
        payload = self._transport.get_json(
            FILE_URL,
            params=self._params(
                method="list",
                dir=dir_path,
                order=order,
                desc=desc,
                start=start,
                limit=limit,
            ),
        )
        return [FileEntry.model_validate(item) for item in payload.get("list") or []]

    def list_all(
        self,
        dir_path: str,
        *,
        recursion: int = 1,
        order: str = "name",
        desc: int = 0,
        limit: int = 1000,
    ) -> list[FileEntry]:
        """递归列出目录下所有条目.

        分页用响应里的 cursor 作为下一次的 start, 不能自行累加步长.
        """
        entries: list[FileEntry] = []
        start = 0
        while True:
            payload = self._transport.get_json(
                MULTIMEDIA_URL,
                params=self._params(
                    method="listall",
                    path=dir_path,
                    recursion=recursion,
                    order=order,
                    desc=desc,
                    start=start,
                    limit=limit,
                ),
            )
            entries.extend(FileEntry.model_validate(item) for item in payload.get("list") or [])
            if not payload.get("has_more"):
                break
            cursor = payload.get("cursor")
            if cursor is None:
                break
            start = int(cursor)
        return entries

    def probe_path(self, path: str) -> dict[str, Any]:
        """探测路径是否在应用可访问范围内.

        使用受 2026-06-03 目录限制约束的 `listall`, 只取 1 条;
        受限应用会抛 `errno=20020`(路径不在允许访问范围内).
        """
        return self._transport.get_json(
            MULTIMEDIA_URL,
            params=self._params(method="listall", path=path, recursion=0, start=0, limit=1),
        )

    def meta(self, path: str, *, dlink: bool = False) -> FileEntry:
        """查询单个文件的元信息.

        实测提醒: `dlink=1` 并不会让本接口返回下载直链, 取直链请用 filemetas.
        """
        params: dict[str, Any] = self._params(method="meta", path=path)
        if dlink:
            params["dlink"] = 1
        payload = self._transport.get_json(FILE_URL, params=params)
        items = payload.get("list") or payload.get("info") or []
        if not items:
            raise APIError("未查询到文件信息", detail=path)
        return FileEntry.model_validate(items[0])

    def filemetas(
        self,
        paths: list[str],
        *,
        dlink: bool = False,
        blocks: bool = False,
        media: bool = False,
        web: bool = False,
    ) -> list[FileEntry]:
        """按路径批量查询文件元信息 (`POST /xpan/file?method=filemetas`)."""
        if not paths:
            return []
        data: dict[str, Any] = {"target": json.dumps(paths, ensure_ascii=False)}
        if dlink:
            data["dlink"] = 1
        if blocks:
            data["blocks"] = 1
        if media:
            data["media"] = 1
        if web:
            data["web"] = 1
        payload = self._transport.post_json(
            FILE_URL,
            params=self._params(method="filemetas"),
            data=data,
        )
        items = payload.get("info") or payload.get("list") or []
        return [FileEntry.model_validate(item) for item in items]

    def filemetas_by_fsids(
        self,
        fsids: list[int],
        *,
        dlink: bool = False,
        thumb: bool = False,
        extra: bool = False,
        needmedia: bool = False,
        detail: bool = False,
    ) -> list[FileEntry]:
        """按 fs_id 批量查询文件元信息 (`GET /xpan/multimedia?method=filemetas`, 最多 100 个)."""
        if not fsids:
            return []
        if len(fsids) > 100:
            raise ValueError("fsids 每次最多传 100 个")
        params: dict[str, Any] = self._params(
            method="filemetas",
            fsids=json.dumps(fsids),
        )
        if dlink:
            params["dlink"] = 1
        if thumb:
            params["thumb"] = 1
        if extra:
            params["extra"] = 1
        if needmedia:
            params["needmedia"] = 1
        if detail:
            params["detail"] = 1
        payload = self._transport.get_json(MULTIMEDIA_URL, params=params)
        items = payload.get("list") or payload.get("info") or []
        return [FileEntry.model_validate(item) for item in items]

    def search(
        self,
        key: str,
        *,
        dir_path: str | None = None,
        category: int | None = None,
        recursion: int = 1,
    ) -> list[FileEntry]:
        """关键词搜索, 关键词最长 30 个 UTF-8 字符."""
        params: dict[str, Any] = self._params(method="search", key=key, recursion=recursion)
        if dir_path:
            params["dir"] = dir_path
        if category is not None:
            params["category"] = category
        payload = self._transport.get_json(FILE_URL, params=params)
        return [FileEntry.model_validate(item) for item in payload.get("list") or []]

    def create_dir(self, path: str, *, rtype: int = 0) -> dict[str, Any]:
        """创建目录; rtype=0 冲突时报错, 1 冲突时重命名."""
        return self._transport.post_json(
            FILE_URL,
            params=self._params(method="create"),
            data={"path": path, "isdir": 1, "rtype": rtype},
        )

    def file_manager(
        self,
        opera: str,
        filelist: list[Any],
        *,
        ondup: str | None = None,
        async_mode: int = 0,
    ) -> dict[str, Any]:
        """复制 / 移动 / 重命名 / 删除.

        `async_mode`: 0 同步, 1 自适应, 2 异步; 异步时响应带 taskid.
        """
        data: dict[str, Any] = {
            "async": async_mode,
            "filelist": json.dumps(filelist, ensure_ascii=False),
        }
        if ondup:
            data["ondup"] = ondup
        return self._transport.post_json(
            FILE_URL,
            params=self._params(method="filemanager", opera=opera),
            data=data,
        )

    def rename(self, path: str, newname: str) -> dict[str, Any]:
        return self.file_manager("rename", [{"path": path, "newname": newname}])

    def move(self, path: str, dest: str, *, newname: str | None = None) -> dict[str, Any]:
        item: dict[str, Any] = {"path": path, "dest": dest}
        if newname:
            item["newname"] = newname
        return self.file_manager("move", [item])

    def copy(self, path: str, dest: str, *, newname: str | None = None) -> dict[str, Any]:
        item: dict[str, Any] = {"path": path, "dest": dest}
        if newname:
            item["newname"] = newname
        return self.file_manager("copy", [item], ondup="fail")

    def delete(self, paths: list[str]) -> dict[str, Any]:
        return self.file_manager("delete", list(paths))
