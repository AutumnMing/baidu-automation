"""下载业务编排测试."""

from __future__ import annotations

from pathlib import Path

import pytest

from baidu_automation.adapters.baidu.download import DownloadResult
from baidu_automation.adapters.baidu.models import FileEntry, UserInfo
from baidu_automation.core.config import Settings
from baidu_automation.core.exceptions import APIError, ConfigError
from baidu_automation.services.download_service import DownloadService


class FakeDownloadAdapter:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def download(
        self,
        remote_path,
        local_path,
        *,
        app_id,
        user_id,
        resume,
        overwrite=False,
        expected_size=None,
        expected_md5=None,
        progress=None,
        is_cancelled=None,
        multipart=True,
        concurrency=None,
    ):
        self.calls.append(
            {
                "remote": remote_path,
                "local": Path(local_path),
                "app_id": app_id,
                "user_id": user_id,
                "resume": resume,
            }
        )
        return DownloadResult(path=remote_path, local_path=Path(local_path), size=5)


class FakeUserAPI:
    def __init__(self, uk: int | None = 892640217, fail: bool = False) -> None:
        self.uk = uk
        self.fail = fail

    def uinfo(self) -> UserInfo:
        if self.fail:
            raise APIError("查询失败", errno=20012)
        return UserInfo(uk=self.uk or 0)


class FakeFilesAPI:
    def __init__(self, entries: list[FileEntry] | None = None) -> None:
        self.entries = entries or []

    def list_all(self, path, **kwargs):
        return self.entries


class FakeClient:
    def __init__(self, *, app_id: str | None = "124498919", entries=None, uinfo_fail=False):
        self.settings = Settings(app_id=app_id)
        self.user = FakeUserAPI(fail=uinfo_fail)
        self.files = FakeFilesAPI(entries)
        self.download = FakeDownloadAdapter()


def make_service(client: FakeClient) -> DownloadService:
    return DownloadService(client)  # type: ignore[arg-type]


def test_download_file_resolves_name_and_dir(tmp_path):
    client = FakeClient()
    service = make_service(client)

    service.download_file("/apps/autobp/a.bin", tmp_path)

    call = client.download.calls[0]
    assert call["local"] == tmp_path / "a.bin"
    assert call["app_id"] == "124498919"
    assert call["user_id"] == 892640217
    assert call["resume"] is True


def test_name_override(tmp_path):
    client = FakeClient()
    make_service(client).download_file("/apps/autobp/a.bin", tmp_path, name="b.bin")
    assert client.download.calls[0]["local"] == tmp_path / "b.bin"


def test_relative_remote_path_rejected(tmp_path):
    with pytest.raises(ConfigError):
        make_service(FakeClient()).download_file("apps/autobp/a.bin", tmp_path)


def test_without_app_id_uses_dlink_route(tmp_path):
    client = FakeClient(app_id=None)
    make_service(client).download_file("/apps/autobp/a.bin", tmp_path)

    call = client.download.calls[0]
    assert call["app_id"] is None
    assert call["user_id"] is None


def test_uinfo_failure_falls_back_to_dlink(tmp_path):
    client = FakeClient(uinfo_fail=True)
    make_service(client).download_file("/apps/autobp/a.bin", tmp_path)

    call = client.download.calls[0]
    assert call["user_id"] is None


def test_download_dir_preserves_relative_structure(tmp_path):
    entries = [
        FileEntry(fs_id=1, path="/apps/autobp/photos", server_filename="photos", isdir=1),
        FileEntry(fs_id=2, path="/apps/autobp/photos/a.jpg", server_filename="a.jpg"),
        FileEntry(fs_id=3, path="/apps/autobp/photos/2024/b.png", server_filename="b.png"),
    ]
    client = FakeClient(entries=entries)

    results = make_service(client).download_dir("/apps/autobp/photos", tmp_path / "out")

    assert len(results) == 2
    locals_ = [call["local"] for call in client.download.calls]
    assert tmp_path / "out" / "a.jpg" in locals_
    assert tmp_path / "out" / "2024" / "b.png" in locals_


def test_local_path_uses_download_root_and_account(tmp_path):
    client = FakeClient()
    client.settings = Settings(download_root=tmp_path / "dl", account="work")
    service = make_service(client)

    path = service.local_path("/apps/autobp/a.bin")

    assert path == tmp_path / "dl" / "work" / "a.bin"


def test_explicit_local_dir_wins_over_download_root(tmp_path):
    client = FakeClient()
    client.settings = Settings(download_root=tmp_path / "dl", account="work")
    service = make_service(client)

    path = service.local_path("/apps/autobp/a.bin", tmp_path / "manual")

    assert path == tmp_path / "manual" / "a.bin"


def test_download_dir_skips_directories(tmp_path):
    entries = [
        FileEntry(fs_id=1, path="/apps/autobp/empty", server_filename="empty", isdir=1),
    ]
    client = FakeClient(entries=entries)

    results = make_service(client).download_dir("/apps/autobp/empty", tmp_path)

    assert results == []
    assert client.download.calls == []


def test_uinfo_transient_failure_retries_on_next_call(tmp_path):
    client = FakeClient(uinfo_fail=True)
    service = make_service(client)

    service.download_file("/apps/autobp/a.bin", tmp_path)
    assert client.download.calls[0]["user_id"] is None

    # 恢复后再次下载应能重新解析到 uk
    client.user.fail = False
    service.download_file("/apps/autobp/b.bin", tmp_path)
    assert client.download.calls[1]["user_id"] == 892640217
