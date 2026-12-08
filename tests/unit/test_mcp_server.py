"""MCP 工具测试: 注册、参数转发与破坏性操作确认."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

pytest.importorskip("mcp")

from baidu_automation import mcp_server  # noqa: E402
from baidu_automation.adapters.baidu.download import DownloadResult  # noqa: E402
from baidu_automation.adapters.baidu.models import FileEntry  # noqa: E402
from baidu_automation.adapters.baidu.upload import UploadResult  # noqa: E402
from baidu_automation.core.config import Settings  # noqa: E402
from baidu_automation.core.exceptions import TaskError  # noqa: E402
from baidu_automation.services.batch_service import BatchItemResult  # noqa: E402
from baidu_automation.services.file_service import ListResult  # noqa: E402
from baidu_automation.tasks.models import Task  # noqa: E402
from baidu_automation.tasks.states import TaskStatus, TaskType  # noqa: E402

ENTRY = FileEntry(fs_id=1, path="/apps/demo/a.txt", server_filename="a.txt", size=10)


class FakeFiles:
    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def list_dir(self, path=None, **kwargs):
        self.calls.append(("list_dir", path, kwargs))
        return ListResult([ENTRY])

    def list_tree(self, path=None, **kwargs):
        self.calls.append(("list_tree", path, kwargs))
        return ListResult([ENTRY])

    def search(self, query, dir_path=None, recursion=True):
        self.calls.append(("search", query, dir_path, recursion))
        return [ENTRY]

    def info(self, path):
        self.calls.append(("info", path))
        return ENTRY

    def mkdir(self, path):
        return {"path": path}

    def rename(self, path, newname):
        return {"path": path, "newname": newname}

    def move(self, path, dest, newname=None):
        return {"path": path, "dest": dest, "newname": newname}

    def copy(self, path, dest, newname=None):
        return {"path": path, "dest": dest, "newname": newname}

    def delete(self, paths):
        self.calls.append(("delete", paths))
        return {"info": [{"path": path} for path in paths]}


class FakeTasks:
    def __init__(self) -> None:
        self.status_filter = None

    def list_tasks(self, status=None, limit=50):
        self.status_filter = status
        return [_task()]

    def get(self, task_id):
        return _task(task_id)

    def cancel(self, task_id):
        task = _task(task_id)
        task.status = TaskStatus.CANCELLED
        return task


class FakeBatches:
    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def upload_file(self, local_path, remote_dir=None, *, name=None, overwrite=False):
        self.calls.append(("upload", local_path, remote_dir, name, overwrite))
        return BatchItemResult(
            source=str(local_path),
            target="/apps/demo/a.txt",
            task=_task(),
            upload=UploadResult(path="/apps/demo/a.txt", size=10, part_count=1),
        )

    def download_file(self, remote_path, local_dir=None, *, name=None, resume=True):
        self.calls.append(("download", remote_path, local_dir, name, resume))
        return BatchItemResult(
            source=remote_path,
            target="D:/out/a.txt",
            task=_task(),
            download=DownloadResult(path=remote_path, local_path=Path("D:/out/a.txt"), size=10),
        )

    def download_dir(self, remote_dir, local_dir, *, resume=True, concurrency=None):
        from baidu_automation.services.batch_service import BatchResult

        self.calls.append(("download_dir", remote_dir, local_dir, resume, concurrency))
        return BatchResult(
            [
                BatchItemResult(
                    source=f"{remote_dir}/a.txt",
                    target=f"{local_dir}/a.txt",
                    task=_task(),
                    skipped=True,
                )
            ]
        )


class FakeBaidu:
    def __init__(self) -> None:
        self.files = FakeFiles()
        self.tasks = FakeTasks()
        self.batches = FakeBatches()

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False


def _task(task_id: int = 1) -> Task:
    return Task(
        id=task_id,
        type=TaskType.UPLOAD,
        source="D:/a.txt",
        target="/apps/demo/a.txt",
        size=10,
        status=TaskStatus.PENDING,
    )


@pytest.fixture(autouse=True)
def reset_default_account():
    yield
    mcp_server._DEFAULT_ACCOUNT = None


@pytest.fixture
def fake_baidu(monkeypatch):
    fake = FakeBaidu()
    monkeypatch.setattr(mcp_server, "_open", lambda account: fake)
    return fake


def test_tools_are_registered():
    tools = asyncio.run(mcp_server.server.list_tools())
    names = {tool.name for tool in tools}

    assert {
        "list_files",
        "search_files",
        "file_info",
        "mkdir",
        "move",
        "copy",
        "delete_files",
        "upload_file",
        "download_file",
        "list_tasks",
    } <= names


def test_list_files_returns_dicts(fake_baidu):
    result = mcp_server.list_files(path="/apps/demo")

    assert result[0]["path"] == "/apps/demo/a.txt"
    assert fake_baidu.files.calls[0][0] == "list_dir"


def test_list_files_recursive_uses_tree(fake_baidu):
    mcp_server.list_files(path="/apps/demo", recursive=True, depth=2)

    method, _, kwargs = fake_baidu.files.calls[0]
    assert method == "list_tree"
    assert kwargs["max_depth"] == 2


def test_search_and_info(fake_baidu):
    assert mcp_server.search_files("abc")[0]["server_filename"] == "a.txt"
    assert mcp_server.file_info("/apps/demo/a.txt")["path"] == "/apps/demo/a.txt"


def test_file_management_tools(fake_baidu):
    assert mcp_server.mkdir("/apps/demo/x")["path"] == "/apps/demo/x"
    assert mcp_server.rename("/apps/demo/a", "b")["newname"] == "b"
    assert mcp_server.move("/apps/demo/a", "/apps/demo/sub")["dest"] == "/apps/demo/sub"
    assert mcp_server.copy("/apps/demo/a", "/apps/demo/sub")["dest"] == "/apps/demo/sub"


def test_delete_requires_confirm(fake_baidu):
    with pytest.raises(ValueError):
        mcp_server.delete_files(["/apps/demo/a"])

    assert fake_baidu.files.calls == []

    result = mcp_server.delete_files(["/apps/demo/a"], confirm=True)

    assert result["info"][0]["path"] == "/apps/demo/a"
    assert fake_baidu.files.calls[0] == ("delete", ["/apps/demo/a"])


def test_upload_and_download(fake_baidu):
    uploaded = mcp_server.upload_file("D:/a.txt", remote_dir="/apps/demo")
    downloaded = mcp_server.download_file("/apps/demo/a.txt")

    assert uploaded["path"] == "/apps/demo/a.txt"
    assert downloaded["local_path"] == "D:/out/a.txt"
    assert fake_baidu.batches.calls[0][0] == "upload"
    assert fake_baidu.batches.calls[1][0] == "download"


def test_task_tools(fake_baidu):
    tasks = mcp_server.list_tasks(status="pending")
    shown = mcp_server.get_task(1)
    cancelled = mcp_server.cancel_task(1)

    assert tasks[0]["id"] == 1
    assert fake_baidu.tasks.status_filter == TaskStatus.PENDING
    assert shown["source"] == "D:/a.txt"
    assert cancelled["status"] == "CANCELLED"


def test_unknown_task_status_raises(fake_baidu):
    with pytest.raises(TaskError):
        mcp_server.list_tasks(status="bogus")


def test_auth_status_reads_local_store(monkeypatch, tmp_path):
    monkeypatch.setattr(mcp_server, "_settings", lambda account: Settings(user_config_dir=tmp_path))

    status = mcp_server.auth_status()

    assert status["logged_in"] is False


def test_settings_resolves_account():
    settings = mcp_server._settings("work")

    assert settings.profile_name == "work"


def test_open_builds_baidu_from_settings(monkeypatch):
    seen: dict = {}

    class FakeBaiduClass:
        @staticmethod
        def from_settings(settings):
            seen["profile"] = settings.profile_name
            return FakeBaidu()

    monkeypatch.setattr(mcp_server, "Baidu", FakeBaiduClass)

    mcp_server._open("work")

    assert seen == {"profile": "work"}


def test_run_uses_stdio_and_sets_account(monkeypatch):
    calls: dict = {}
    monkeypatch.setattr(mcp_server.server, "run", lambda **kwargs: calls.update(kwargs))

    mcp_server.run("work")

    assert mcp_server._DEFAULT_ACCOUNT == "work"
    assert calls == {"transport": "stdio"}


def test_download_dir_tool_returns_summary(fake_baidu):
    result = mcp_server.download_dir("/apps/demo", "D:/out", resume=False, concurrency=2)

    assert result == {
        "total": 1,
        "succeeded": 1,
        "skipped": 1,
        "failed": 0,
        "failures": [],
    }
    assert fake_baidu.batches.calls[-1] == ("download_dir", "/apps/demo", "D:/out", False, 2)
