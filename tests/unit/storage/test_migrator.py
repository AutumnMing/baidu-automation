"""旧数据目录迁移测试."""

from __future__ import annotations

from baidu_automation.core.config import Settings
from baidu_automation.storage.migrator import MIGRATION_MARKER, StorageMigrator


def _settings(tmp_path) -> Settings:
    return Settings(user_config_dir=tmp_path)


def test_migrate_moves_legacy_files(tmp_path):
    settings = _settings(tmp_path)
    (tmp_path / "token.dat").write_bytes(b"token")
    (tmp_path / "tasks.db").write_bytes(b"db")
    (tmp_path / "tasks.db-wal").write_bytes(b"wal")

    moved = StorageMigrator.migrate(settings)

    target = tmp_path / "profiles" / "default"
    assert len(moved) == 3
    assert (target / "token.dat").read_bytes() == b"token"
    assert (target / "tasks.db").read_bytes() == b"db"
    assert (target / "tasks.db-wal").read_bytes() == b"wal"
    assert not (tmp_path / "token.dat").exists()
    assert (tmp_path / MIGRATION_MARKER).exists()


def test_migrate_is_idempotent(tmp_path):
    settings = _settings(tmp_path)
    (tmp_path / "token.dat").write_bytes(b"token")

    StorageMigrator.migrate(settings)

    assert StorageMigrator.migrate(settings) == []


def test_migrate_without_legacy_files_writes_no_marker(tmp_path):
    settings = _settings(tmp_path)

    assert StorageMigrator.migrate(settings) == []
    assert not (tmp_path / MIGRATION_MARKER).exists()


def test_migrate_does_not_overwrite_existing_target(tmp_path):
    settings = _settings(tmp_path)
    (tmp_path / "token.dat").write_bytes(b"legacy")
    target = tmp_path / "profiles" / "default" / "token.dat"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"current")

    assert StorageMigrator.migrate(settings) == []

    assert target.read_bytes() == b"current"
    assert (tmp_path / "token.dat").read_bytes() == b"legacy"
    assert not (tmp_path / MIGRATION_MARKER).exists()
