"""文件业务层测试: 路径护栏与目录回落."""

from __future__ import annotations

import pytest

from baidu_automation.adapters.baidu.models import FileEntry
from baidu_automation.core.config import Settings
from baidu_automation.core.exceptions import APIError, ConfigError
from baidu_automation.services.file_service import FileService, PathScope


class FakeFilesAPI:
    def __init__(
        self,
        *,
        root_denied_errno: int | None = None,
        probe_error: APIError | None = None,
        list_error: APIError | None = None,
        filemetas_error: APIError | None = None,
        listall_error: APIError | None = None,
        tree: dict[str, list[FileEntry]] | None = None,
    ) -> None:
        self.root_denied_errno = root_denied_errno
        self.probe_error = probe_error
        self.list_error = list_error
        self.filemetas_error = filemetas_error
        self.listall_error = listall_error
        self.tree = tree or {}
        self.calls: list[tuple] = []

    def probe_path(self, path):
        self.calls.append(("probe_path", path))
        if self.probe_error is not None:
            raise self.probe_error
        return {"errno": 0, "list": []}

    def list_dir(self, path, **kwargs):
        self.calls.append(("list_dir", path))
        if self.root_denied_errno is not None and path == "/":
            raise APIError("路径超范围", errno=self.root_denied_errno)
        if self.list_error is not None:
            raise self.list_error
        if self.tree:
            return self.tree.get(path, [])
        return [FileEntry(fs_id=1, path=f"{path}/a.txt", server_filename="a.txt")]

    def filemetas(self, paths, *, dlink=False, **kwargs):
        self.calls.append(("filemetas", tuple(paths), dlink))
        if self.filemetas_error is not None:
            raise self.filemetas_error
        return [
            FileEntry(
                fs_id=99,
                path=p,
                server_filename=p.rsplit("/", 1)[-1],
                dlink="https://d.pcs.baidu.com/dlink" if dlink else None,
            )
            for p in paths
        ]

    def list_all(self, dir_path, **kwargs):
        self.calls.append(("list_all", dir_path))
        if self.listall_error is not None:
            raise self.listall_error
        return [
            FileEntry(fs_id=1, path=f"{dir_path}/sub", server_filename="sub", isdir=1),
            FileEntry(fs_id=2, path=f"{dir_path}/a.txt", server_filename="a.txt", isdir=0),
        ]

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
    *,
    app_name="demo",
    allow_arbitrary=False,
    root_denied_errno=None,
    probe_error=None,
    list_error=None,
    filemetas_error=None,
    listall_error=None,
    tree=None,
):
    settings = Settings(app_name=app_name, allow_arbitrary_path=allow_arbitrary)
    files = FakeFilesAPI(
        root_denied_errno=root_denied_errno,
        probe_error=probe_error,
        list_error=list_error,
        filemetas_error=filemetas_error,
        listall_error=listall_error,
        tree=tree,
    )
    return FileService(FakeClient(settings, files)), files  # type: ignore[arg-type]


def _tree_map() -> dict[str, list[FileEntry]]:
    return {
        "/root": [
            FileEntry(fs_id=1, path="/root/dir1", server_filename="dir1", isdir=1),
            FileEntry(fs_id=2, path="/root/a.txt", server_filename="a.txt"),
        ],
        "/root/dir1": [
            FileEntry(fs_id=3, path="/root/dir1/sub", server_filename="sub", isdir=1),
            FileEntry(fs_id=4, path="/root/dir1/b.txt", server_filename="b.txt"),
        ],
        "/root/dir1/sub": [
            FileEntry(fs_id=5, path="/root/dir1/sub/deeper", server_filename="deeper", isdir=1),
            FileEntry(fs_id=6, path="/root/dir1/sub/c.txt", server_filename="c.txt"),
        ],
        "/root/dir1/sub/deeper": [
            FileEntry(fs_id=7, path="/root/dir1/sub/deeper/d.txt", server_filename="d.txt"),
        ],
    }


def test_list_tree_filters_depth_and_dirs():
    service, files = make_service(allow_arbitrary=True, tree=_tree_map())

    result = service.list_tree("/root", dirs_only=True, max_depth=2, order="name", desc=False)

    assert [entry.path for entry in result.entries] == ["/root/dir1", "/root/dir1/sub"]
    assert [call[1] for call in files.calls] == ["/root", "/root/dir1"]


def test_list_tree_keeps_files_when_not_dirs_only():
    service, _ = make_service(allow_arbitrary=True, tree=_tree_map())

    result = service.list_tree("/root", order="name", desc=False)

    paths = [entry.path for entry in result.entries]
    assert "/root/a.txt" in paths
    assert "/root/dir1/sub/deeper" in paths
    assert "/root/dir1/sub/deeper/d.txt" in paths
    assert "/other/x.txt" not in paths


