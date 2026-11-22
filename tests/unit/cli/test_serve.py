"""bd serve 命令测试."""

from __future__ import annotations

import uvicorn
from typer.testing import CliRunner

from baidu_automation.cli.app import app
from baidu_automation.core.exceptions import ConfigError

runner = CliRunner()


def test_rejects_non_loopback_host():
    result = runner.invoke(app, ["serve", "--host", "0.0.0.0"])

    assert result.exit_code != 0
    assert isinstance(result.exception, ConfigError)


def test_requires_server_token(monkeypatch):
    monkeypatch.delenv("BD_SERVER_TOKEN", raising=False)

    result = runner.invoke(app, ["serve"])

    assert result.exit_code != 0
    assert isinstance(result.exception, ConfigError)


def test_starts_uvicorn(monkeypatch):
    monkeypatch.setenv("BD_SERVER_TOKEN", "0123456789abcdef")
    calls: dict = {}

    def fake_run(instance, **kwargs):
        calls["app"] = instance
        calls.update(kwargs)

    monkeypatch.setattr(uvicorn, "run", fake_run)

    result = runner.invoke(app, ["serve", "--port", "9999"])

    assert result.exit_code == 0
    assert calls["host"] == "127.0.0.1"
    assert calls["port"] == 9999
    assert calls["app"].title == "Baidu Automation API"
