"""分享管理接口: 创建、取消与查询我的分享列表."""

from __future__ import annotations

import json
from typing import Any

from baidu_automation.adapters.baidu.models import (
    ShareCreateResult,
    ShareRecord,
    ShareRecordPage,
)
from baidu_automation.api.base import BaseAPI
from baidu_automation.core.constants import PAN_BASE

SHARE_URL = f"{PAN_BASE}/rest/2.0/xpan/share"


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
