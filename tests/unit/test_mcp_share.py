"""MCP 分享工具测试."""

from __future__ import annotations

import pytest

pytest.importorskip("mcp")

from baidu_automation import mcp_server  # noqa: E402
from baidu_automation.adapters.baidu.models import (  # noqa: E402
    ShareBrowseResult,
    ShareCreateResult,
    ShareFileEntry,
    ShareRecord,
    ShareRecordPage,
    ShareTransferResult,
)


class FakeShareService:
    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def create(self, paths=None, *, fs_ids=None, period=7, pwd=None):
        self.calls.append(("create", paths, fs_ids, period, pwd))
        return ShareCreateResult(
            shareid=999,
            link="https://pan.baidu.com/s/1mcp",
            shorturl="https://pan.baidu.com/s/1mcp",
            ctime=1700000000,
            expiredType=period,
            pwd=pwd or "ab12",
        )

    def list_shares(self, *, page=1, limit=20, fetch_all=False):
        self.calls.append(("list", page, limit, fetch_all))
        return ShareRecordPage(
            count=1,
            nextpage=0,
            records=[ShareRecord(shareId=999, status=0, passwd="ab12")],
        )

    def cancel(self, share_ids):
        self.calls.append(("cancel", share_ids))
        return {"errno": 0}

    def inspect(self, link, *, pwd=None, dir_path=None, page=1, limit=100):
        self.calls.append(("inspect", link, pwd, dir_path, page, limit))
        return ShareBrowseResult(
            share_id=555,
            uk=666,
            title="demo",
            surl="1mock",
            entries=[ShareFileEntry(fs_id=101, server_filename="a.txt")],
        )

    def save(self, link, *, dest=None, pwd=None, fs_ids=None, names=None):
        self.calls.append(("save", link, dest, pwd, fs_ids, names))
        return ShareTransferResult(share_id=555, dest_dir=dest or "/apps/demo", fs_ids=[101])


class FakeBaidu:
    def __init__(self, share: FakeShareService) -> None:
        self.share = share

    def __enter__(self) -> FakeBaidu:
        return self

    def __exit__(self, *args: object) -> None:
        return None


def test_mcp_share_tools(monkeypatch) -> None:
    share = FakeShareService()
    monkeypatch.setattr(mcp_server, "_open", lambda account: FakeBaidu(share))

    created = mcp_server.create_share(paths=["/apps/demo/a.txt"], period=7, pwd="ab12")
    assert created["share_id"] == 999

    listed = mcp_server.list_shares(page=1, limit=10, fetch_all=True)
    assert listed["count"] == 1
    assert listed["records"][0]["share_id"] == 999

    with pytest.raises(ValueError, match="confirm=true"):
        mcp_server.cancel_share([999])
    assert ("cancel", [999]) not in share.calls

    cancelled = mcp_server.cancel_share([999], confirm=True)
    assert cancelled == {"errno": 0}
    assert ("cancel", [999]) in share.calls

    inspected = mcp_server.inspect_share("https://pan.baidu.com/s/1mock", pwd="ab12")
    assert inspected["share_id"] == 555

    saved = mcp_server.save_share("https://pan.baidu.com/s/1mock", dest="share_saved")
    assert saved["dest_dir"] == "share_saved"
