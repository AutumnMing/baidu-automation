"""files 命令组测试, 客户端被替换为内存实现."""

from __future__ import annotations

from typer.testing import CliRunner

from baidu_automation.adapters.baidu.models import FileEntry
from baidu_automation.cli.app import app
from baidu_automation.core.config import Settings
from baidu_automation.core.exceptions import APIError

runner = CliRunner()


class FakeFilesAPI:
    def __init__(self, *, deny_root: bool = False, missing: bool = False) -> None:
        self.calls: list[tuple] = []
        self.deny_root = deny_root
        self.missing = missing

    def list_dir(self, path, **kwargs):
        self.calls.append(("list_dir", path, kwargs))
        if self.deny_root and path == "/":
            raise APIError("路径超范围", errno=20020)
        if self.missing and path.startswith("/apps/"):
            raise APIError("接口返回错误码 -9: 文件或目录不存在", errno=-9)
        if path == "/apps/demo":
            return [
                FileEntry(fs_id=1, path=f"{path}/docs", server_filename="docs", isdir=1),
                FileEntry(
                    fs_id=2, path=f"{path}/a.txt", server_filename="a.txt", size=1536, category=4
                ),
            ]
        if path == "/apps/demo/docs":
            return [
                FileEntry(fs_id=3, path=f"{path}/deep", server_filename="deep", isdir=1),
                FileEntry(fs_id=4, path=f"{path}/x.txt", server_filename="x.txt"),
            ]
        return []

    def search(self, key, **kwargs):
        self.calls.append(("search", key, kwargs))
        return [FileEntry(fs_id=3, path=f"/apps/demo/{key}.txt", server_filename=f"{key}.txt")]

    def meta(self, path, **kwargs):
        self.calls.append(("meta", path))
        return FileEntry(
            fs_id=9,
            path=path,
            server_filename=path.rsplit("/", 1)[-1],
            size=4096,
            category=6,
            md5="cloudmd5",
            block_list=["aaa", "bbb"],
        )

    def filemetas(self, paths, **kwargs):
        self.calls.append(("filemetas", list(paths)))
        return [
            FileEntry(
                fs_id=9,
                path=path,
                server_filename=path.rsplit("/", 1)[-1],
                size=4096,
                category=6,
                md5="cloudmd5",
                block_list=["aaa", "bbb"],
            )
            for path in paths
        ]

    def create_dir(self, path, **kwargs):
        self.calls.append(("create_dir", path))
        return {"path": path, "errno": 0}

    def rename(self, path, newname):
        self.calls.append(("rename", path, newname))
        return {"errno": 0}

    def move(self, path, dest, *, newname=None):
        self.calls.append(("move", path, dest))
        return {"errno": 0}

    def copy(self, path, dest, *, newname=None):
        self.calls.append(("copy", path, dest))
        return {"errno": 0}

    def delete(self, paths):
        self.calls.append(("delete", list(paths)))
        return {"info": [{"errno": 0, "path": p} for p in paths]}


class FakeClient:
    def __init__(self, *, deny_root: bool = False, missing: bool = False) -> None:
        self.settings = Settings()
        self.files = FakeFilesAPI(deny_root=deny_root, missing=missing)

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False


def _patch(monkeypatch, *, deny_root: bool = False, missing: bool = False) -> FakeClient:
    fake = FakeClient(deny_root=deny_root, missing=missing)
    monkeypatch.setattr("baidu_automation.cli.files.build_client", lambda settings: fake)
    return fake


def test_list_prints_entries(monkeypatch):
    fake = _patch(monkeypatch)
    result = runner.invoke(app, ["files", "list", "/apps/demo"])
    assert result.exit_code == 0
    assert "a.txt" in result.output
    assert "DIR" in result.output
    assert fake.files.calls[0][0] == "list_dir"


def test_list_defaults_to_root(monkeypatch):
    monkeypatch.setenv("BD_APP_NAME", "autobp")
    fake = _patch(monkeypatch)
    result = runner.invoke(app, ["files", "list"])
    assert result.exit_code == 0
    # 即使配置了 BD_APP_NAME, 未传路径时默认仍列出根目录
    assert fake.files.calls[0][1] == "/"


