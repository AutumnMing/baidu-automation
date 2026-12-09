"""分享管理业务: 路径解析、参数校验与分享编排."""

from __future__ import annotations

import re
import secrets
import string
from typing import Any

from baidu_automation.adapters.baidu.client import BaiduClient
from baidu_automation.adapters.baidu.models import (
    ParsedShareLink,
    ShareBrowseResult,
    ShareCreateResult,
    ShareRecord,
    ShareRecordPage,
    ShareTransferResult,
)
from baidu_automation.core.constants import PAN_BASE
from baidu_automation.core.exceptions import APIError

VALID_SHARE_PERIODS = (0, 1, 7, 30)
_PWD_ALPHABET = string.ascii_lowercase + string.digits
_FILEMETAS_BATCH = 100

_S_URL_RE = re.compile(r"https?://pan\.baidu\.com/s/([A-Za-z0-9_-]+)")
_INIT_URL_RE = re.compile(r"https?://pan\.baidu\.com/share/init\?[^\s]*\bsurl=([A-Za-z0-9_-]+)")
_QUERY_PWD_RE = re.compile(r"[?&]pwd=([A-Za-z0-9]{4})\b")
_TEXT_PWD_RE = re.compile(r"(?:提取码|密码|pwd)\s*[:：=]?\s*([A-Za-z0-9]{4})", re.IGNORECASE)
_BARE_SURL_RE = re.compile(r"^([A-Za-z0-9_-]{8,})$")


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

    @staticmethod
    def parse_link(text: str, *, pwd: str | None = None) -> ParsedShareLink:
        """从分享文案、URL 或短码中解析 `surl` 与提取码.

        显式传入 `pwd` 时优先于文案/URL 中的提取码.
        """
        raw = text.strip()
        if not raw:
            raise ValueError("分享链接不能为空")

        surl = ""
        if (
            (match := _S_URL_RE.search(raw))
            or (match := _INIT_URL_RE.search(raw))
            or (match := _BARE_SURL_RE.fullmatch(raw))
        ):
            surl = match.group(1)
        else:
            raise ValueError(f"无法从输入中解析分享链接: {text}")

        normalized_surl = surl if surl.startswith("1") else f"1{surl}"
        extracted_pwd: str | None = None
        if (match := _QUERY_PWD_RE.search(raw)) or (match := _TEXT_PWD_RE.search(raw)):
            extracted_pwd = match.group(1)

        effective_pwd = pwd.strip() if pwd is not None else extracted_pwd
        if effective_pwd is not None:
            if not effective_pwd:
                effective_pwd = None
            elif len(effective_pwd) != 4 or not effective_pwd.isalnum():
                raise ValueError("提取码必须是 4 位字母或数字")

        return ParsedShareLink(
            surl=normalized_surl,
            pwd=effective_pwd,
            url=f"{PAN_BASE}/s/{normalized_surl}",
        )

    def inspect(
        self,
        link: str,
        *,
        pwd: str | None = None,
        dir_path: str | None = None,
        page: int = 1,
        limit: int = 100,
    ) -> ShareBrowseResult:
        """解析分享链接并浏览其中文件列表(自动处理提取码验证)."""
        _, _, browse = self._verify_and_list(
            link,
            pwd=pwd,
            dir_path=dir_path,
            page=page,
            limit=limit,
        )
        return browse

    def save(
        self,
        link: str,
        *,
        dest: str | None = None,
        pwd: str | None = None,
        fs_ids: list[int] | None = None,
        names: list[str] | None = None,
    ) -> ShareTransferResult:
        """将分享链接中的文件/目录转存到个人网盘.

        `dest` 缺省时读取 `settings.share_save_dir`, 再缺省为 `/apps/{app_name}`(或 `/`).
        默认转存分享根目录全部条目, 可通过 `fs_ids` 或 `names` 筛选.
        """
        dest_dir = self._settings.resolve_share_save_dir(dest)
        parsed, randsk, browse = self._verify_and_list(link, pwd=pwd, page=1, limit=1000)

        target_fids = self._select_transfer_fids(
            browse,
            fs_ids=fs_ids,
            names=names,
            surl=parsed.surl,
        )
        self._ensure_dest_dir(dest_dir)
        return self._client.share.transfer(
            browse.share_id,
            browse.uk,
            target_fids,
            dest_dir,
            randsk=randsk,
            surl=parsed.surl,
        )

    def _verify_and_list(
        self,
        link: str,
        *,
        pwd: str | None = None,
        dir_path: str | None = None,
        page: int = 1,
        limit: int = 100,
    ) -> tuple[ParsedShareLink, str, ShareBrowseResult]:
        parsed = self.parse_link(link, pwd=pwd)
        randsk = self._client.share.verify(parsed.surl, parsed.pwd) if parsed.pwd else ""
        browse = self._client.share.list_shared(
            parsed.surl,
            randsk=randsk,
            dir_path=dir_path,
            page=page,
            num=limit,
        )
        return parsed, randsk, browse

    @staticmethod
    def _select_transfer_fids(
        browse: ShareBrowseResult,
        *,
        fs_ids: list[int] | None,
        names: list[str] | None,
        surl: str,
    ) -> list[int]:
        if fs_ids:
            return list(dict.fromkeys(fs_ids))
        if names:
            by_name = {entry.server_filename: entry.fs_id for entry in browse.entries}
            selected: list[int] = []
            for name in names:
                fid = by_name.get(name)
                if fid is None:
                    raise ValueError(f"分享根目录下未找到条目: {name}")
                selected.append(fid)
            return list(dict.fromkeys(selected))
        all_fids = [entry.fs_id for entry in browse.entries]
        if not all_fids:
            raise APIError("分享链接内没有可转存的文件或目录", detail=surl)
        return all_fids

    def _ensure_dest_dir(self, dest_dir: str) -> None:
        if dest_dir == "/":
            return
        try:
            self._client.files.create_dir(dest_dir, rtype=0)
        except APIError as exc:
            if exc.errno != -8:
                raise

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
