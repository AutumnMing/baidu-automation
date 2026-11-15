"""文件查询接口: 列表与元信息."""

from __future__ import annotations

from typing import Any

from baidu_automation.adapters.baidu.models import FileEntry
from baidu_automation.api.base import BaseAPI
from baidu_automation.core.constants import PAN_BASE
from baidu_automation.core.exceptions import APIError

FILE_URL = f"{PAN_BASE}/rest/2.0/xpan/file"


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
