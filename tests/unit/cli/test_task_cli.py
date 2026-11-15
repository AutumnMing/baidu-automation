"""task 命令组测试."""

from __future__ import annotations

import json

from typer.testing import CliRunner

from baidu_automation.cli.app import app
from baidu_automation.storage.task_store import TaskStore
from baidu_automation.tasks.manager import TaskManager
from baidu_automation.tasks.states import TaskType

runner = CliRunner()


def _setup(tmp_path, monkeypatch) -> TaskManager:
    monkeypatch.setenv("BD_USER_CONFIG_DIR", str(tmp_path))
    return TaskManager(TaskStore(tmp_path / "tasks.db"))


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
