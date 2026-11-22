"""SDK 门面测试: 三种构造方式与生命周期."""

from __future__ import annotations

import pytest

from baidu_automation import Baidu, Settings


class FakeClient:
    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or Settings()
        self.closed = False

    @property
    def is_authenticated(self) -> bool:
        return True

    def close(self) -> None:
        self.closed = True


class FakeTasks:
    pass


def _patch(monkeypatch, seen: dict) -> FakeClient:
    client = FakeClient()

    def fake_build_client(settings, *, verify=None):
        client.settings = settings
        seen["account"] = settings.profile_name
        seen["verify"] = verify
        seen["app_name"] = settings.app_name
        return client

    monkeypatch.setattr("baidu_automation.sdk.build_client", fake_build_client)
    monkeypatch.setattr("baidu_automation.sdk.build_tasks", lambda settings: FakeTasks())
    return client


def test_from_account_passes_alias_and_verify(monkeypatch):
    seen: dict = {}
    client = _patch(monkeypatch, seen)

    bd = Baidu.from_account("work", verify=False)

    assert seen == {"account": "work", "verify": False, "app_name": None}
    assert bd.settings.profile_name == "work"
    bd.close()
    assert client.closed


def test_from_settings_uses_given_settings(monkeypatch):
    seen: dict = {}
    _patch(monkeypatch, seen)
    settings = Settings(account="job")

    Baidu.from_settings(settings)

    assert seen["account"] == "job"
    assert seen["verify"] is True


def test_from_token_does_not_read_token_store(monkeypatch):
    created: list[tuple] = []

    class TokenClient(FakeClient):
        def __init__(self, settings, *, access_token):
            super().__init__(settings)
            created.append((settings.app_name, access_token))

    monkeypatch.setattr("baidu_automation.sdk.BaiduClient", TokenClient)
    monkeypatch.setattr("baidu_automation.sdk.build_tasks", lambda settings: FakeTasks())
    monkeypatch.setattr(
        "baidu_automation.sdk.build_client",
        lambda *args, **kwargs: pytest.fail("不应读取本地令牌"),
    )

    bd = Baidu.from_token("tok-123", app_name="demo")

    assert created == [("demo", "tok-123")]
    assert bd.settings.app_name == "demo"
    assert bd.settings.allow_arbitrary_path is False


def test_from_token_overrides_existing_settings(monkeypatch):
    created: list[tuple] = []

    class TokenClient(FakeClient):
        def __init__(self, settings, *, access_token):
            super().__init__(settings)
            created.append((settings.app_name, settings.app_id, settings.allow_arbitrary_path))

    monkeypatch.setattr("baidu_automation.sdk.BaiduClient", TokenClient)
    monkeypatch.setattr("baidu_automation.sdk.build_tasks", lambda settings: FakeTasks())

    Baidu.from_token(
        "tok-456",
        settings=Settings(app_name="old", app_id="1", allow_arbitrary_path=True),
        app_name="new",
        app_id="2",
        allow_arbitrary_path=False,
    )

    assert created == [("new", "2", False)]


def test_context_manager_closes(monkeypatch):
    seen: dict = {}
    client = _patch(monkeypatch, seen)

    with Baidu.from_account("work"):
        pass

    assert client.closed


def test_build_tasks_failure_closes_client(monkeypatch):
    seen: dict = {}
    client = _patch(monkeypatch, seen)
    monkeypatch.setattr(
        "baidu_automation.sdk.build_tasks",
        lambda settings: (_ for _ in ()).throw(RuntimeError("db down")),
    )

    with pytest.raises(RuntimeError):
        Baidu.from_account("work")

    assert client.closed
