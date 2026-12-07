"""账户级开放平台应用凭据持久化测试."""

from __future__ import annotations

import sys

import pytest

from baidu_automation.core.exceptions import StorageError
from baidu_automation.storage._crypto import DPAPI_MAGIC, PLAIN_MAGIC
from baidu_automation.storage.credential_store import (
    CREDENTIALS_FILE,
    AppCredentials,
    CredentialStore,
)

SAMPLE_FULL = AppCredentials(
    app_key="ak_123456",
    app_secret="sec_abcdef",
    app_id="10086",
    app_name="autobp",
)

SAMPLE_MINIMAL = AppCredentials(
    app_key="ak_only",
    app_secret="sec_only",
)


def make_store(tmp_path) -> CredentialStore:
    return CredentialStore(tmp_path / "sub" / CREDENTIALS_FILE)


@pytest.mark.parametrize("sample", [SAMPLE_FULL, SAMPLE_MINIMAL], ids=["with_app_meta", "minimal"])
def test_save_creates_file_and_roundtrips(tmp_path, sample: AppCredentials):
    """保存与读取往返, 覆盖含与不含 app_id/app_name 的场景."""
    store = make_store(tmp_path)
    store.save(sample)
    assert store.exists()

    loaded = store.load()
    assert loaded is not None
    assert loaded.app_key == sample.app_key
    assert loaded.app_secret == sample.app_secret
    assert loaded.app_id == sample.app_id
    assert loaded.app_name == sample.app_name


def test_load_returns_none_when_missing(tmp_path):
    """凭据文件不存在时返回 None."""
    assert make_store(tmp_path).load() is None


def test_clear_removes_file(tmp_path):
    """清除操作删除文件且幂等."""
    store = make_store(tmp_path)
    store.save(SAMPLE_FULL)
    store.clear()
    assert store.exists() is False
    store.clear()  # 幂等


def test_windows_uses_dpapi(tmp_path):
    """Windows 下使用 DPAPI 加密且不泄露明文密钥."""
    if sys.platform != "win32":
        pytest.skip("仅 Windows 验证 DPAPI")
    store = make_store(tmp_path)
    store.save(SAMPLE_FULL)
    raw = store.path.read_bytes()
    assert raw.startswith(DPAPI_MAGIC)
    assert SAMPLE_FULL.app_secret.encode() not in raw


def test_non_windows_uses_plain_magic(tmp_path):
    """非 Windows 平台降级为带 PLAIN_MAGIC 头的存储格式."""
    if sys.platform == "win32":
        pytest.skip("非 Windows 分支")
    store = make_store(tmp_path)
    store.save(SAMPLE_FULL)
    assert store.path.read_bytes().startswith(PLAIN_MAGIC)


def test_corrupted_file_raises_storage_error(tmp_path):
    """损坏的凭据文件应抛出 StorageError."""
    store = make_store(tmp_path)
    store.path.parent.mkdir(parents=True, exist_ok=True)
    store.path.write_bytes(b"not-a-valid-credential-file")
    with pytest.raises(StorageError):
        store.load()


def test_incomplete_fields_raises_storage_error(tmp_path):
    """缺少必填字段时应抛出 StorageError."""
    store = make_store(tmp_path)
    store.path.parent.mkdir(parents=True, exist_ok=True)
    store.path.write_bytes(PLAIN_MAGIC + b'{"app_key": "only-key"}')
    with pytest.raises(StorageError):
        store.load()


def test_for_profile_resolves_credentials_path(tmp_path):
    """for_profile 应将路径解析到 profile_dir/credentials.dat."""
    profile_dir = tmp_path / "profiles" / "work"
    store = CredentialStore.for_profile(profile_dir)
    assert store.path == profile_dir / CREDENTIALS_FILE