def test_list_recursive_uses_list_dir(monkeypatch):
    fake = _patch(monkeypatch)
    result = runner.invoke(app, ["files", "list", "/apps/demo", "--recursive"])
    assert result.exit_code == 0
    assert fake.files.calls[0][0] == "list_dir"
    assert fake.files.calls[0][1] == "/apps/demo"
    assert "/apps/demo/docs/deep" in result.output


def test_list_recursive_dirs_only_and_depth(monkeypatch):
    fake = _patch(monkeypatch)
    result = runner.invoke(app, ["files", "list", "/apps/demo", "--dirs-only", "--depth", "2"])
    assert result.exit_code == 0
    assert fake.files.calls[0][0] == "list_dir"
    assert "docs/deep" in result.output
    assert "x.txt" not in result.output


def test_list_dirs_only_filters_flat_listing(monkeypatch):
    fake = _patch(monkeypatch)
    result = runner.invoke(app, ["files", "list", "/apps/demo", "--dirs-only"])
    assert result.exit_code == 0
    assert fake.files.calls[0][0] == "list_dir"
    assert "docs" in result.output
    assert "a.txt" not in result.output


def test_search_passes_keyword(monkeypatch):
    fake = _patch(monkeypatch)
    result = runner.invoke(app, ["files", "search", "report"])
    assert result.exit_code == 0
    assert fake.files.calls[0][0] == "search"
    assert fake.files.calls[0][1] == "report"


def test_mkdir_calls_api(monkeypatch):
    fake = _patch(monkeypatch)
    result = runner.invoke(app, ["files", "mkdir", "/apps/demo/new"])
    assert result.exit_code == 0
    assert ("create_dir", "/apps/demo/new") in fake.files.calls


def test_delete_requires_confirmation(monkeypatch):
    fake = _patch(monkeypatch)
    result = runner.invoke(app, ["files", "delete", "/apps/demo/a.txt"], input="n\n")
    assert result.exit_code != 0
    assert fake.files.calls == []


def test_delete_with_yes_skips_confirmation(monkeypatch):
    fake = _patch(monkeypatch)
    result = runner.invoke(app, ["files", "delete", "/apps/demo/a.txt", "--yes"])
    assert result.exit_code == 0
    assert fake.files.calls[0][0] == "delete"


def test_list_root_denied_falls_back_to_app_dir(monkeypatch):
    """根目录无权访问且配置了应用名时自动回落到应用目录, 而不是直接报错."""
    monkeypatch.setenv("BD_APP_NAME", "autobp")
    fake = _patch(monkeypatch, deny_root=True)
    result = runner.invoke(app, ["files", "list"])
    assert result.exit_code == 0
    assert "已改为列出应用目录 /apps/autobp" in result.output
    assert fake.files.calls[-1][1] == "/apps/autobp"


def test_list_missing_explicit_path_still_errors(monkeypatch):
    """显式指定且不是默认应用目录时, 路径不存在仍应报错."""
    _patch(monkeypatch, missing=True)
    result = runner.invoke(app, ["files", "list", "/apps/other"])
    assert result.exit_code != 0


def test_info_prints_details(monkeypatch):
    fake = _patch(monkeypatch)
    result = runner.invoke(app, ["files", "info", "/apps/demo/a.bin"])
    assert result.exit_code == 0
    assert "4096 字节" in result.output
    assert "aaa" in result.output
    assert "分片数  : 2" in result.output
    assert fake.files.calls[-1][0] == "filemetas"


def test_rename_move_copy_delegate(monkeypatch):
    fake = _patch(monkeypatch)
    runner.invoke(app, ["files", "rename", "/apps/demo/a.txt", "b.txt"])
    runner.invoke(app, ["files", "move", "/apps/demo/a.txt", "/apps/demo/sub"])
    runner.invoke(app, ["files", "copy", "/apps/demo/a.txt", "/apps/demo/sub"])

    names = [call[0] for call in fake.files.calls]
    assert names == ["rename", "move", "copy"]


def test_list_empty_directory(monkeypatch):
    fake = _patch(monkeypatch)
    fake.files.list_dir = lambda path, **kwargs: []  # type: ignore[method-assign]
    result = runner.invoke(app, ["files", "list", "/apps/demo"])
    assert result.exit_code == 0
    assert "(空)" in result.output
