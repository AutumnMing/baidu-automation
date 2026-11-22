"""JSON 输出契约测试: schema 1 保持不变, schema 2 使用统一外壳."""

from __future__ import annotations

import json
import sys

import pytest
from typer.testing import CliRunner

from baidu_automation.cli.app import app, run
from baidu_automation.core.exceptions import APIError

runner = CliRunner()


class FakeClient:
    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False


def _run_without_logging(monkeypatch) -> None:
    monkeypatch.setattr("baidu_automation.cli.app.setup_logging", lambda *args, **kwargs: None)


def test_schema1_success_keeps_legacy_shape():
    result = runner.invoke(app, ["account", "list", "--json"])

    assert result.exit_code == 0
    assert json.loads(result.stdout) == []


def test_schema2_success_wraps_data():
    result = runner.invoke(app, ["--json-version", "2", "account", "list", "--json"])

    assert result.exit_code == 0
    assert json.loads(result.stdout) == {"ok": True, "schema": 2, "data": []}


def test_schema2_task_list_wraps_empty_list():
    result = runner.invoke(app, ["--json-version", "2", "task", "list", "--json"])

    assert result.exit_code == 0
    assert json.loads(result.stdout) == {"ok": True, "schema": 2, "data": []}


def test_schema2_upload_dir_empty_returns_json(monkeypatch, tmp_path):
    monkeypatch.setattr("baidu_automation.cli.upload.build_client", lambda settings: FakeClient())
    monkeypatch.setattr("baidu_automation.cli.upload.UploadService", lambda client: object())
    empty = tmp_path / "empty"
    empty.mkdir()

    result = runner.invoke(app, ["--json-version", "2", "upload", "dir", str(empty), "--json"])

    assert result.exit_code == 0
    assert json.loads(result.stdout) == {
        "ok": True,
        "schema": 2,
        "data": {"total": 0, "succeeded": 0, "failed": 0, "failures": []},
    }


def test_schema2_error_envelope_on_stderr(monkeypatch, capsys):
    _run_without_logging(monkeypatch)
    monkeypatch.setattr(sys, "argv", ["bd", "--json-version", "2", "task", "show", "999", "--json"])

    with pytest.raises(SystemExit) as excinfo:
        run()

    assert excinfo.value.code == 7
    payload = json.loads(capsys.readouterr().err)
    assert payload["ok"] is False
    assert payload["schema"] == 2
    assert payload["error"] == {
        "code": "TASK",
        "exit_code": 7,
        "message": "任务不存在",
        "detail": "task_id=999",
    }


def test_schema2_api_error_includes_errno(monkeypatch, capsys):
    _run_without_logging(monkeypatch)

    def boom(settings):
        raise APIError("接口错误", errno=20012, request_id="req-1")

    monkeypatch.setattr("baidu_automation.cli.user.build_client", boom)
    monkeypatch.setattr(sys, "argv", ["bd", "--json-version", "2", "user", "info", "--json"])

    with pytest.raises(SystemExit) as excinfo:
        run()

    assert excinfo.value.code == 4
    payload = json.loads(capsys.readouterr().err)
    assert payload["error"]["code"] == "API"
    assert payload["error"]["errno"] == 20012
    assert payload["error"]["request_id"] == "req-1"


def test_schema2_without_json_flag_keeps_text(monkeypatch, capsys):
    _run_without_logging(monkeypatch)
    monkeypatch.setattr(sys, "argv", ["bd", "--json-version", "2", "task", "show", "999"])

    with pytest.raises(SystemExit) as excinfo:
        run()

    assert excinfo.value.code == 7
    stderr = capsys.readouterr().err
    assert "错误" in stderr
    assert not stderr.strip().startswith("{")


def test_schema1_error_keeps_text(monkeypatch, capsys):
    _run_without_logging(monkeypatch)
    monkeypatch.setattr(sys, "argv", ["bd", "task", "show", "999", "--json"])

    with pytest.raises(SystemExit) as excinfo:
        run()

    assert excinfo.value.code == 7
    stderr = capsys.readouterr().err
    assert "错误" in stderr
    assert not stderr.strip().startswith("{")


def test_invalid_json_version_is_rejected():
    result = runner.invoke(app, ["--json-version", "3", "task", "list"])

    assert result.exit_code == 2
