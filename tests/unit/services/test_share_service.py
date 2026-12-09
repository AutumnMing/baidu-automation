"""分享业务层测试."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from baidu_automation.adapters.baidu.models import (
    FileEntry,
    ShareCreateResult,
    ShareRecord,
    ShareRecordPage,
)
from baidu_automation.core.config import Settings
from baidu_automation.core.exceptions import APIError
from baidu_automation.services.share_service import ShareService


class FakeFilesAPI:
    def __init__(self, mapping: dict[str, int]) -> None:
        self.mapping = mapping
        self.batches: list[list[str]] = []

    def filemetas(self, paths: list[str], **kwargs) -> list[FileEntry]:
        self.batches.append(list(paths))
        return [
            FileEntry(fs_id=self.mapping[p], path=p, server_filename=p.rsplit("/", 1)[-1])
            for p in paths
            if p in self.mapping
        ]


class FakeShareAPI:
    def __init__(self) -> None:
        self.created: list[tuple[list[int], int, str]] = []
        self.cancelled: list[list[int]] = []
        self.pages: dict[int, ShareRecordPage] = {}

    def create(self, fid_list: list[int], *, period: int = 7, pwd: str = "") -> ShareCreateResult:
        self.created.append((fid_list, period, pwd))
        return ShareCreateResult(
            shareid=10001,
            link="https://pan.baidu.com/s/1mock",
            shorturl="https://pan.baidu.com/s/1mock",
            ctime=1700000000,
            expiredType=period,
            pwd=pwd,
        )

    def cancel(self, share_ids: list[int]) -> dict:
        self.cancelled.append(share_ids)
        return {"errno": 0}

    def record(self, *, page: int = 1, num: int = 20) -> ShareRecordPage:
        return self.pages.get(page, ShareRecordPage(count=0, nextpage=0, records=[]))


def _make_service(tmp_path: Path, mapping: dict[str, int] | None = None):
    settings = Settings(
        _env_file=None,
        app_name="demo",
        allow_arbitrary_path=True,
        user_config_dir=tmp_path,
    )
    files_api = FakeFilesAPI(mapping or {"/apps/demo/a.txt": 11, "/apps/demo/b.txt": 22})
    share_api = FakeShareAPI()
    client = SimpleNamespace(settings=settings, files=files_api, share=share_api)
    return ShareService(client), files_api, share_api  # type: ignore[arg-type]


def test_create_resolves_paths_merges_fids_and_generates_pwd(tmp_path: Path) -> None:
    svc, _, share_api = _make_service(tmp_path)
    res = svc.create(["/apps/demo/a.txt"], fs_ids=[11, 33])

    assert res.share_id == 10001
    assert len(res.pwd) == 4
    assert res.pwd.isalnum()
    assert share_api.created == [([11, 33], 7, res.pwd)]


def test_create_validates_inputs(tmp_path: Path) -> None:
    svc, _, _ = _make_service(tmp_path)
    with pytest.raises(ValueError, match="period"):
        svc.create(["/apps/demo/a.txt"], period=3)
    with pytest.raises(ValueError, match="路径"):
        svc.create([])
    with pytest.raises(ValueError, match="提取码"):
        svc.create(["/apps/demo/a.txt"], pwd="ab")
    with pytest.raises(APIError, match="未找到"):
        svc.create(["/apps/demo/missing.txt"])


def test_list_shares_fetch_all_paginates(tmp_path: Path) -> None:
    svc, _, share_api = _make_service(tmp_path)
    share_api.pages[1] = ShareRecordPage(
        count=1,
        nextpage=2,
        records=[ShareRecord(shareId=1, status=0)],
    )
    share_api.pages[2] = ShareRecordPage(
        count=1,
        nextpage=0,
        records=[ShareRecord(shareId=2, status=9)],
    )

    single = svc.list_shares(page=1, limit=1, fetch_all=False)
    assert [r.share_id for r in single.records] == [1]

    all_res = svc.list_shares(page=1, limit=1, fetch_all=True)
    assert [r.share_id for r in all_res.records] == [1, 2]
    assert all_res.count == 2


def test_cancel_deduplicates_share_ids(tmp_path: Path) -> None:
    svc, _, share_api = _make_service(tmp_path)
    svc.cancel([100, 200, 100])
    assert share_api.cancelled == [[100, 200]]
    with pytest.raises(ValueError):
        svc.cancel([])
