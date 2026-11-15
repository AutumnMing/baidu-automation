"""令牌持久化测试."""

from __future__ import annotations

import sys

import pytest

from baidu_automation.core.exceptions import StorageError
from baidu_automation.storage.token_store import (
    DPAPI_MAGIC,
    PLAIN_MAGIC,
    TokenData,
    TokenStore,
)

SAMPLE = TokenData(
    access_token="126.aaaa.bbbb",
    refresh_token="127.cccc.dddd",
    scope="basic netdisk",
    expires_at=1_800_000_000,
    obtained_at=1_700_000_000,
)


def make_store(tmp_path) -> TokenStore:
    return TokenStore(tmp_path / "sub" / "token.dat")


def test_save_creates_file_and_roundtrips(tmp_path):
    store = make_store(tmp_path)
    store.save(SAMPLE)
    assert store.exists()
    loaded = store.load()
    assert loaded is not None
    assert loaded.access_token == SAMPLE.access_token
    assert loaded.refresh_token == SAMPLE.refresh_token
    assert loaded.expires_at == SAMPLE.expires_at


def test_load_returns_none_when_missing(tmp_path):
    assert make_store(tmp_path).load() is None


def test_clear_removes_file(tmp_path):
    store = make_store(tmp_path)
    store.save(SAMPLE)
    store.clear()
    assert store.exists() is False
    store.clear()  # 幂等


def test_windows_uses_dpapi(tmp_path):
    if sys.platform != "win32":
        pytest.skip("仅 Windows 验证 DPAPI")
    store = make_store(tmp_path)
    store.save(SAMPLE)
    raw = store.path.read_bytes()
    assert raw.startswith(DPAPI_MAGIC)
    assert SAMPLE.access_token.encode() not in raw


def test_non_windows_uses_plain_magic(tmp_path):
    if sys.platform == "win32":
        pytest.skip("非 Windows 分支")
    store = make_store(tmp_path)
    store.save(SAMPLE)
    assert store.path.read_bytes().startswith(PLAIN_MAGIC)


def test_corrupted_file_raises_storage_error(tmp_path):
    store = make_store(tmp_path)
    store.path.parent.mkdir(parents=True, exist_ok=True)
    store.path.write_bytes(b"not-a-valid-token-file")
    with pytest.raises(StorageError):
        store.load()


def test_token_expiry_helpers():
    assert TokenData(access_token="a", expires_at=0).is_expired is False
    assert TokenData(access_token="a", expires_at=1).is_expired is True
    assert TokenData(access_token="a", expires_at=0).expires_in_seconds() == 0
