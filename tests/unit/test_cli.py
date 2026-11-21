"""CLI 入口冒烟测试."""

from __future__ import annotations

from typer.testing import CliRunner

from baidu_automation import __version__
from baidu_automation.cli.app import app
from baidu_automation.storage.token_store import TokenData, TokenStore

runner = CliRunner()


def test_help_lists_groups():
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    assert "config" in result.output


def test_version_command():
    result = runner.invoke(app, ["version"])
    assert result.exit_code == 0
    assert __version__ in result.output


def test_version_option():
    result = runner.invoke(app, ["--version"])
    assert result.exit_code == 0
    assert __version__ in result.output


def test_config_show_masks_secrets(monkeypatch):
    monkeypatch.setenv("BD_APP_KEY", "ak-123456")
    monkeypatch.setenv("BD_APP_SECRET", "sk-654321")
    result = runner.invoke(app, ["config", "show"])
    assert result.exit_code == 0
    assert "ak-123456" not in result.output
    assert "sk-654321" not in result.output
    assert "***" in result.output


def test_config_check_without_credentials():
    result = runner.invoke(app, ["config", "check"])
    assert result.exit_code == 2
    assert "凭据缺失" in result.output


def test_config_check_with_credentials(monkeypatch):
    monkeypatch.setenv("BD_APP_KEY", "ak-123456")
    monkeypatch.setenv("BD_APP_SECRET", "sk-654321")
    monkeypatch.setenv("BD_APP_NAME", "autobp")
    result = runner.invoke(app, ["config", "check"])
    assert result.exit_code == 0
    assert "凭据已配置" in result.output
    assert "/apps/autobp" in result.output


def test_legacy_token_migrates_on_startup(tmp_path, monkeypatch):
    monkeypatch.setenv("BD_USER_CONFIG_DIR", str(tmp_path))
    TokenStore(tmp_path / "token.dat").save(TokenData(access_token="a", refresh_token="r"))

    result = runner.invoke(app, ["config", "show"])

    assert result.exit_code == 0
    assert (tmp_path / "profiles" / "default" / "token.dat").exists()
    assert not (tmp_path / "token.dat").exists()


def test_active_profile_selects_account(tmp_path, monkeypatch):
    monkeypatch.setenv("BD_USER_CONFIG_DIR", str(tmp_path))
    (tmp_path / "active_profile").write_text("work\n", encoding="utf-8")

    result = runner.invoke(app, ["config", "show"])

    assert result.exit_code == 0
    assert "work" in result.output
    assert str(tmp_path / "profiles" / "work") in result.output


def test_cli_account_overrides_env(tmp_path, monkeypatch):
    monkeypatch.setenv("BD_USER_CONFIG_DIR", str(tmp_path))
    monkeypatch.setenv("BD_ACCOUNT", "envacct")

    result = runner.invoke(app, ["--account", "cli", "config", "show"])

    assert result.exit_code == 0
    assert "= cli" in result.output


def test_log_file_is_created_per_account(tmp_path, monkeypatch):
    monkeypatch.setenv("BD_USER_CONFIG_DIR", str(tmp_path))

    result = runner.invoke(app, ["--account", "work", "config", "show"])

    assert result.exit_code == 0
    assert (tmp_path / "logs" / "work" / "bd.log").exists()
