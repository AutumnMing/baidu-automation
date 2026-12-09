"""分享管理接口: 创建、取消与查询我的分享列表."""

from __future__ import annotations

import json
from typing import Any

from baidu_automation.adapters.baidu.models import (
    ShareBrowseResult,
    ShareCreateResult,
    ShareFileEntry,
    ShareRecord,
    ShareRecordPage,
    ShareTransferResult,
)
from baidu_automation.api.base import BaseAPI
from baidu_automation.core.constants import PAN_BASE
from baidu_automation.core.exceptions import APIError

SHARE_URL = f"{PAN_BASE}/rest/2.0/xpan/share"
SHARE_VERIFY_URL = f"{PAN_BASE}/share/verify"
SHARE_LIST_URL = f"{PAN_BASE}/share/list"
SHARE_TRANSFER_URL = f"{PAN_BASE}/share/transfer"


def _strip_surl_prefix(surl: str) -> str:
    cleaned = surl.strip()
    if cleaned.startswith("1") and len(cleaned) > 1:
        return cleaned[1:]
    return cleaned


def _share_referer(surl_no1: str) -> str:
    return f"{PAN_BASE}/s/1{surl_no1}"


class ShareAPI(BaseAPI):
    """`rest/2.0/xpan/share` 分享管理接口."""

    def create(
        self,
        fid_list: list[int],
        *,
        period: int = 7,
        pwd: str = "",
        schannel: int = 4,
    ) -> ShareCreateResult:
        """创建分享链接 (`method=set`)."""
        if not fid_list:
            raise ValueError("fid_list 不能为空")
        data: dict[str, Any] = {
            "fid_list": json.dumps(fid_list),
            "schannel": schannel,
            "channel_list": "[]",
            "period": period,
        }
        if pwd:
            data["pwd"] = pwd
        payload = self._transport.post_json(
            SHARE_URL,
            params=self._params(method="set"),
            data=data,
        )
        result = ShareCreateResult.model_validate(payload)
        if pwd and not result.pwd:
            result = result.model_copy(update={"pwd": pwd})
        return result

    def cancel(self, share_ids: list[int]) -> dict[str, Any]:
        """取消一个或多个分享 (`method=cancel`)."""
        if not share_ids:
            raise ValueError("share_ids 不能为空")
        return self._transport.post_json(
            SHARE_URL,
            params=self._params(method="cancel"),
            data={"shareid_list": json.dumps(share_ids)},
        )

    def record(self, *, page: int = 1, num: int = 20) -> ShareRecordPage:
        """分页查询我的分享记录 (`method=record`)."""
        if page < 1:
            raise ValueError("page 必须大于等于 1")
        if num < 1:
            raise ValueError("num 必须大于等于 1")
        payload = self._transport.get_json(
            SHARE_URL,
            params=self._params(method="record", page=page, num=num),
        )
        records = [ShareRecord.model_validate(item) for item in payload.get("list") or []]
        return ShareRecordPage(
            count=int(payload.get("count") or 0),
            nextpage=int(payload.get("nextpage") or 0),
            records=records,
        )

    def verify(self, surl: str, pwd: str) -> str:
        """验证分享提取码并返回 `randsk` (`POST /share/verify`)."""
        if not surl.strip():
            raise ValueError("surl 不能为空")
        if not pwd.strip():
            raise ValueError("pwd 不能为空")
        surl_no1 = _strip_surl_prefix(surl)
        payload = self._transport.post_json(
            SHARE_VERIFY_URL,
            params={"surl": surl_no1},
            data={"pwd": pwd.strip()},
            headers={"Referer": _share_referer(surl_no1)},
        )
        randsk = str(payload.get("randsk") or "")
        if not randsk:
            raise APIError("提取码验证未返回 randsk", detail=surl)
        return randsk

    def list_shared(
        self,
        surl: str,
        *,
        randsk: str = "",
        dir_path: str | None = None,
        page: int = 1,
        num: int = 100,
    ) -> ShareBrowseResult:
        """浏览他人分享链接内的文件列表 (`GET /share/list`)."""
        if not surl.strip():
            raise ValueError("surl 不能为空")
        if page < 1 or num < 1:
            raise ValueError("page 与 num 必须大于等于 1")
        surl_no1 = _strip_surl_prefix(surl)
        params: dict[str, Any] = {
            "shorturl": surl_no1,
            "root": 0 if dir_path else 1,
            "page": page,
            "num": num,
            "web": 1,
        }
        if dir_path:
            params["dir"] = dir_path
        headers = {"Referer": _share_referer(surl_no1)}
        if randsk:
            headers["Cookie"] = f"BDCLND={randsk}"
        payload = self._transport.get_json(
            SHARE_LIST_URL,
            params=params,
            headers=headers,
        )
        entries = [ShareFileEntry.model_validate(item) for item in payload.get("list") or []]
        return ShareBrowseResult(
            share_id=int(payload.get("share_id") or 0),
            uk=int(payload.get("uk") or 0),
            title=str(payload.get("title") or ""),
            expired_type=int(payload.get("expired_type") or 0),
            surl=f"1{surl_no1}",
            entries=entries,
        )

    def transfer(
        self,
        share_id: int,
        from_uk: int,
        fs_ids: list[int],
        dest_dir: str,
        *,
        randsk: str = "",
        surl: str = "",
    ) -> ShareTransferResult:
        """转存分享条目到个人网盘 (`POST /share/transfer`)."""
        if not fs_ids:
            raise ValueError("fs_ids 不能为空")
        if not dest_dir.startswith("/"):
            raise ValueError("dest_dir 必须是网盘绝对路径")
        headers: dict[str, str] = {}
        if surl:
            headers["Referer"] = _share_referer(_strip_surl_prefix(surl))
        if randsk:
            headers["Cookie"] = f"BDCLND={randsk}"
        payload = self._transport.post_json(
            SHARE_TRANSFER_URL,
            params=self._params(shareid=share_id, **{"from": from_uk}),
            data={"fsidlist": json.dumps(fs_ids), "path": dest_dir},
            headers=headers or None,
        )
        extra_list = (payload.get("extra") or {}).get("list") or []
        transferred = [
            str(item["to"]) for item in extra_list if isinstance(item, dict) and "to" in item
        ]
        return ShareTransferResult(
            share_id=share_id,
            dest_dir=dest_dir,
            fs_ids=list(fs_ids),
            transferred_paths=transferred,
        )
