"""传输接口: 预上传、上传域名、分片上传、创建文件与单步上传.

流程与限制见 docs/Baidu-api-reference.md 第 6 节, 参数按 2026-11-15 实测修正。
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

import httpx

from baidu_automation.adapters.baidu.transport import parse_payload
from baidu_automation.api.base import BaseAPI
from baidu_automation.core.constants import PAN_BASE, PCS_BASE
from baidu_automation.core.exceptions import DownloadError, UploadError

FILE_URL = f"{PAN_BASE}/rest/2.0/xpan/file"
LOCATE_URL = f"{PCS_BASE}/rest/2.0/pcs/file"
# locateupload 要求固定传 250528
LOCATE_APPID = 250528

_CONTENT_RANGE = re.compile(r"bytes\s+(\d+)-\d+/(\d+)")


@dataclass(frozen=True)
class DownloadStream:
    """一次下载响应的元信息与数据块迭代器."""

    status_code: int
    total_size: int | None
    content_type: str
    chunks: Iterator[bytes]
    range_start: int | None = None


def _range_info(headers: Any, start: int, status_code: int) -> tuple[int | None, int | None]:
    """从 Content-Range 或 Content-Length 推断 (range_start, total_size)."""
    content_range = headers.get("content-range")
    if content_range:
        match = _CONTENT_RANGE.search(content_range)
        if match:
            return int(match.group(1)), int(match.group(2))
    content_length = headers.get("content-length")
    if content_length and content_length.isdigit():
        length = int(content_length)
        # 206 时 Content-Length 只是本次分段的长度
        return (start if status_code == 206 else 0), length + (start if status_code == 206 else 0)
    return None, None


class TransferAPI(BaseAPI):
    """上传三段式流程与单步上传."""

    def precreate(
        self,
        path: str,
        size: int,
        block_list: list[str],
        *,
        isdir: int = 0,
        rtype: int = 1,
    ) -> dict[str, Any]:
        """通知云端新建上传任务, 返回 uploadid 与待传分片号."""
        return self._transport.post_json(
            FILE_URL,
            params=self._params(method="precreate"),
            data={
                "path": path,
                "size": size,
                "isdir": isdir,
                "autoinit": 1,
                "rtype": rtype,
                "block_list": json.dumps(block_list),
            },
        )

    def locate_uploads(self, path: str, uploadid: str) -> list[str]:
        """获取本次任务的候选上传域名列表."""
        payload = self._transport.get_json(
            LOCATE_URL,
            params=self._params(
                method="locateupload",
                appid=LOCATE_APPID,
                path=path,
                uploadid=uploadid,
                upload_version="2.0",
            ),
        )
        servers = [
            str(item["server"]).rstrip("/")
            for item in payload.get("servers") or []
            if isinstance(item, dict) and item.get("server")
        ]
        if not servers:
            raise UploadError("未获取到可用上传域名", detail=str(payload)[:200])
        return servers

    def locate_upload(self, path: str, uploadid: str) -> str:
        """获取本次任务的主上传域名."""
        return self.locate_uploads(path, uploadid)[0]

    def upload_part(
        self,
        host: str,
        path: str,
        uploadid: str,
        partseq: int,
        data: bytes,
    ) -> dict[str, Any]:
        """上传单个分片; 成功响应只有 md5, 没有 errno."""
        response = self._transport.request(
            "POST",
            f"{host}/rest/2.0/pcs/superfile2",
            params=self._params(
                method="upload",
                type="tmpfile",
                path=path,
                uploadid=uploadid,
                partseq=partseq,
            ),
            files={"file": ("blob", data)},
        )
        try:
            payload = response.json()
        except ValueError as exc:
            raise UploadError("分片上传返回非 JSON 响应", detail=response.text[:200]) from exc
        return parse_payload(payload)

    def create_file(
        self,
        path: str,
        size: int,
        block_list: list[str],
        uploadid: str,
        *,
        isdir: int = 0,
        rtype: int = 1,
    ) -> dict[str, Any]:
        """合并分片生成文件."""
        return self._transport.post_json(
            FILE_URL,
            params=self._params(method="create"),
            data={
                "path": path,
                "size": size,
                "isdir": isdir,
                "rtype": rtype,
                "uploadid": uploadid,
                "block_list": json.dumps(block_list),
            },
        )

    def rapid_upload(
        self,
        host: str,
        path: str,
        data: bytes,
        *,
        ondup: str = "fail",
    ) -> dict[str, Any]:
        """单步上传: 一次请求完成, 免预上传与合并."""
        response = self._transport.request(
            "POST",
            f"{host}/rest/2.0/pcs/file",
            params=self._params(method="upload", path=path, ondup=ondup),
            files={"file": ("blob", data)},
        )
        try:
            payload = response.json()
        except ValueError as exc:
            raise UploadError("单步上传返回非 JSON 响应", detail=response.text[:200]) from exc
        return parse_payload(payload)

    def get_dlink(self, path: str) -> str:
        """通过 filemetas 取下载直链.

        实测提醒: `method=meta` 传 dlink=1 不会返回直链, 必须走 filemetas。
        """
        payload = self._transport.post_json(
            FILE_URL,
            params=self._params(method="filemetas"),
            data={"target": json.dumps([path]), "dlink": 1},
        )
        info = (payload.get("info") or [{}])[0]
        dlink = info.get("dlink")
        if not dlink:
            raise DownloadError("未获取到下载直链", detail=str(payload)[:200])
        return str(dlink)

    @contextmanager
    def open_download(
        self,
        path: str,
        *,
        app_id: str | None = None,
        user_id: int | None = None,
        start: int | None = None,
        end: int | None = None,
    ) -> Iterator[DownloadStream]:
        """打开下载流.

        优先用 method=download 直取字节流(需要 app_id 与 user_id, 无链接过期问题);
        缺少这两个参数时回落到 dlink 路线。
        """
        if app_id and user_id:
            url = FILE_URL
            params = self._params(
                method="download",
                app_id=app_id,
                user_id=user_id,
                path=path,
                check_blue=1,
                esl=1,
            )
        else:
            dlink = self.get_dlink(path)
            sep = "&" if "?" in dlink else "?"
            url = f"{dlink}{sep}access_token={self._auth.require_token()}"
            params = None

        headers: dict[str, str] | None = None
        if start is not None and end is not None:
            headers = {"Range": f"bytes={start}-{end}"}
        elif start:
            headers = {"Range": f"bytes={start}-"}

        stream_timeout = httpx.Timeout(connect=10.0, read=60.0, write=30.0, pool=10.0)
        with self._transport.stream(
            "GET", url, params=params, headers=headers, timeout=stream_timeout
        ) as response:
            range_start, total_size = _range_info(
                response.headers, start or 0, response.status_code
            )
            yield DownloadStream(
                status_code=response.status_code,
                total_size=total_size,
                content_type=response.headers.get("content-type", ""),
                chunks=response.iter_bytes(chunk_size=1024 * 1024),
                range_start=range_start,
            )
