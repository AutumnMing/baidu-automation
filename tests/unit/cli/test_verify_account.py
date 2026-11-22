"""账户归属校验测试."""

from __future__ import annotations

import pytest

from baidu_automation import runtime
from baidu_automation.adapters.baidu.models import UserInfo
from baidu_automation.core.config import Settings
from baidu_automation.core.exceptions import AuthenticationError
from baidu_automation.storage.profile_store import ProfileStore


class FakeClient:
    """校验函数只把 client 透传给 UserService, 这里不需要真实能力."""


class FakeUserService:
    def __init__(self, uk: int) -> None:
        self._uk = uk

    def info(self) -> UserInfo:
        return UserInfo(uk=self._uk)


def _settings(tmp_path, alias: str = "work") -> Settings:
    return Settings(user_config_dir=tmp_path, account=alias)


def test_skips_when_profile_unbound(tmp_path, monkeypatch):
    monkeypatch.setattr(runtime, "UserService", lambda client: FakeUserService(999))

    runtime._verify_account(FakeClient(), _settings(tmp_path))  # type: ignore[arg-type]


def test_accepts_matching_account(tmp_path, monkeypatch):
    ProfileStore(tmp_path).bind("work", uk=111)
    monkeypatch.setattr(runtime, "UserService", lambda client: FakeUserService(111))

    runtime._verify_account(FakeClient(), _settings(tmp_path))  # type: ignore[arg-type]


def test_rejects_mismatched_account(tmp_path, monkeypatch):
    ProfileStore(tmp_path).bind("work", uk=111)
    monkeypatch.setattr(runtime, "UserService", lambda client: FakeUserService(222))

    with pytest.raises(AuthenticationError) as excinfo:
        runtime._verify_account(FakeClient(), _settings(tmp_path))  # type: ignore[arg-type]

    assert "不一致" in str(excinfo.value)
