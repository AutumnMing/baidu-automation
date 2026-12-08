"""account 命令组测试."""

from __future__ import annotations

import json
import time

from typer.testing import CliRunner

from baidu_automation.cli.app import app
from baidu_automation.storage.credential_store import AppCredentials, CredentialStore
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


def test_set_app_saves_credentials_and_updates_list_json(tmp_path, monkeypatch):
    store = _setup(tmp_path, monkeypatch)

    result = runner.invoke(
        app,
        [
            "account",
            "set-app",
            "work",
            "--app-key",
            "ak1",
            "--app-secret",
            "sk1",
            "--app-name",
            "app1",
            "--app-id",
            "id1",
        ],
    )

    assert result.exit_code == 0
    cred_store = CredentialStore.for_profile(store.profile_dir("work"))
    assert cred_store.exists()
    loaded = cred_store.load()
    assert loaded == AppCredentials(
        app_key="ak1",
        app_secret="sk1",
        app_id="id1",
        app_name="app1",
    )

    listed = runner.invoke(app, ["account", "list", "--json"])
    assert listed.exit_code == 0
    rows = json.loads(listed.output)
    work = next(row for row in rows if row["alias"] == "work")
    assert work["app_name"] == "app1"
    assert work["credential_source"] == "profile"


def test_set_app_prompts_for_secret_when_omitted(tmp_path, monkeypatch):
    store = _setup(tmp_path, monkeypatch)

    result = runner.invoke(
        app,
        ["account", "set-app", "personal", "--app-key", "ak2"],
        input="secret_from_prompt\n",
    )

    assert result.exit_code == 0
    assert "AppSecret" in result.output
    loaded = CredentialStore.for_profile(store.profile_dir("personal")).load()
    assert loaded is not None
    assert loaded.app_key == "ak2"
    assert loaded.app_secret == "secret_from_prompt"


def test_set_app_key_change_clears_token_and_same_key_preserves(tmp_path, monkeypatch):
    store = _setup(tmp_path, monkeypatch)
    token_store = TokenStore(store.profile_dir("work") / "token.dat")
    assert token_store.exists()

    # 首次设置不同的 app_key, 应清除旧令牌并提示重新登录
    changed = runner.invoke(
        app,
        ["account", "set-app", "work", "--app-key", "ak1", "--app-secret", "sk1"],
    )
    assert changed.exit_code == 0
    assert not token_store.exists()
    assert "重新登录" in changed.output

    # 恢复令牌后使用相同的 app_key 更新 secret, 应保留令牌
    token_store.save(
        TokenData(access_token="a2", refresh_token="r2", expires_at=int(time.time()) + 3600)
    )
    same = runner.invoke(
        app,
        ["account", "set-app", "work", "--app-key", "ak1", "--app-secret", "sk2"],
    )
    assert same.exit_code == 0
    assert token_store.exists()
    assert "重新登录" not in same.output


def test_clear_app_removes_credentials_and_token_idempotently(tmp_path, monkeypatch):
    store = _setup(tmp_path, monkeypatch)
    profile_dir = store.profile_dir("work")
    cred_store = CredentialStore.for_profile(profile_dir)
    token_store = TokenStore(profile_dir / "token.dat")

    cred_store.save(AppCredentials(app_key="ak1", app_secret="sk1", app_name="app1"))
    assert cred_store.exists()
    assert token_store.exists()

    cleared = runner.invoke(app, ["account", "clear-app", "work"])
    assert cleared.exit_code == 0
    assert not cred_store.exists()
    assert not token_store.exists()

    # 再次执行应幂等成功
    again = runner.invoke(app, ["account", "clear-app", "work"])
    assert again.exit_code == 0
    assert "未配置专属应用凭据" in again.output


def test_use_interactive_selects_by_index(tmp_path, monkeypatch):
    store = _setup(tmp_path, monkeypatch)
    # _setup creates "personal" and "work" (sorted alphabetically: personal=1, work=2)
    result = runner.invoke(app, ["account", "use", "--interactive"], input="2\n")

    assert result.exit_code == 0, result.output
    assert store.active() == "work"
    assert "默认账户已切换为 work" in result.output


def test_usage_outputs_all_accounts_json_and_text(tmp_path, monkeypatch):
    from baidu_automation.adapters.baidu.models import Quota
    from baidu_automation.core.exceptions import AuthenticationError

    _setup(tmp_path, monkeypatch)

    class _FakeUser:
        def __init__(self, alias: str) -> None:
            self._alias = alias

        def quota(self) -> Quota:
            if self._alias == "personal":
                raise AuthenticationError("未登录")
            return Quota(total=1000, used=250, free=750, expire=False)

    class _FakeClient:
        def __init__(self, alias: str) -> None:
            self.user = _FakeUser(alias)

        def __enter__(self):
            return self

        def __exit__(self, *exc_info):
            return False

    monkeypatch.setattr(
        "baidu_automation.cli.account.build_client",
        lambda settings, verify=False: _FakeClient(settings.account or "default"),
    )

    # partial failure -> prints partial results and exits non-zero
    res_json = runner.invoke(app, ["account", "usage", "--json"])
    assert res_json.exit_code == 1
    rows = json.loads(res_json.output)
    by_alias = {row["alias"]: row for row in rows}
    assert by_alias["work"]["used"] == 250
    assert by_alias["work"]["error"] is None
    assert "未登录" in by_alias["personal"]["error"]

    res_text = runner.invoke(app, ["account", "usage"])
    assert res_text.exit_code == 1
    assert "work" in res_text.output
    assert "查询失败" in res_text.output
