"""share 命令组测试."""

from __future__ import annotations

import json

from typer.testing import CliRunner

from baidu_automation.adapters.baidu.models import (
    FileEntry,
    ShareBrowseResult,
    ShareCreateResult,
    ShareFileEntry,
    ShareRecord,
    ShareRecordPage,
    ShareTransferResult,
)
from baidu_automation.cli.app import app
from baidu_automation.core.config import Settings

runner = CliRunner()


class FakeClient:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.files = self
        self.share = self
        self.cancelled: list[list[int]] = []

    def __enter__(self) -> FakeClient:
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def filemetas(self, paths: list[str], **kwargs) -> list[FileEntry]:
        return [FileEntry(fs_id=501, path=p, server_filename="a.txt") for p in paths]

    def create(self, fid_list: list[int], *, period: int = 7, pwd: str = "") -> ShareCreateResult:
        return ShareCreateResult(
            shareid=777,
            link="https://pan.baidu.com/s/1cli",
            shorturl="https://pan.baidu.com/s/1cli",
            ctime=1700000000,
            expiredType=period,
            pwd=pwd,
        )

    def record(self, *, page: int = 1, num: int = 20) -> ShareRecordPage:
        return ShareRecordPage(
            count=1,
            nextpage=0,
            records=[
                ShareRecord(
                    shareId=777,
                    shortlink="https://pan.baidu.com/s/1cli",
                    passwd="ab12",
                    expiredType=7,
                    status=0,
                    ctime=1700000000,
                    typicalPath="/apps/demo/a.txt",
                )
            ],
        )

    def cancel(self, share_ids: list[int]) -> dict:
        self.cancelled.append(share_ids)
        return {"errno": 0}

    def create_dir(self, path: str, *, rtype: int = 0) -> dict:
        return {"errno": 0, "path": path}

    def verify(self, surl: str, pwd: str) -> str:
        return "rk"

    def list_shared(
        self,
        surl: str,
        *,
        randsk: str = "",
        dir_path: str | None = None,
        page: int = 1,
        num: int = 100,
    ) -> ShareBrowseResult:
        return ShareBrowseResult(
            share_id=555,
            uk=666,
            title="demo",
            surl=surl,
            entries=[ShareFileEntry(fs_id=101, path="/a.txt", server_filename="a.txt", size=12)],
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
        return ShareTransferResult(
            share_id=share_id,
            dest_dir=dest_dir,
            fs_ids=fs_ids,
            transferred_paths=[f"{dest_dir}/a.txt"],
        )


def _patch(monkeypatch, tmp_path):
    settings = Settings(
        _env_file=None,
        app_name="demo",
        allow_arbitrary_path=True,
        user_config_dir=tmp_path,
    )
    client = FakeClient(settings)
    monkeypatch.setattr("baidu_automation.cli.app.get_settings", lambda: settings)
    monkeypatch.setattr("baidu_automation.cli.share.build_client", lambda s: client)
    return client


def test_share_create_text_and_json(monkeypatch, tmp_path) -> None:
    _patch(monkeypatch, tmp_path)
    res = runner.invoke(app, ["share", "create", "/apps/demo/a.txt", "--pwd", "xy89"])
    assert res.exit_code == 0
    assert "777" in res.stdout
    assert "https://pan.baidu.com/s/1cli" in res.stdout
    assert "xy89" in res.stdout

    res_json = runner.invoke(
        app, ["share", "create", "/apps/demo/a.txt", "--pwd", "xy89", "--json"]
    )
    assert res_json.exit_code == 0
    data = json.loads(res_json.stdout)
    assert data["share_id"] == 777
    assert data["pwd"] == "xy89"


def test_share_list_and_cancel(monkeypatch, tmp_path) -> None:
    client = _patch(monkeypatch, tmp_path)
    res_list = runner.invoke(app, ["share", "list", "--json"])
    assert res_list.exit_code == 0
    data = json.loads(res_list.stdout)
    assert data["count"] == 1
    assert data["records"][0]["share_id"] == 777

    # 未传 --yes 时拒绝取消
    res_abort = runner.invoke(app, ["share", "cancel", "777"], input="n\n")
    assert res_abort.exit_code != 0
    assert client.cancelled == []

    # 传 --yes 执行取消
    res_ok = runner.invoke(app, ["share", "cancel", "777", "--yes", "--json"])
    assert res_ok.exit_code == 0
    assert json.loads(res_ok.stdout)["cancelled"] == [777]
    assert client.cancelled == [[777]]


def test_share_inspect_and_save(monkeypatch, tmp_path) -> None:
    _patch(monkeypatch, tmp_path)
    res_inspect = runner.invoke(
        app, ["share", "inspect", "https://pan.baidu.com/s/1mock 提取码: ab12", "--json"]
    )
    assert res_inspect.exit_code == 0
    assert json.loads(res_inspect.stdout)["share_id"] == 555

    res_save = runner.invoke(
        app,
        [
            "share",
            "save",
            "https://pan.baidu.com/s/1mock 提取码: ab12",
            "--dest",
            "share_1",
            "--json",
        ],
    )
    assert res_save.exit_code == 0
    data = json.loads(res_save.stdout)
    assert data["dest_dir"] == "/apps/demo/share_1"
    assert data["fs_ids"] == [101]
