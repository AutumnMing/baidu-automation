"""配置加载与凭据保护测试."""

from __future__ import annotations

import pytest

from baidu_automation.core.config import (
    Settings,
    get_settings,
    normalize_account,
    read_active_profile,
    reset_settings,
    resolve_account,
)
from baidu_automation.core.exceptions import ConfigError


def test_defaults_loaded_from_toml():
    settings = Settings()
    assert settings.log_level == "INFO"
    assert settings.request_timeout == 30.0
    assert settings.retry_attempts == 3
    assert settings.allow_arbitrary_path is True


def test_env_overrides_toml(monkeypatch):
    monkeypatch.setenv("BD_LOG_LEVEL", "DEBUG")
    monkeypatch.setenv("BD_ALLOW_ARBITRARY_PATH", "false")
    settings = Settings()
    assert settings.log_level == "DEBUG"
    assert settings.allow_arbitrary_path is False


def test_app_dir_follows_app_name(monkeypatch):
    monkeypatch.setenv("BD_APP_NAME", "autobp")
    assert Settings().app_dir == "/apps/autobp"


def test_app_dir_none_without_app_name():
    assert Settings().app_dir is None


def test_secrets_are_masked(monkeypatch):
    monkeypatch.setenv("BD_APP_KEY", "ak-123456")
    monkeypatch.setenv("BD_APP_SECRET", "sk-654321")
    settings = Settings()

    assert "ak-123456" not in repr(settings)
    assert "sk-654321" not in repr(settings)
    public = settings.to_public_dict()
    assert public["app_key"] == "***"
    assert public["app_secret"] == "***"


def test_require_credentials_raises_when_missing():
    with pytest.raises(ConfigError) as excinfo:
        Settings().require_credentials()
    assert excinfo.value.exit_code == 2


def test_require_credentials_returns_plain_values(monkeypatch):
    monkeypatch.setenv("BD_APP_KEY", "ak-123456")
    monkeypatch.setenv("BD_APP_SECRET", "sk-654321")
    key, secret = Settings().require_credentials()
    assert (key, secret) == ("ak-123456", "sk-654321")


def test_get_settings_is_cached():
    first = get_settings()
    assert first is get_settings()
    reset_settings()
    assert get_settings() is not first


def test_assert_path_allowed_rejects_outside_app_dir():
    settings = Settings(app_name="demo", allow_arbitrary_path=False)
    with pytest.raises(ConfigError) as excinfo:
        settings.assert_path_allowed("/other/a.txt")
    assert "/apps/demo" in str(excinfo.value)


def test_assert_path_allowed_accepts_app_dir_and_children():
    settings = Settings(app_name="demo", allow_arbitrary_path=False)
    settings.assert_path_allowed("/apps/demo")
    settings.assert_path_allowed("/apps/demo/sub/a.txt")


def test_assert_path_allowed_skips_when_arbitrary_enabled():
    settings = Settings(app_name="demo", allow_arbitrary_path=True)
    settings.assert_path_allowed("/anywhere/a.txt")


def test_assert_path_allowed_requires_absolute():
    with pytest.raises(ConfigError):
        Settings(app_name="demo").assert_path_allowed("relative/a.txt")


def test_public_dict_includes_max_concurrency():
    assert Settings().to_public_dict()["max_concurrency"] == 4


def test_normalize_account_accepts_valid_aliases():
    assert normalize_account(None) == "default"
    assert normalize_account("") == "default"
    assert normalize_account("  Work  ") == "work"
    assert normalize_account("team_01-a") == "team_01-a"


@pytest.mark.parametrize("alias", ["../escape", "-x", "with space", "中文", "a" * 33, "a/b"])
def test_normalize_account_rejects_invalid_aliases(alias):
    with pytest.raises(ConfigError):
        normalize_account(alias)


def test_profile_dir_follows_account(tmp_path):
    settings = Settings(user_config_dir=tmp_path, account="work")
    assert settings.profile_name == "work"
    assert settings.profile_dir == tmp_path / "profiles" / "work"


def test_with_account_returns_copy(tmp_path):
    settings = Settings(user_config_dir=tmp_path, account="default")
    other = settings.with_account("Work")
    assert settings.account == "default"
    assert other.account == "work"
    assert settings.profile_dir != other.profile_dir


def test_resolve_account_priority(tmp_path):
    settings = Settings(user_config_dir=tmp_path, account="envacct")
    assert resolve_account("cli", settings) == "cli"
    assert resolve_account(None, settings) == "envacct"

    (tmp_path / "active_profile").write_text("active\n", encoding="utf-8")
    no_env = Settings(user_config_dir=tmp_path)
    assert resolve_account(None, no_env) == "active"

    empty = Settings(user_config_dir=tmp_path / "empty")
    assert resolve_account(None, empty) == "default"


def test_read_active_profile_ignores_invalid_content(tmp_path):
    (tmp_path / "active_profile").write_text("../bad\n", encoding="utf-8")
    assert read_active_profile(tmp_path) is None


def test_public_dict_includes_account(tmp_path):
    settings = Settings(user_config_dir=tmp_path, account="work")
    public = settings.to_public_dict()
    assert public["account"] == "work"
    assert public["profile_dir"] == str(tmp_path / "profiles" / "work")
