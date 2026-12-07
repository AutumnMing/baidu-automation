"""配置加载与凭据保护测试."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from baidu_automation.core.config import (
    Settings,
    get_settings,
    normalize_account,
    read_active_profile,
    reset_settings,
    resolve_account,
)
from baidu_automation.core.exceptions import ConfigError
from baidu_automation.storage.credential_store import AppCredentials, CredentialStore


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


def test_compress_defaults():
    settings = Settings()
    assert settings.sevenzip_path is None
    assert settings.compress_format == "7z"
    assert settings.compress_level == 5
    assert settings.compress_volume_size is None


def test_compress_env_overrides(monkeypatch):
    monkeypatch.setenv("BD_COMPRESS_FORMAT", "ZIP")
    monkeypatch.setenv("BD_COMPRESS_LEVEL", "9")
    monkeypatch.setenv("BD_COMPRESS_VOLUME_SIZE", "500M")
    settings = Settings()
    assert settings.compress_format == "zip"
    assert settings.compress_level == 9
    assert settings.compress_volume_size == "500m"


def test_blank_compress_values_mean_unset(monkeypatch):
    monkeypatch.setenv("BD_SEVENZIP_PATH", "")
    monkeypatch.setenv("BD_COMPRESS_VOLUME_SIZE", "")
    settings = Settings()
    assert settings.sevenzip_path is None
    assert settings.compress_volume_size is None


@pytest.mark.parametrize("value", ["rar", "tar", ""])
def test_compress_format_rejects_invalid(monkeypatch, value):
    monkeypatch.setenv("BD_COMPRESS_FORMAT", value)
    with pytest.raises(ValidationError):
        Settings()


@pytest.mark.parametrize("value", ["-1", "10"])
def test_compress_level_rejects_out_of_range(monkeypatch, value):
    monkeypatch.setenv("BD_COMPRESS_LEVEL", value)
    with pytest.raises(ValidationError):
        Settings()


@pytest.mark.parametrize("value", ["500mb", "abc", "1.5g"])
def test_compress_volume_size_rejects_invalid(monkeypatch, value):
    monkeypatch.setenv("BD_COMPRESS_VOLUME_SIZE", value)
    with pytest.raises(ValidationError):
        Settings()


def test_public_dict_includes_compress_settings():
    public = Settings().to_public_dict()
    assert public["sevenzip_path"] is None
    assert public["compress_format"] == "7z"
    assert public["compress_level"] == 5
    assert public["compress_volume_size"] is None


def test_profile_credentials_override_dotenv_and_set_source(tmp_path):
    """profiles/<alias>/credentials.dat 覆盖 .env 凭据, 且 credential_source 为 profile."""
    (tmp_path / ".env").write_text(
        "\n".join(
            [
                "BD_APP_KEY=env-ak",
                "BD_APP_SECRET=env-sk",
                "BD_APP_ID=10001",
                "BD_APP_NAME=env-app",
            ]
        ),
        encoding="utf-8",
    )
    user_dir = tmp_path / "user-config"
    CredentialStore.for_profile(user_dir / "profiles" / "work").save(
        AppCredentials(
            app_key="prof-ak",
            app_secret="prof-sk",
            app_id="20002",
            app_name="work-app",
        )
    )

    base = Settings(user_config_dir=user_dir)
    assert base.credential_source == "dotenv"
    assert base.require_credentials() == ("env-ak", "env-sk")
    assert base.app_id == "10001"
    assert base.app_name == "env-app"

    work = base.with_account("work")
    assert work.credential_source == "profile"
    assert work.require_credentials() == ("prof-ak", "prof-sk")
    assert work.app_id == "20002"
    assert work.app_name == "work-app"


def test_profile_config_toml_overrides_non_secret_fields_and_ignores_unknown(tmp_path):
    """profiles/<alias>/config.toml 覆盖非敏感字段, 忽略未知键与敏感字段."""
    (tmp_path / ".env").write_text(
        "\n".join(
            [
                "BD_APP_KEY=dotenv-ak",
                "BD_APP_SECRET=dotenv-sk",
                "BD_APP_NAME=dotenv-app",
                "BD_ALLOW_ARBITRARY_PATH=true",
                "BD_MAX_CONCURRENCY=4",
            ]
        ),
        encoding="utf-8",
    )
    user_dir = tmp_path / "user-config"
    profile_dir = user_dir / "profiles" / "work"
    profile_dir.mkdir(parents=True)
    dl_root = tmp_path / "downloads"
    (profile_dir / "config.toml").write_text(
        "\n".join(
            [
                'app_name = "toml-app"',
                "allow_arbitrary_path = false",
                f'download_root = "{dl_root.as_posix()}"',
                "max_concurrency = 8",
                'app_key = "should-be-ignored"',
                'app_secret = "should-be-ignored"',
                'unknown_field = "ignored"',
            ]
        ),
        encoding="utf-8",
    )

    work = Settings(user_config_dir=user_dir).with_account("work")
    assert work.app_name == "toml-app"
    assert work.allow_arbitrary_path is False
    assert work.download_root == dl_root
    assert work.max_concurrency == 8
    assert work.require_credentials() == ("dotenv-ak", "dotenv-sk")
    assert work.credential_source == "dotenv"
    assert not hasattr(work, "unknown_field")


def test_env_vars_override_profile_credentials_and_config(monkeypatch, tmp_path):
    """OS 环境变量优先于 profiles/<alias>/credentials.dat 与 config.toml."""
    user_dir = tmp_path / "user-config"
    profile_dir = user_dir / "profiles" / "work"
    profile_dir.mkdir(parents=True)
    (profile_dir / "config.toml").write_text(
        'app_name = "toml-app"\nmax_concurrency = 6\n',
        encoding="utf-8",
    )
    CredentialStore.for_profile(profile_dir).save(
        AppCredentials(
            app_key="prof-ak",
            app_secret="prof-sk",
            app_id="20002",
            app_name="prof-app",
        )
    )

    monkeypatch.setenv("BD_APP_KEY", "os-ak")
    monkeypatch.setenv("BD_APP_SECRET", "os-sk")
    monkeypatch.setenv("BD_APP_NAME", "os-app")
    monkeypatch.setenv("BD_MAX_CONCURRENCY", "12")

    work = Settings(user_config_dir=user_dir).with_account("work")
    assert work.credential_source == "env"
    assert work.require_credentials() == ("os-ak", "os-sk")
    assert work.app_name == "os-app"
    assert work.max_concurrency == 12
    assert work.app_id == "20002"


def test_explicit_kwargs_override_profile_credentials(tmp_path):
    """显式构造参数优先于 profiles/<alias>/credentials.dat, 且 credential_source 为 explicit."""
    user_dir = tmp_path / "user-config"
    CredentialStore.for_profile(user_dir / "profiles" / "work").save(
        AppCredentials(
            app_key="prof-ak",
            app_secret="prof-sk",
            app_id="20002",
            app_name="prof-app",
        )
    )

    work = Settings(
        user_config_dir=user_dir,
        app_key="explicit-ak",
        app_secret="explicit-sk",
    ).with_account("work")
    assert work.credential_source == "explicit"
    assert work.require_credentials() == ("explicit-ak", "explicit-sk")
    assert work.app_id == "20002"
    assert work.app_name == "prof-app"


def test_switching_accounts_does_not_leak_profile_overrides(tmp_path):
    """切换账户时不会把上一个账户的覆盖配置泄漏到下一个账户."""
    user_dir = tmp_path / "user-config"
    profile_a = user_dir / "profiles" / "a"
    profile_a.mkdir(parents=True)
    (profile_a / "config.toml").write_text(
        'app_name = "app-a"\nallow_arbitrary_path = false\nmax_concurrency = 9\n',
        encoding="utf-8",
    )
    CredentialStore.for_profile(profile_a).save(
        AppCredentials(app_key="ak-a", app_secret="sk-a", app_id="111", app_name="app-a")
    )

    # 无 .env 时切换回无独立配置的账户 b 应回落到默认值与 none
    base_no_env = Settings(user_config_dir=user_dir)
    acct_a = base_no_env.with_account("a")
    assert acct_a.credential_source == "profile"
    assert acct_a.require_credentials() == ("ak-a", "sk-a")
    assert acct_a.app_name == "app-a"
    assert acct_a.allow_arbitrary_path is False
    assert acct_a.max_concurrency == 9

    acct_b = acct_a.with_account("b")
    assert acct_b.credential_source == "none"
    assert acct_b.is_configured is False
    assert acct_b.app_id is None
    assert acct_b.app_name is None
    assert acct_b.allow_arbitrary_path is True
    assert acct_b.max_concurrency == 4

    # 存在 .env 时切换回无独立配置的账户 b 应回落到 .env 值
    (tmp_path / ".env").write_text(
        "BD_APP_KEY=env-ak\nBD_APP_SECRET=env-sk\nBD_APP_NAME=env-app\n",
        encoding="utf-8",
    )
    base_with_env = Settings(user_config_dir=user_dir)
    acct_b_env = base_with_env.with_account("a").with_account("b")
    assert acct_b_env.credential_source == "dotenv"
    assert acct_b_env.require_credentials() == ("env-ak", "env-sk")
    assert acct_b_env.app_name == "env-app"
    assert acct_b_env.allow_arbitrary_path is True
    assert acct_b_env.max_concurrency == 4


def test_invalid_profile_config_toml_raises_config_error(tmp_path):
    """非法的 profiles/<alias>/config.toml 应抛出 ConfigError."""
    user_dir = tmp_path / "user-config"
    profile_dir = user_dir / "profiles" / "broken"
    profile_dir.mkdir(parents=True)
    (profile_dir / "config.toml").write_text("app_name = [unclosed\n", encoding="utf-8")

    base = Settings(user_config_dir=user_dir)
    with pytest.raises(ConfigError) as excinfo:
        base.with_account("broken")
    assert "读取账户配置文件失败" in str(excinfo.value)


def test_public_dict_masks_profile_credentials_and_shows_source(tmp_path):
    """to_public_dict() 应包含 credential_source 并脱敏来自 credentials.dat 的凭据."""
    user_dir = tmp_path / "user-config"
    CredentialStore.for_profile(user_dir / "profiles" / "work").save(
        AppCredentials(
            app_key="secret-ak-123",
            app_secret="secret-sk-456",
            app_id="30003",
            app_name="work-app",
        )
    )

    work = Settings(user_config_dir=user_dir).with_account("work")
    public = work.to_public_dict()
    assert public["credential_source"] == "profile"
    assert public["app_key"] == "***"
    assert public["app_secret"] == "***"
    assert public["app_id"] == "30003"
    assert public["app_name"] == "work-app"
    assert "secret-ak-123" not in repr(public)
    assert "secret-sk-456" not in repr(public)
