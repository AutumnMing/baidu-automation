"""认证服务测试: 登录、刷新与状态."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

import pytest

from baidu_automation.adapters.baidu.models import DeviceCodeResponse, TokenResponse
from baidu_automation.core.config import Settings
from baidu_automation.core.exceptions import AuthenticationError, ConfigError
from baidu_automation.services.auth_service import AuthService
from baidu_automation.storage.token_store import TokenData, TokenStore

if TYPE_CHECKING:
    from baidu_automation.api.auth import OAuthAPI

DEVICE = DeviceCodeResponse(
    device_code="dc-1",
    user_code="8drp69hk",
    verification_url="https://openapi.baidu.com/device",
    expires_in=10,
    interval=5,
)

NEW_TOKEN = TokenResponse(
    access_token="126.new",
    refresh_token="127.new",
    expires_in=2592000,
    scope="basic netdisk",
)


class StubOAuth:
    """可编排返回值的 OAuth 替身."""

    def __init__(
        self,
        *,
        device: DeviceCodeResponse | None = None,
        poll_results: list[TokenResponse | None] | None = None,
        code_token: TokenResponse | None = None,
        refresh_token: TokenResponse | None = None,
        refresh_error: Exception | None = None,
    ) -> None:
        self.device = device or DEVICE
        self.poll_results = list(poll_results or [])
        self.code_token = code_token
        self.refresh_token_value = refresh_token
        self.refresh_error = refresh_error
        self.refresh_calls = 0

    def request_device_code(self, client_id, scope="basic,netdisk"):
        return self.device

    def poll_device_token(self, **kwargs):
        return self.poll_results.pop(0) if self.poll_results else None

    def exchange_code(self, **kwargs):
        assert self.code_token is not None
        return self.code_token

    def refresh(self, **kwargs):
        self.refresh_calls += 1
        if self.refresh_error is not None:
            raise self.refresh_error
        assert self.refresh_token_value is not None
        return self.refresh_token_value


def make_service(
    tmp_path, oauth, *, now: float = 1_000_000.0, settings: Settings | None = None
) -> AuthService:
    settings = settings or Settings()
    store = TokenStore(tmp_path / "token.dat")
    return AuthService(
        settings,
        store=store,
        oauth=oauth,
        sleep=lambda seconds: None,
        clock=lambda: now,
    )


@pytest.fixture(autouse=True)
def _credentials(monkeypatch):
    monkeypatch.setenv("BD_APP_KEY", "ak")
    monkeypatch.setenv("BD_APP_SECRET", "sk")


def test_login_device_polls_until_token(tmp_path):
    oauth = StubOAuth(poll_results=[None, NEW_TOKEN])
    service = make_service(tmp_path, oauth)

    data = service.login_device()

    assert data.access_token == "126.new"
    stored = service.store.load()
    assert stored is not None
    assert stored.refresh_token == "127.new"


def test_login_device_expires(tmp_path):
    oauth = StubOAuth(poll_results=[None, None])
    service = make_service(tmp_path, oauth)

    with pytest.raises(AuthenticationError):
        service.login_device()
    assert service.store.exists() is False


def test_login_device_reports_device_code(tmp_path):
    seen: list[DeviceCodeResponse] = []
    service = make_service(tmp_path, StubOAuth(poll_results=[NEW_TOKEN]))

    service.login_device(seen.append)

    assert len(seen) == 1
    assert seen[0].user_code == "8drp69hk"


def test_login_code_persists_token(tmp_path):
    service = make_service(tmp_path, StubOAuth(code_token=NEW_TOKEN))
    data = service.login_code("c0de")
    assert data.access_token == "126.new"
    assert service.store.load() is not None


def test_ensure_valid_without_token_raises(tmp_path):
    service = make_service(tmp_path, StubOAuth())
    with pytest.raises(AuthenticationError):
        service.ensure_valid()


def test_ensure_valid_keeps_fresh_token(tmp_path):
    oauth = StubOAuth(refresh_token=NEW_TOKEN)
    service = make_service(tmp_path, oauth)
    service.store.save(
        TokenData(access_token="126.old", refresh_token="127.old", expires_at=2_000_000)
    )

    data = service.ensure_valid()

    assert data.access_token == "126.old"
    assert oauth.refresh_calls == 0


def test_ensure_valid_refreshes_when_near_expiry(tmp_path):
    oauth = StubOAuth(refresh_token=NEW_TOKEN)
    service = make_service(tmp_path, oauth)
    service.store.save(
        TokenData(access_token="126.old", refresh_token="127.old", expires_at=1_000_100)
    )

    data = service.ensure_valid()

    assert data.access_token == "126.new"
    assert oauth.refresh_calls == 1
    stored = service.store.load()
    assert stored is not None
    assert stored.refresh_token == "127.new"


def test_refresh_reuses_token_written_by_other_process(tmp_path):
    oauth = StubOAuth(refresh_token=NEW_TOKEN)
    service = make_service(tmp_path, oauth)
    previous = TokenData(access_token="126.old", refresh_token="127.old", expires_at=1_000_100)
    service.store.save(
        TokenData(access_token="126.fresh", refresh_token="127.fresh", expires_at=2_000_000)
    )

    data = service.refresh(previous=previous)

    assert data.access_token == "126.fresh"
    assert oauth.refresh_calls == 0


def test_refresh_failure_keeps_token_written_by_other_process(tmp_path):
    oauth = StubOAuth(refresh_error=AuthenticationError("invalid_grant"))
    service = make_service(tmp_path, oauth)
    service.store.save(
        TokenData(access_token="126.old", refresh_token="127.old", expires_at=1_000_100)
    )
    original_refresh = oauth.refresh

    def refresh_after_other_process(**kwargs):
        service.store.save(
            TokenData(access_token="126.newer", refresh_token="127.newer", expires_at=2_000_000)
        )
        return original_refresh(**kwargs)

    oauth.refresh = refresh_after_other_process  # type: ignore[method-assign]

    with pytest.raises(AuthenticationError):
        service.refresh()

    stored = service.store.load()
    assert stored is not None
    assert stored.access_token == "126.newer"


def test_refresh_failure_clears_store(tmp_path):
    oauth = StubOAuth(refresh_error=AuthenticationError("invalid_grant"))
    service = make_service(tmp_path, oauth)
    service.store.save(
        TokenData(access_token="126.old", refresh_token="127.old", expires_at=1_000_100)
    )

    with pytest.raises(AuthenticationError):
        service.ensure_valid()

    assert service.store.exists() is False


def test_refresh_without_refresh_token_clears_and_raises(tmp_path):
    service = make_service(tmp_path, StubOAuth())
    service.store.save(TokenData(access_token="126.old", refresh_token=""))

    with pytest.raises(AuthenticationError):
        service.refresh()
    assert service.store.exists() is False


def test_status_and_logout(tmp_path):
    service = make_service(tmp_path, StubOAuth())

    assert service.status().logged_in is False

    service.store.save(
        TokenData(access_token="a", refresh_token="r", scope="basic netdisk", expires_at=2_000_000)
    )
    state = service.status()
    assert state.logged_in is True
    assert state.expired is False
    assert state.scope == "basic netdisk"

    service.logout()
    assert service.status().logged_in is False


def test_login_device_requires_credentials(tmp_path, monkeypatch):
    monkeypatch.delenv("BD_APP_KEY", raising=False)
    monkeypatch.delenv("BD_APP_SECRET", raising=False)
    service = make_service(tmp_path, StubOAuth(poll_results=[NEW_TOKEN]))

    with pytest.raises(ConfigError):
        service.login_device()


def test_auto_refresh_disabled_keeps_valid_token(tmp_path):
    oauth = StubOAuth(refresh_token=NEW_TOKEN)
    service = make_service(
        tmp_path,
        oauth,
        settings=Settings(auto_refresh=False),
    )
    service.store.save(
        TokenData(access_token="126.old", refresh_token="127.old", expires_at=2_000_000)
    )

    data = service.ensure_valid()

    assert data.access_token == "126.old"
    assert oauth.refresh_calls == 0


def test_auto_refresh_disabled_near_expiry_does_not_refresh(tmp_path):
    oauth = StubOAuth(refresh_token=NEW_TOKEN)
    service = make_service(tmp_path, oauth, settings=Settings(auto_refresh=False))
    service.store.save(
        TokenData(access_token="126.old", refresh_token="127.old", expires_at=1_000_100)
    )

    data = service.ensure_valid()

    assert data.access_token == "126.old"
    assert oauth.refresh_calls == 0
    assert service.store.exists() is True


def test_auto_refresh_disabled_expired_token_raises(tmp_path):
    oauth = StubOAuth(refresh_token=NEW_TOKEN)
    service = make_service(tmp_path, oauth, settings=Settings(auto_refresh=False))
    service.store.save(
        TokenData(access_token="126.old", refresh_token="127.old", expires_at=999_000)
    )

    with pytest.raises(AuthenticationError) as excinfo:
        service.ensure_valid()

    assert "不自动刷新" in str(excinfo.value)
    assert oauth.refresh_calls == 0


def test_bind_identity_clears_token_on_conflict(tmp_path):
    from baidu_automation.storage.profile_store import ProfileStore

    settings = Settings(user_config_dir=tmp_path, account="work")
    ProfileStore(tmp_path).bind("default", uk=892640217, baidu_name="主号")
    service = AuthService(settings, oauth=cast("OAuthAPI", StubOAuth()))
    service.store.save(TokenData(access_token="126.x", refresh_token="127.y"))

    with pytest.raises(ConfigError):
        service.bind_identity(uk=892640217, baidu_name="主号", clear_on_conflict=True)

    assert service.store.exists() is False
