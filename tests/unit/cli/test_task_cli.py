"""task 命令组测试."""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from baidu_automation.cli.app import app
from baidu_automation.core.exceptions import TaskError
from baidu_automation.storage.task_store import TaskStore
from baidu_automation.tasks.manager import TaskManager
from baidu_automation.tasks.states import TaskType

runner = CliRunner()


def _task_db(tmp_path) -> Path:
    """默认账户的任务库路径."""
    return tmp_path / "profiles" / "default" / "tasks.db"


def _setup(tmp_path, monkeypatch) -> TaskManager:
    monkeypatch.setenv("BD_USER_CONFIG_DIR", str(tmp_path))
    return TaskManager(TaskStore(_task_db(tmp_path)))


def test_list_empty(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    result = runner.invoke(app, ["task", "list"])
    assert result.exit_code == 0
    assert "没有任务" in result.output


def test_list_shows_task(tmp_path, monkeypatch):
    manager = _setup(tmp_path, monkeypatch)
    task = manager.create(TaskType.UPLOAD, "a.txt", "/apps/a.txt", size=1024)
    manager.start(task)

    result = runner.invoke(app, ["task", "list"])

    assert result.exit_code == 0
    assert f"#{task.id}" in result.output
    assert "UPLOAD" in result.output
    assert "RUNNING" in result.output


def test_list_json(tmp_path, monkeypatch):
    manager = _setup(tmp_path, monkeypatch)
    manager.create(TaskType.DOWNLOAD, "/apps/a.bin", "a.bin", size=2048)

    result = runner.invoke(app, ["task", "list", "--json"])

    assert result.exit_code == 0
    payload = json.loads(result.output)
    assert payload[0]["type"] == "DOWNLOAD"
    assert payload[0]["percent"] == 0.0


def test_list_filters_invalid_status(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    result = runner.invoke(app, ["task", "list", "--status", "bogus"])
    assert result.exit_code != 0


def test_show_task(tmp_path, monkeypatch):
    manager = _setup(tmp_path, monkeypatch)
    task = manager.create(TaskType.UPLOAD, "a.txt", "/apps/a.txt")

    result = runner.invoke(app, ["task", "show", str(task.id)])

    assert result.exit_code == 0
    assert "PENDING" in result.output


def test_cancel_task(tmp_path, monkeypatch):
    manager = _setup(tmp_path, monkeypatch)
    task = manager.create(TaskType.UPLOAD, "a.txt", "/apps/a.txt")

    result = runner.invoke(app, ["task", "cancel", str(task.id)])

    assert result.exit_code == 0
    assert manager.get(task.id or 0).status.value == "CANCELLED"


def test_show_missing_task(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    result = runner.invoke(app, ["task", "show", "999"])
    assert result.exit_code != 0


class FakeDownloadService:
    calls: list[dict] = []

    def __init__(self, client) -> None:
        pass

    def download_file(
        self, remote, local=None, *, name=None, resume=True, progress=None, is_cancelled=None
    ):
        FakeDownloadService.calls.append({"remote": remote, "name": name, "resume": resume})


class FakeUploadService:
    calls: list[dict] = []

    def __init__(self, client) -> None:
        pass

    def upload_file(self, local, remote_dir=None, *, name=None, overwrite=False, progress=None):
        FakeUploadService.calls.append(
            {"local": local, "remote": remote_dir, "name": name, "overwrite": overwrite}
        )


class FakeClient:
    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False


def _patch_resume(monkeypatch, tmp_path) -> None:
    manager = TaskManager(TaskStore(_task_db(tmp_path)))
    monkeypatch.setattr("baidu_automation.cli.task.build_tasks", lambda settings, **kw: manager)
    monkeypatch.setattr("baidu_automation.cli.task.build_client", lambda settings: FakeClient())
    monkeypatch.setattr("baidu_automation.cli.task.DownloadService", FakeDownloadService)
    monkeypatch.setattr("baidu_automation.cli.task.UploadService", FakeUploadService)
    FakeDownloadService.calls.clear()
    FakeUploadService.calls.clear()


def test_resume_download_task(tmp_path, monkeypatch):
    _patch_resume(monkeypatch, tmp_path)
    manager = TaskManager(TaskStore(_task_db(tmp_path)))
    task = manager.create(TaskType.DOWNLOAD, "/apps/a.bin", str(tmp_path / "out" / "a.bin"))
    manager.start(task)
    manager.pause(task, "中断")

    result = runner.invoke(app, ["task", "resume", str(task.id)])

    assert result.exit_code == 0, result.output
    assert FakeDownloadService.calls[0]["resume"] is True
    assert manager.get(task.id or 0).status.value == "COMPLETED"


def test_resume_upload_task(tmp_path, monkeypatch):
    _patch_resume(monkeypatch, tmp_path)
    manager = TaskManager(TaskStore(_task_db(tmp_path)))
    local = tmp_path / "a.bin"
    local.write_bytes(b"data")
    task = manager.create(TaskType.UPLOAD, str(local), "/apps/a.bin")
    manager.start(task)
    manager.fail(task, "网络错误")

    result = runner.invoke(app, ["task", "resume", str(task.id)])

    assert result.exit_code == 0, result.output
    assert FakeUploadService.calls[0]["overwrite"] is True
    assert FakeUploadService.calls[0]["name"] == "a.bin"
    assert manager.get(task.id or 0).status.value == "COMPLETED"


def test_resume_completed_task_is_rejected(tmp_path, monkeypatch):
    _patch_resume(monkeypatch, tmp_path)
    manager = TaskManager(TaskStore(_task_db(tmp_path)))
    task = manager.create(TaskType.DOWNLOAD, "/apps/a.bin", str(tmp_path / "a.bin"))
    manager.start(task)
    manager.complete(task)

    result = runner.invoke(app, ["task", "resume", str(task.id)])

    assert result.exit_code != 0


def test_resume_compress_task_is_rejected(tmp_path, monkeypatch):
    _patch_resume(monkeypatch, tmp_path)
    manager = TaskManager(TaskStore(_task_db(tmp_path)))
    task = manager.create(TaskType.COMPRESS, "a", "a.7z")
    manager.start(task)
    manager.fail(task, "中断")

    result = runner.invoke(app, ["task", "resume", str(task.id)])

    assert result.exit_code != 0
    assert isinstance(result.exception, TaskError)
    assert "压缩任务不支持恢复" in str(result.exception)
    assert manager.get(task.id or 0).status.value == "FAILED"


def test_list_all_accounts_merges_and_tags_account(tmp_path, monkeypatch):
    monkeypatch.setenv("BD_USER_CONFIG_DIR", str(tmp_path))
    m_work = TaskManager(TaskStore(tmp_path / "profiles" / "work" / "tasks.db"))
    m_work.create(TaskType.UPLOAD, "a.txt", "/apps/a.txt", size=100)
    m_personal = TaskManager(TaskStore(tmp_path / "profiles" / "personal" / "tasks.db"))
    m_personal.create(TaskType.DOWNLOAD, "/apps/b.bin", "b.bin", size=200)

    res_json = runner.invoke(app, ["task", "list", "--all", "--json"])
    assert res_json.exit_code == 0, res_json.output
    payload = json.loads(res_json.output)
    assert {item["account"] for item in payload} == {"work", "personal"}

    res_text = runner.invoke(app, ["task", "list", "--all"])
    assert res_text.exit_code == 0, res_text.output
    assert "[work]" in res_text.output
    assert "[personal]" in res_text.output


def test_list_all_accounts_skips_corrupt_db(tmp_path, monkeypatch):
    monkeypatch.setenv("BD_USER_CONFIG_DIR", str(tmp_path))
    m_work = TaskManager(TaskStore(tmp_path / "profiles" / "work" / "tasks.db"))
    m_work.create(TaskType.UPLOAD, "a.txt", "/apps/a.txt", size=100)
    bad_dir = tmp_path / "profiles" / "broken"
    bad_dir.mkdir(parents=True, exist_ok=True)
    (bad_dir / "tasks.db").write_bytes(b"not a sqlite db")

    result = runner.invoke(app, ["task", "list", "--all", "--json"])
    assert result.exit_code == 0
    # stderr 告警不应污染 stdout 的 JSON 载荷, 但 CliRunner 默认合并输出, 故从首行 '[' 起解析
    payload = json.loads(result.output[result.output.index("[") :])
    assert len(payload) == 1
    assert payload[0]["account"] == "work"
