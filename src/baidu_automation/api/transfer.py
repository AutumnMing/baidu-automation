"""传输接口: 预上传、上传域名、分片上传、创建文件与单步上传.

流程与限制见 docs/Baidu-api-reference.md 第 6 节, 参数按 2026-11-15 实测修正。
"""

from __future__ import annotations

import json
from typing import Any

from baidu_automation.adapters.baidu.transport import parse_payload
from baidu_automation.api.base import BaseAPI
from baidu_automation.core.constants import PAN_BASE, PCS_BASE
from baidu_automation.core.exceptions import UploadError

FILE_URL = f"{PAN_BASE}/rest/2.0/xpan/file"
LOCATE_URL = f"{PCS_BASE}/rest/2.0/pcs/file"
# locateupload 要求固定传 250528
LOCATE_APPID = 250528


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

    def locate_upload(self, path: str, uploadid: str) -> str:
        """获取本次任务的上传域名."""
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
            item["server"]
            for item in payload.get("servers") or []
            if isinstance(item, dict) and item.get("server")
        ]
        if not servers:
            raise UploadError("未获取到可用上传域名", detail=str(payload)[:200])
        return str(servers[0]).rstrip("/")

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
