"""account 命令组测试."""

from __future__ import annotations

import json
import time

from typer.testing import CliRunner

from baidu_automation.cli.app import app
from baidu_automation.storage.profile_store import ProfileStore
from baidu_automation.storage.token_store import TokenData, TokenStore

runner = CliRunner()


def _setup(tmp_path, monkeypatch) -> ProfileStore:
    monkeypatch.setenv("BD_USER_CONFIG_DIR", str(tmp_path))
    store = ProfileStore(tmp_path)
    store.bind("work", uk=892640217, baidu_name="工作号")
    store.bind("personal", uk=123456789, baidu_name="个人号")
    TokenStore(store.profile_dir("work") / "token.dat").save(
        TokenData(access_token="a", refresh_token="r", expires_at=int(time.time()) + 10 * 86400)
    )
    return store


def test_list_shows_accounts_and_token_state(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)

    result = runner.invoke(app, ["account", "list"])

    assert result.exit_code == 0
    assert "work" in result.output
    assert "personal" in result.output
    assert "892640217" in result.output
    assert "未登录" in result.output
    assert "已登录" in result.output


def test_list_json(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)

    result = runner.invoke(app, ["account", "list", "--json"])

    assert result.exit_code == 0
    rows = json.loads(result.output)
    assert {row["alias"] for row in rows} == {"work", "personal"}
    assert next(row for row in rows if row["alias"] == "work")["token"].startswith("已登录")


def test_list_empty(tmp_path, monkeypatch):
    monkeypatch.setenv("BD_USER_CONFIG_DIR", str(tmp_path))

    result = runner.invoke(app, ["account", "list"])

    assert result.exit_code == 0
    assert "还没有账户" in result.output


def test_use_sets_active_account(tmp_path, monkeypatch):
    store = _setup(tmp_path, monkeypatch)

    result = runner.invoke(app, ["account", "use", "work"])

    assert result.exit_code == 0
    assert store.active() == "work"
    assert "work" in result.output


def test_use_missing_account_fails(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)

    result = runner.invoke(app, ["account", "use", "missing"])

    assert result.exit_code != 0


def test_current_follows_option(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)

    result = runner.invoke(app, ["--account", "work", "account", "current"])

    assert result.exit_code == 0
    assert "work" in result.output
    assert str(tmp_path / "profiles" / "work") in result.output


def test_rename_updates_directory(tmp_path, monkeypatch):
    store = _setup(tmp_path, monkeypatch)

    result = runner.invoke(app, ["account", "rename", "work", "job"])

    assert result.exit_code == 0
    assert not store.exists("work")
    assert store.exists("job")


def test_rename_current_account(tmp_path, monkeypatch):
    store = _setup(tmp_path, monkeypatch)

    result = runner.invoke(app, ["--account", "work", "account", "rename", "work", "job"])

    assert result.exit_code == 0
    assert store.exists("job")


def test_remove_current_account(tmp_path, monkeypatch):
    store = _setup(tmp_path, monkeypatch)

    result = runner.invoke(
        app, ["--account", "work", "account", "remove", "work", "--purge", "--yes"]
    )

    assert result.exit_code == 0
    assert not store.exists("work")


def test_remove_deletes_account(tmp_path, monkeypatch):
    store = _setup(tmp_path, monkeypatch)

    result = runner.invoke(app, ["account", "remove", "work", "--yes"])

    assert result.exit_code == 0
    assert not (store.profile_dir("work") / "token.dat").exists()
    assert (store.profile_dir("work") / "profile.toml").exists() is False


def test_remove_requires_confirmation(tmp_path, monkeypatch):
    store = _setup(tmp_path, monkeypatch)

    result = runner.invoke(app, ["account", "remove", "work"], input="n\n")

    assert result.exit_code != 0
    assert store.exists("work")


def test_remove_purge(tmp_path, monkeypatch):
    store = _setup(tmp_path, monkeypatch)

    result = runner.invoke(app, ["account", "remove", "work", "--purge", "--yes"])

    assert result.exit_code == 0
    assert not store.exists("work")
