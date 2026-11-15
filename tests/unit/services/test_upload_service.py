"""上传业务编排测试."""

from __future__ import annotations

import pytest

from baidu_automation.adapters.baidu.models import UserInfo
from baidu_automation.adapters.baidu.upload import UploadResult
from baidu_automation.core.config import Settings
from baidu_automation.core.exceptions import APIError, ConfigError
from baidu_automation.services.upload_service import UploadService


class FakeUserAPI:
    def __init__(self, vip_type: int = 2) -> None:
        self.vip_type = vip_type

    def uinfo(self) -> UserInfo:
        return UserInfo(vip_type=self.vip_type)


class FakeUploadAdapter:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def upload_file(self, path, remote_path, *, chunk_size, rtype, progress=None):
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
        self.settings = Settings(app_name=app_name)
        self.user = FakeUserAPI(vip_type)
        self.upload = FakeUploadAdapter()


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
