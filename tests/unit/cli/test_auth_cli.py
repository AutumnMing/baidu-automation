"""auth 命令组测试(不发起网络请求)."""

from __future__ import annotations

import time

from typer.testing import CliRunner

from baidu_automation.cli.app import app
from baidu_automation.cli.auth import build_authorize_url
from baidu_automation.storage.token_store import TokenData, TokenStore

runner = CliRunner()


def _token_path(tmp_path):
    """默认账户的令牌路径."""
    return tmp_path / "profiles" / "default" / "token.dat"


def _set_credentials(monkeypatch, tmp_path):
    monkeypatch.setenv("BD_USER_CONFIG_DIR", str(tmp_path))
    monkeypatch.setenv("BD_APP_KEY", "ak-123456")
    monkeypatch.setenv("BD_APP_SECRET", "sk-654321")


def test_status_without_credentials(tmp_path, monkeypatch):
    monkeypatch.setenv("BD_USER_CONFIG_DIR", str(tmp_path))
    result = runner.invoke(app, ["auth", "status"])
    assert result.exit_code == 2
    assert "凭据未配置" in result.output


def test_status_not_logged_in(tmp_path, monkeypatch):
    _set_credentials(monkeypatch, tmp_path)
    result = runner.invoke(app, ["auth", "status"])
    assert result.exit_code == 1
    assert "未登录" in result.output


def test_status_logged_in(tmp_path, monkeypatch):
    _set_credentials(monkeypatch, tmp_path)
    TokenStore(_token_path(tmp_path)).save(
        TokenData(
            access_token="a",
            refresh_token="r",
            scope="basic netdisk",
            expires_at=int(time.time()) + 10 * 86400 + 3600,
        )
    )
    result = runner.invoke(app, ["auth", "status"])
    assert result.exit_code == 0
    assert "已登录" in result.output
    assert "basic netdisk" in result.output
    assert "10 天" in result.output


def test_logout_removes_token_file(tmp_path, monkeypatch):
    _set_credentials(monkeypatch, tmp_path)
    store = TokenStore(_token_path(tmp_path))
    store.save(TokenData(access_token="a", refresh_token="r"))
    assert store.exists() is True

    result = runner.invoke(app, ["auth", "logout"])
    assert result.exit_code == 0
    assert store.exists() is False


def test_account_option_isolates_tokens(tmp_path, monkeypatch):
    _set_credentials(monkeypatch, tmp_path)
    work_token = tmp_path / "profiles" / "work" / "token.dat"
    personal_token = tmp_path / "profiles" / "personal" / "token.dat"
    for path in (work_token, personal_token):
        TokenStore(path).save(
            TokenData(
                access_token="a",
                refresh_token="r",
                expires_at=int(time.time()) + 86400,
            )
        )

    result = runner.invoke(app, ["--account", "work", "auth", "logout"])

    assert result.exit_code == 0
    assert "work" in result.output
    assert not work_token.exists()
    assert personal_token.exists()


def test_invalid_account_alias_is_rejected(tmp_path, monkeypatch):
    _set_credentials(monkeypatch, tmp_path)
    result = runner.invoke(app, ["--account", "../escape", "auth", "status"])
    assert result.exit_code != 0


def test_authorize_url_forces_login_by_default():
    url = build_authorize_url("ak-1")
    assert "response_type=code" in url
    assert "redirect_uri=oob" in url
    assert "scope=basic,netdisk" in url
    assert "force_login=1" in url


def test_authorize_url_can_disable_force_login():
    url = build_authorize_url("ak-1", force_login=False)
    assert "force_login=1" not in url


def test_commands_are_registered():
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    for group in ("auth", "user", "files", "config"):
        assert group in result.output
