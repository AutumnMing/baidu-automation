"""分享管理业务: 路径解析、参数校验与分享编排."""

from __future__ import annotations

import secrets
import string
from typing import Any

from baidu_automation.adapters.baidu.client import BaiduClient
from baidu_automation.adapters.baidu.models import (
    ShareCreateResult,
    ShareRecord,
    ShareRecordPage,
)
from baidu_automation.core.exceptions import APIError

VALID_SHARE_PERIODS = (0, 1, 7, 30)
_PWD_ALPHABET = string.ascii_lowercase + string.digits
_FILEMETAS_BATCH = 100


def _generate_pwd(length: int = 4) -> str:
    return "".join(secrets.choice(_PWD_ALPHABET) for _ in range(length))


class ShareService:
    """个人分享创建、列表查询与取消的统一入口."""

    def __init__(self, client: BaiduClient) -> None:
        self._client = client
        self._settings = client.settings

    def create(
        self,
        paths: list[str] | None = None,
        *,
        fs_ids: list[int] | None = None,
        period: int = 7,
        pwd: str | None = None,
    ) -> ShareCreateResult:
        """创建私密分享链接.

        支持传入网盘路径(自动通过 `filemetas` 解析 `fs_id`)与/或直接传入 `fs_ids`.
        `period` 仅支持 0(永久)、1、7、30; 未传 `pwd` 时自动生成 4 位随机提取码.
        """
        if period not in VALID_SHARE_PERIODS:
            raise ValueError("period 仅支持 0(永久)、1、7、30")

        target_paths = list(paths or [])
        direct_fids = list(fs_ids or [])
        if not target_paths and not direct_fids:
            raise ValueError("请至少提供一个文件路径或 fs_id")

        effective_pwd = _generate_pwd() if not pwd else pwd.strip()
        if len(effective_pwd) != 4 or not effective_pwd.isalnum():
            raise ValueError("提取码必须是 4 位字母或数字")

        resolved_fids = self._resolve_paths(target_paths)
        combined = list(dict.fromkeys([*resolved_fids, *direct_fids]))
        return self._client.share.create(combined, period=period, pwd=effective_pwd)

    def list_shares(
        self,
        *,
        page: int = 1,
        limit: int = 20,
        fetch_all: bool = False,
    ) -> ShareRecordPage:
        """查询我的分享列表.

        `fetch_all=True` 时从 `page` 起自动翻页直到拉取完所有记录.
        """
        if not fetch_all:
            return self._client.share.record(page=page, num=limit)

        all_records: list[ShareRecord] = []
        current_page = page
        while True:
            page_result = self._client.share.record(page=current_page, num=limit)
            all_records.extend(page_result.records)
            if not page_result.records or page_result.nextpage <= current_page:
                break
            current_page = page_result.nextpage
        return ShareRecordPage(count=len(all_records), nextpage=0, records=all_records)

    def cancel(self, share_ids: list[int]) -> dict[str, Any]:
        """取消一个或多个分享链接."""
        if not share_ids:
            raise ValueError("share_ids 不能为空")
        unique_ids = list(dict.fromkeys(share_ids))
        return self._client.share.cancel(unique_ids)

    def _resolve_paths(self, paths: list[str]) -> list[int]:
        if not paths:
            return []
        for path in paths:
            self._settings.assert_path_allowed(path)

        by_path: dict[str, int] = {}
        for i in range(0, len(paths), _FILEMETAS_BATCH):
            batch = paths[i : i + _FILEMETAS_BATCH]
            entries = self._client.files.filemetas(batch)
            for entry in entries:
                if entry.path and entry.fs_id is not None:
                    by_path[entry.path] = entry.fs_id

        resolved: list[int] = []
        for path in paths:
            fid = by_path.get(path)
            if fid is None:
                raise APIError("未找到待分享的文件或目录", detail=path)
            resolved.append(fid)
        return resolved
