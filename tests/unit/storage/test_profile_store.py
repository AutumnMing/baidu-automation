"""账户档元数据与生命周期测试."""

from __future__ import annotations

import pytest

from baidu_automation.core.exceptions import ConfigError
from baidu_automation.storage.profile_store import ProfileStore


def _store(tmp_path) -> ProfileStore:
    return ProfileStore(tmp_path)


def test_bind_and_load(tmp_path):
    store = _store(tmp_path)

    meta = store.bind("work", uk=892640217, baidu_name="测测", app_name="autobp")

    assert meta.uk == 892640217
    loaded = store.load("work")
    assert loaded is not None
    assert loaded.alias == "work"
    assert loaded.baidu_name == "测测"
    assert loaded.app_name == "autobp"
    assert loaded.is_bound is True


def test_bind_rejects_other_account(tmp_path):
    store = _store(tmp_path)
    store.bind("work", uk=1, baidu_name="A")

    with pytest.raises(ConfigError):
        store.bind("work", uk=2, baidu_name="B")


def test_bind_force_rebinds(tmp_path):
    store = _store(tmp_path)
    store.bind("work", uk=1, baidu_name="A")

    meta = store.bind("work", uk=2, baidu_name="B", force=True)

    assert meta.uk == 2
    assert meta.baidu_name == "B"


def test_bind_same_account_updates_metadata(tmp_path):
    store = _store(tmp_path)
    store.bind("work", uk=1, baidu_name="旧名")

    meta = store.bind("work", uk=1, baidu_name="新名")

    assert meta.baidu_name == "新名"
    assert meta.created_at == store.load("work").created_at  # type: ignore[union-attr]


def test_alias_follows_directory_name(tmp_path):
    store = _store(tmp_path)
    store.bind("work", uk=1)
    path = store.profile_dir("work") / "profile.toml"
    path.write_text('alias = "hacked"\nuk = 1\n', encoding="utf-8")

    loaded = store.load("work")

    assert loaded is not None
    assert loaded.alias == "work"


def test_corrupt_profile_is_treated_as_unbound(tmp_path):
    store = _store(tmp_path)
    store.profile_dir("work").mkdir(parents=True)
    (store.profile_dir("work") / "profile.toml").write_text("not = [toml", encoding="utf-8")

    assert store.load("work") is None


def test_list_includes_profile_without_metadata(tmp_path):
    store = _store(tmp_path)
    store.bind("work", uk=1)
    store.profile_dir("personal").mkdir(parents=True)
    (store.profile_dir("personal") / "tasks.db").write_bytes(b"db")

    aliases = [meta.alias for meta in store.list()]

    assert aliases == ["personal", "work"]


def test_list_ignores_log_only_directory(tmp_path):
    store = _store(tmp_path)
    (store.profile_dir("work") / "logs").mkdir(parents=True)

    assert store.list() == []
    assert store.is_account("work") is False


def test_rename_moves_directory_and_active_pointer(tmp_path):
    store = _store(tmp_path)
    store.bind("work", uk=1)
    store.set_active("work")

    store.rename("work", "job")

    assert not store.exists("work")
    assert store.exists("job")
    assert store.load("job").alias == "job"  # type: ignore[union-attr]
    assert store.active() == "job"


def test_rename_rejects_existing_target(tmp_path):
    store = _store(tmp_path)
    store.bind("work", uk=1)
    store.bind("job", uk=2)

    with pytest.raises(ConfigError):
        store.rename("work", "job")


def test_remove_keeps_data_by_default(tmp_path):
    store = _store(tmp_path)
    store.bind("work", uk=1)
    (store.profile_dir("work") / "token.dat").write_bytes(b"token")
    (store.profile_dir("work") / "tasks.db").write_bytes(b"db")

    store.remove("work")

    assert not (store.profile_dir("work") / "token.dat").exists()
    assert not (store.profile_dir("work") / "profile.toml").exists()
    assert (store.profile_dir("work") / "tasks.db").exists()
    assert store.exists("work")


def test_remove_purge_deletes_directory(tmp_path):
    store = _store(tmp_path)
    store.bind("work", uk=1)

    store.remove("work", purge=True)

    assert not store.exists("work")


def test_remove_resets_active_pointer(tmp_path):
    store = _store(tmp_path)
    store.bind("work", uk=1)
    store.set_active("work")

    store.remove("work")

    assert store.active() is None


def test_bind_rejects_duplicate_uk_across_aliases(tmp_path):
    store = _store(tmp_path)
    store.bind("default", uk=892640217, baidu_name="主号")

    with pytest.raises(ConfigError) as excinfo:
        store.bind("work", uk=892640217, baidu_name="主号")

    assert "default" in str(excinfo.value)


def test_bind_force_allows_duplicate_uk_across_aliases(tmp_path):
    store = _store(tmp_path)
    store.bind("default", uk=892640217, baidu_name="主号")

    meta = store.bind("work", uk=892640217, baidu_name="主号", force=True)

    assert meta.uk == 892640217
    assert [m.alias for m in store.find_by_uk(892640217)] == ["default", "work"]


def test_remove_missing_account_raises(tmp_path):
    with pytest.raises(ConfigError):
        _store(tmp_path).remove("missing")


@pytest.mark.parametrize("filename", ["credentials.dat", "config.toml"])
def test_is_account_and_list_recognize_credentials_or_config_only(tmp_path, filename: str):
    """仅包含 credentials.dat 或 config.toml 的目录也应被识别为账户."""
    store = _store(tmp_path)
    profile_dir = store.profile_dir("work")
    profile_dir.mkdir(parents=True)
    (profile_dir / filename).write_bytes(b"data")

    assert store.is_account("work") is True
    assert [meta.alias for meta in store.list()] == ["work"]


def test_remove_default_preserves_credentials_and_config(tmp_path):
    """默认注销应保留 credentials.dat 与 config.toml, 仅删除 token.dat 与 profile.toml."""
    store = _store(tmp_path)
    store.bind("work", uk=1)
    profile_dir = store.profile_dir("work")
    (profile_dir / "token.dat").write_bytes(b"token")
    (profile_dir / "credentials.dat").write_bytes(b"creds")
    (profile_dir / "config.toml").write_text('app_key = "ak"\n', encoding="utf-8")

    store.remove("work", purge=False)

    assert not (profile_dir / "token.dat").exists()
    assert not (profile_dir / "profile.toml").exists()
    assert (profile_dir / "credentials.dat").exists()
    assert (profile_dir / "config.toml").exists()


def test_remove_purge_deletes_credentials_and_config(tmp_path):
    """purge=True 时应连同 credentials.dat 与 config.toml 一起删除."""
    store = _store(tmp_path)
    store.bind("work", uk=1)
    profile_dir = store.profile_dir("work")
    (profile_dir / "credentials.dat").write_bytes(b"creds")
    (profile_dir / "config.toml").write_text('app_key = "ak"\n', encoding="utf-8")

    store.remove("work", purge=True)

    assert not profile_dir.exists()
    assert not (profile_dir / "credentials.dat").exists()
    assert not (profile_dir / "config.toml").exists()