def test_list_tree_falls_back_to_app_dir_when_root_denied():
    tree = {"/apps/demo": [FileEntry(fs_id=1, path="/apps/demo/x", server_filename="x")]}
    service, files = make_service(app_name="demo", root_denied_errno=20020, tree=tree)

    result = service.list_tree(order="name", desc=False)

    assert result.fell_back_to_app_dir is True
    assert [entry.path for entry in result.entries] == ["/apps/demo/x"]
    assert [call[1] for call in files.calls] == ["/", "/apps/demo"]


def test_probe_scope_reports_full_access():
    service, files = make_service()

    result = service.probe_scope()

    assert result.list_scope is PathScope.FULL
    assert result.restricted_scope is PathScope.FULL
    assert ("list_dir", "/") in files.calls
    assert files.calls[-1] == ("probe_path", "/")


def test_probe_scope_detects_restricted_interfaces_only():
    service, _ = make_service(probe_error=APIError("路径超范围", errno=20020))

    result = service.probe_scope()

    assert result.list_scope is PathScope.FULL
    assert result.restricted_scope is PathScope.APP_ONLY


def test_probe_scope_detects_list_restriction():
    service, _ = make_service(list_error=APIError("路径超范围", errno=20020))

    assert service.probe_scope().list_scope is PathScope.APP_ONLY


def test_probe_scope_treats_31064_as_restricted():
    service, _ = make_service(probe_error=APIError("上传路径错误", errno=31064))

    assert service.probe_scope().restricted_scope is PathScope.APP_ONLY


def test_probe_scope_reports_unknown_on_other_error():
    service, _ = make_service(probe_error=APIError("权限不足", errno=20013))

    assert service.probe_scope().restricted_scope is PathScope.UNKNOWN


def test_default_dir_uses_root():
    service, _ = make_service()
    assert service.default_dir() == "/"


def test_list_dir_defaults_to_root_even_with_app_dir():
    service, files = make_service(app_name="demo", allow_arbitrary=False)
    result = service.list_dir()
    assert files.calls[0] == ("list_dir", "/")
    assert result.fell_back_to_app_dir is False


@pytest.mark.parametrize("errno", [20020, 31064])
def test_list_dir_falls_back_to_app_dir_when_root_denied(errno):
    service, files = make_service(root_denied_errno=errno)

    result = service.list_dir()

    assert result.fell_back_to_app_dir is True
    assert files.calls == [("list_dir", "/"), ("list_dir", "/apps/demo")]


def test_list_dir_explicit_root_still_blocked_by_path_guard():
    service, _ = make_service(app_name="demo", allow_arbitrary=False)
    with pytest.raises(ConfigError):
        service.list_dir("/")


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


def test_info_uses_filemetas_primary():
    service, files = make_service()
    entry = service.info("/apps/demo/a.txt")
    assert entry.fs_id == 99
    assert entry.dlink == "https://d.pcs.baidu.com/dlink"
    assert files.calls[0] == ("filemetas", ("/apps/demo/a.txt",), True)


def test_info_falls_back_to_parent_list_on_20020():
    service, files = make_service(
        allow_arbitrary=True,
        filemetas_error=APIError("路径超范围", errno=20020),
        tree={"/other": [FileEntry(fs_id=7, path="/other/b.txt", server_filename="b.txt")]},
    )
    entry = service.info("/other/b.txt")
    assert entry.fs_id == 7
    assert ("list_dir", "/other") in files.calls


def test_info_raises_not_found_when_missing_in_fallback():
    service, _ = make_service(
        allow_arbitrary=True,
        filemetas_error=APIError("路径超范围", errno=20020),
        tree={"/other": []},
    )
    with pytest.raises(APIError) as excinfo:
        service.info("/other/missing.txt")
    assert excinfo.value.errno == -9


def test_list_files_in_app_dir_uses_listall():
    service, files = make_service()
    entries = service.list_files("/apps/demo")
    assert [e.path for e in entries] == ["/apps/demo/a.txt"]
    assert files.calls[0] == ("list_all", "/apps/demo")


def test_list_files_in_app_dir_falls_back_to_list_tree_on_20020():
    service, files = make_service(
        listall_error=APIError("路径超范围", errno=20020),
        tree={"/apps/demo": [FileEntry(fs_id=3, path="/apps/demo/x.txt", server_filename="x.txt")]},
    )
    entries = service.list_files("/apps/demo")
    assert [e.path for e in entries] == ["/apps/demo/x.txt"]
    assert ("list_all", "/apps/demo") in files.calls
    assert ("list_dir", "/apps/demo") in files.calls


def test_list_files_outside_app_dir_uses_list_tree_directly():
    service, files = make_service(allow_arbitrary=True, tree=_tree_map())
    entries = service.list_files("/root")
    assert [e.path for e in entries] == [
        "/root/a.txt",
        "/root/dir1/b.txt",
        "/root/dir1/sub/c.txt",
        "/root/dir1/sub/deeper/d.txt",
    ]
    assert all(call[0] == "list_dir" for call in files.calls)
