"""user 命令组测试."""

from __future__ import annotations

import json

from typer.testing import CliRunner

from baidu_automation.adapters.baidu.models import Quota, UserInfo
from baidu_automation.cli.app import app

runner = CliRunner()


class FakeUserService:
    def __init__(self, client) -> None:
        pass

    def info(self) -> UserInfo:
        return UserInfo(baidu_name="测测", netdisk_name="netdisk", uk=892640217, vip_type=2)

    def quota(self) -> Quota:
        return Quota(total=1024**4, used=512 * 1024**3, free=512 * 1024**3)


class FakeClient:
    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False


def _patch(monkeypatch) -> None:
    monkeypatch.setattr("baidu_automation.cli.user.build_client", lambda settings: FakeClient())
    monkeypatch.setattr("baidu_automation.cli.user.UserService", FakeUserService)


def test_info_prints_account(monkeypatch):
    _patch(monkeypatch)
    result = runner.invoke(app, ["user", "info"])
    assert result.exit_code == 0
    assert "测测" in result.output
    assert "892640217" in result.output


def test_info_json(monkeypatch):
    _patch(monkeypatch)
    result = runner.invoke(app, ["user", "info", "--json"])
    assert result.exit_code == 0
    payload = json.loads(result.output)
    assert payload["uk"] == 892640217


def test_quota_prints_sizes(monkeypatch):
    _patch(monkeypatch)
    result = runner.invoke(app, ["user", "quota"])
    assert result.exit_code == 0
    assert "1.0TB" in result.output
    assert "50.0%" in result.output


def test_quota_json_includes_percent(monkeypatch):
    _patch(monkeypatch)
    result = runner.invoke(app, ["user", "quota", "--json"])
    payload = json.loads(result.output)
    assert payload["used_percent"] == 50.0
