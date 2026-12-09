"""上传业务编排测试."""

from __future__ import annotations

import pytest

from baidu_automation.adapters.baidu.models import FileEntry, UserInfo
from baidu_automation.adapters.baidu.upload import UploadResult
from baidu_automation.core.config import Settings
from baidu_automation.core.exceptions import APIError, ConfigError
from baidu_automation.services.upload_service import UploadService


class FakeUserAPI:
    def __init__(self, vip_type: int = 2) -> None:
        self.vip_type = vip_type

    def uinfo(self) -> UserInfo:
        return UserInfo(vip_type=self.vip_type)


class FakeFilesAPI:
    def __init__(self, entries: dict[str, FileEntry] | None = None) -> None:
        self.entries = entries or {}

    def meta(self, path: str) -> FileEntry:
        if path not in self.entries:
            raise APIError("文件不存在", errno=-9)
        return self.entries[path]


class FakeUploadAdapter:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def upload_file(
        self,
        path,
        remote_path,
        *,
        chunk_size,
        single_upload_limit=0,
        rtype,
        progress=None,
        is_cancelled=None,
        resume=True,
        chunk_concurrency=1,
    ):
        self.calls.append(
            {
                "path": path,
                "remote": remote_path,
                "chunk_size": chunk_size,
                "rtype": rtype,
            }
        )
        return UploadResult(path=remote_path, size=10, part_count=1)


class FakeClient:
    def __init__(self, app_name: str | None = "autobp", vip_type: int = 2) -> None:
        self.settings = Settings(app_name=app_name, allow_arbitrary_path=True)
        self.user = FakeUserAPI(vip_type)
        self.upload = FakeUploadAdapter()
        self.files = FakeFilesAPI()


def make_service(client: FakeClient) -> UploadService:
    return UploadService(client)  # type: ignore[arg-type]


def test_defaults_to_app_dir(tmp_path):
    client = FakeClient()
    local = tmp_path / "a.txt"
    local.write_bytes(b"x")

    result = make_service(client).upload_file(local)

    assert result.path == "/apps/autobp/a.txt"
    assert client.upload.calls[0]["rtype"] == 1


def test_custom_remote_dir_and_name(tmp_path):
    client = FakeClient()
    local = tmp_path / "a.txt"
    local.write_bytes(b"x")

    make_service(client).upload_file(local, "/my/folder", name="b.txt", overwrite=True)

    call = client.upload.calls[0]
    assert call["remote"] == "/my/folder/b.txt"
    assert call["rtype"] == 3


def test_missing_local_file(tmp_path):
    with pytest.raises(ConfigError) as excinfo:
        make_service(FakeClient()).upload_file(tmp_path / "nope.txt")
    assert "不存在" in str(excinfo.value)


def test_directory_rejected(tmp_path):
    with pytest.raises(ConfigError):
        make_service(FakeClient()).upload_file(tmp_path)


def test_requires_app_name_without_remote(tmp_path):
    client = FakeClient(app_name=None)
    local = tmp_path / "a.txt"
    local.write_bytes(b"x")
    with pytest.raises(ConfigError) as excinfo:
        make_service(client).upload_file(local)
    assert "BD_APP_NAME" in str(excinfo.value)


def test_remote_must_be_absolute(tmp_path):
    local = tmp_path / "a.txt"
    local.write_bytes(b"x")
    with pytest.raises(ConfigError):
        make_service(FakeClient()).upload_file(local, "relative/dir")


@pytest.mark.parametrize(
    ("vip_type", "expected"),
    [
        (0, 4 * 1024 * 1024),
        (1, 16 * 1024 * 1024),
        (2, 32 * 1024 * 1024),
        (9, 4 * 1024 * 1024),
    ],
)
def test_chunk_size_by_vip(vip_type, expected):
    service = make_service(FakeClient(vip_type=vip_type))
    assert service.chunk_size == expected


def test_chunk_size_falls_back_when_uinfo_fails(tmp_path):
    class BrokenUser:
        def uinfo(self):
            raise APIError("查询失败", errno=20012)

    client = FakeClient()
    client.user = BrokenUser()  # type: ignore[assignment]

    assert make_service(client).chunk_size == 4 * 1024 * 1024


def test_skip_existing_skips_matching_remote_file(tmp_path):
    import hashlib

    local = tmp_path / "same.bin"
    payload = b"hello world"
    local.write_bytes(payload)
    md5 = hashlib.md5(payload).hexdigest()

    client = FakeClient()
    client.files.entries["/apps/autobp/same.bin"] = FileEntry(
        fs_id=99,
        path="/apps/autobp/same.bin",
        server_filename="same.bin",
        size=len(payload),
        md5=md5,
        isdir=0,
    )

    result = make_service(client).upload_file(local, skip_existing=True)

    assert result.skipped is True
    assert result.fs_id == 99
    assert client.upload.calls == []


def test_skip_existing_uploads_when_md5_differs(tmp_path):
    local = tmp_path / "diff.bin"
    payload = b"hello world"
    local.write_bytes(payload)

    client = FakeClient()
    client.files.entries["/apps/autobp/diff.bin"] = FileEntry(
        fs_id=99,
        path="/apps/autobp/diff.bin",
        server_filename="diff.bin",
        size=len(payload),
        md5="0" * 32,
        isdir=0,
    )

    result = make_service(client).upload_file(local, skip_existing=True)

    assert result.skipped is False
    assert len(client.upload.calls) == 1
