"""文件业务层测试: 路径护栏与目录回落."""

from __future__ import annotations

import pytest

from baidu_automation.adapters.baidu.models import FileEntry
from baidu_automation.core.config import Settings
from baidu_automation.core.exceptions import APIError, ConfigError
from baidu_automation.services.file_service import FileService, PathScope


class FakeFilesAPI:
    def __init__(
        self, *, missing_app_dir: bool = False, probe_error: APIError | None = None
    ) -> None:
        self.missing_app_dir = missing_app_dir
        self.probe_error = probe_error
        self.calls: list[tuple[str, str]] = []

    def probe_path(self, path):
        self.calls.append(("probe_path", path))
        if self.probe_error is not None:
            raise self.probe_error
        return {"errno": 0, "list": []}

    def list_dir(self, path, **kwargs):
        self.calls.append(("list_dir", path))
        if self.missing_app_dir and path == "/apps/demo":
            raise APIError("接口返回错误码 -9", errno=-9)
        return [FileEntry(fs_id=1, path=f"{path}/a.txt", server_filename="a.txt")]

    def delete(self, paths):
        self.calls.append(("delete", ",".join(paths)))
        return {"info": [{"path": p} for p in paths]}

    def rename(self, path, newname):
        self.calls.append(("rename", path))
        return {"errno": 0}

    def move(self, path, dest, *, newname=None):
        self.calls.append(("move", f"{path}->{dest}"))
        return {"errno": 0}


class FakeClient:
    def __init__(self, settings: Settings, files: FakeFilesAPI) -> None:
        self.settings = settings
        self.files = files


def make_service(
    *, app_name="demo", allow_arbitrary=False, missing_app_dir=False, probe_error=None
):
    settings = Settings(app_name=app_name, allow_arbitrary_path=allow_arbitrary)
    files = FakeFilesAPI(missing_app_dir=missing_app_dir, probe_error=probe_error)
    return FileService(FakeClient(settings, files)), files  # type: ignore[arg-type]


def test_probe_scope_reports_full_access():
    service, files = make_service()

    result = service.probe_scope()

    assert result.scope is PathScope.FULL
    assert files.calls[-1] == ("probe_path", "/")


def test_probe_scope_reports_app_only_on_20020():
    service, _ = make_service(probe_error=APIError("路径超范围", errno=20020))

    assert service.probe_scope().scope is PathScope.APP_ONLY


def test_probe_scope_reports_app_only_on_31064():
    service, _ = make_service(probe_error=APIError("上传路径错误", errno=31064))

    assert service.probe_scope().scope is PathScope.APP_ONLY


def test_probe_scope_reports_unknown_on_other_error():
    service, _ = make_service(probe_error=APIError("权限不足", errno=20013))

    assert service.probe_scope().scope is PathScope.UNKNOWN


def test_default_dir_uses_app_dir():
    service, _ = make_service()
    assert service.default_dir() == "/apps/demo"


def test_list_dir_defaults_to_app_dir():
    service, files = make_service()
    result = service.list_dir()
    assert files.calls[0] == ("list_dir", "/apps/demo")
    assert result.fell_back_to_root is False


def test_list_dir_falls_back_to_root_when_app_dir_missing():
    service, files = make_service(missing_app_dir=True)

    result = service.list_dir()

    assert result.fell_back_to_root is True
    assert files.calls[-1] == ("list_dir", "/")


def test_path_guard_rejects_outside_app_dir():
    service, _ = make_service()
    with pytest.raises(ConfigError):
        service.list_dir("/other")
    with pytest.raises(ConfigError):
        service.info("/other/a.txt")
    with pytest.raises(ConfigError):
        service.delete(["/other/a.txt"])


def test_path_guard_allows_arbitrary_when_enabled():
    service, _ = make_service(allow_arbitrary=True)
    service.list_dir("/other")


def test_move_validates_both_paths():
    service, _ = make_service()
    with pytest.raises(ConfigError):
        service.move("/apps/demo/a.txt", "/other")
    service.move("/apps/demo/a.txt", "/apps/demo/sub")
