"""files 命令组测试, 客户端被替换为内存实现."""

from __future__ import annotations

from typer.testing import CliRunner

from baidu_automation.adapters.baidu.models import FileEntry
from baidu_automation.cli.app import app
from baidu_automation.core.exceptions import APIError

runner = CliRunner()


class FakeFilesAPI:
    def __init__(self, missing: bool = False) -> None:
        self.calls: list[tuple] = []
        self.missing = missing

    def list_dir(self, path, **kwargs):
        self.calls.append(("list_dir", path, kwargs))
        if self.missing:
            raise APIError("接口返回错误码 -9: 文件或目录不存在", errno=-9)
        return [
            FileEntry(fs_id=1, path=f"{path}/docs", server_filename="docs", isdir=1),
            FileEntry(
                fs_id=2, path=f"{path}/a.txt", server_filename="a.txt", size=1536, category=4
            ),
        ]

    def search(self, key, **kwargs):
        self.calls.append(("search", key, kwargs))
        return [FileEntry(fs_id=3, path=f"/apps/demo/{key}.txt", server_filename=f"{key}.txt")]

    def create_dir(self, path, **kwargs):
        self.calls.append(("create_dir", path))
        return {"path": path, "errno": 0}

    def delete(self, paths):
        self.calls.append(("delete", list(paths)))
        return {"info": [{"errno": 0, "path": p} for p in paths]}


class FakeClient:
    def __init__(self, missing: bool = False) -> None:
        self.files = FakeFilesAPI(missing)

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False


def _patch(monkeypatch, *, missing: bool = False) -> FakeClient:
    fake = FakeClient(missing)
    monkeypatch.setattr("baidu_automation.cli.files.build_client", lambda settings: fake)
    return fake


def test_list_prints_entries(monkeypatch):
    fake = _patch(monkeypatch)
    result = runner.invoke(app, ["files", "list", "/apps/demo"])
    assert result.exit_code == 0
    assert "a.txt" in result.output
    assert "DIR" in result.output
    assert fake.files.calls[0][0] == "list_dir"


def test_list_defaults_to_app_dir(monkeypatch):
    fake = _patch(monkeypatch)
    result = runner.invoke(app, ["files", "list"])
    assert result.exit_code == 0
    # 未配置 BD_APP_NAME 时回落到根目录
    assert fake.files.calls[0][1] == "/"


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


def test_list_missing_app_dir_shows_hint(monkeypatch):
    """新账号首次使用时应用目录还不存在, 应给出提示而不是报错."""
    _patch(monkeypatch, missing=True)
    monkeypatch.setenv("BD_APP_NAME", "autobp")
    result = runner.invoke(app, ["files", "list"])
    assert result.exit_code == 0
    assert "尚未创建" in result.output


def test_list_missing_explicit_path_still_errors(monkeypatch):
    _patch(monkeypatch, missing=True)
    result = runner.invoke(app, ["files", "list", "/nope"])
    assert result.exit_code != 0
