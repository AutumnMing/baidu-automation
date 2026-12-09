"""HTTP 服务分享接口测试."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient  # noqa: E402
from pydantic import SecretStr  # noqa: E402

from baidu_automation.adapters.baidu.models import (  # noqa: E402
    ShareBrowseResult,
    ShareCreateResult,
    ShareFileEntry,
    ShareRecord,
    ShareRecordPage,
    ShareTransferResult,
)
from baidu_automation.core.config import Settings  # noqa: E402
from baidu_automation.server import create_app  # noqa: E402

TOKEN = "0123456789abcdef"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


class FakeShareService:
    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def create(self, paths=None, *, fs_ids=None, period=7, pwd=None):
        self.calls.append(("create", paths, fs_ids, period, pwd))
        return ShareCreateResult(
            shareid=888,
            link="https://pan.baidu.com/s/1srv",
            shorturl="https://pan.baidu.com/s/1srv",
            ctime=1700000000,
            expiredType=period,
            pwd=pwd or "ab12",
        )

    def list_shares(self, *, page=1, limit=20, fetch_all=False):
        self.calls.append(("list", page, limit, fetch_all))
        return ShareRecordPage(
            count=1,
            nextpage=0,
            records=[ShareRecord(shareId=888, status=0, passwd="ab12")],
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


def _client(tmp_path):
    share = FakeShareService()

    def factory(account: str | None):
        return SimpleNamespace(share=share, close=lambda: None)

    settings = Settings(server_token=SecretStr(TOKEN), user_config_dir=tmp_path)
    app = create_app(settings, baidu_factory=factory)
    return TestClient(app), share


def test_share_http_endpoints(tmp_path) -> None:
    client, share = _client(tmp_path)

    res_create = client.post(
        "/shares",
        headers=AUTH,
        json={"paths": ["/apps/demo/a.txt"], "period": 7, "pwd": "ab12"},
    )
    assert res_create.status_code == 200
    assert res_create.json()["share_id"] == 888

    res_list = client.get("/shares?page=1&limit=10&fetch_all=true", headers=AUTH)
    assert res_list.status_code == 200
    assert res_list.json()["count"] == 1
    assert res_list.json()["records"][0]["share_id"] == 888

    res_cancel = client.request("DELETE", "/shares", headers=AUTH, json={"share_ids": [888]})
    assert res_cancel.status_code == 200
    assert res_cancel.json()["errno"] == 0
    assert share.calls[-1] == ("cancel", [888])

    res_inspect = client.post(
        "/shares/inspect",
        headers=AUTH,
        json={"link": "https://pan.baidu.com/s/1mock", "pwd": "ab12"},
    )
    assert res_inspect.status_code == 200
    assert res_inspect.json()["share_id"] == 555

    res_save = client.post(
        "/shares/save",
        headers=AUTH,
        json={"link": "https://pan.baidu.com/s/1mock", "dest": "/apps/demo/share_saved"},
    )
    assert res_save.status_code == 200
    assert res_save.json()["dest_dir"] == "/apps/demo/share_saved"
