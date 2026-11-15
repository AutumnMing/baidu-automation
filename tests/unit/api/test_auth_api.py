"""OAuth 接口封装测试."""

from __future__ import annotations

import httpx
import pytest

from baidu_automation.adapters.baidu.transport import HttpTransport
from baidu_automation.api.auth import OAuthAPI
from baidu_automation.core.exceptions import AuthenticationError

DEVICE_PAYLOAD = {
    "device_code": "984c2459ec41415c9f5b0137a017fc49",
    "user_code": "8drp69hk",
    "verification_url": "https://openapi.baidu.com/device",
    "qrcode_url": "https://openapi.baidu.com/device/qrcode/x/8drp69hk",
    "expires_in": 300,
    "interval": 5,
}

TOKEN_PAYLOAD = {
    "access_token": "126.aaaa.bbbb",
    "refresh_token": "127.cccc.dddd",
    "expires_in": 2592000,
    "scope": "basic netdisk",
}


def make_api(handler, seen: dict | None = None) -> OAuthAPI:
    def wrapped(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.update(request.url.params)
        return handler(request)

    client = httpx.Client(
        transport=httpx.MockTransport(wrapped),
        headers={"User-Agent": "pan.baidu.com"},
    )
    return OAuthAPI(HttpTransport(client=client, max_attempts=1, backoff=0.0))


def test_request_device_code_parses_response():
    seen: dict[str, str] = {}
    api = make_api(lambda request: httpx.Response(200, json=DEVICE_PAYLOAD), seen)
    device = api.request_device_code("ak-1")
    assert device.user_code == "8drp69hk"
    assert device.expires_in == 300
    assert seen["response_type"] == "device_code"
    assert seen["scope"] == "basic,netdisk"


def test_request_device_code_without_device_code_raises():
    api = make_api(lambda request: httpx.Response(200, json={"error": "invalid_client"}))
    with pytest.raises(AuthenticationError):
        api.request_device_code("bad")


def test_poll_pending_returns_none():
    # 实测: 用户未授权时返回 HTTP 400 + authorization_pending
    api = make_api(
        lambda request: httpx.Response(
            400,
            json={
                "error": "authorization_pending",
                "error_description": "User has not yet completed the authorization",
            },
        )
    )
    assert api.poll_device_token(client_id="ak", client_secret="sk", device_code="dc") is None


def test_poll_slow_down_returns_none():
    api = make_api(lambda request: httpx.Response(400, json={"error": "slow_down"}))
    assert api.poll_device_token(client_id="ak", client_secret="sk", device_code="dc") is None


def test_poll_success_returns_token():
    seen: dict[str, str] = {}
    api = make_api(lambda request: httpx.Response(200, json=TOKEN_PAYLOAD), seen)
    token = api.poll_device_token(client_id="ak", client_secret="sk", device_code="dc")
    assert token is not None
    assert token.access_token == "126.aaaa.bbbb"
    assert seen["grant_type"] == "device_token"
    assert seen["code"] == "dc"


def test_poll_fatal_error_raises():
    api = make_api(
        lambda request: httpx.Response(
            200, json={"error": "invalid_grant", "error_description": "bad code"}
        )
    )
    with pytest.raises(AuthenticationError):
        api.poll_device_token(client_id="ak", client_secret="sk", device_code="dc")


def test_exchange_code_success():
    seen: dict[str, str] = {}
    api = make_api(lambda request: httpx.Response(200, json=TOKEN_PAYLOAD), seen)
    token = api.exchange_code(client_id="ak", client_secret="sk", code="c0de")
    assert token.refresh_token == "127.cccc.dddd"
    assert seen["grant_type"] == "authorization_code"
    assert seen["redirect_uri"] == "oob"


def test_exchange_code_failure_raises():
    api = make_api(lambda request: httpx.Response(200, json={"error": "invalid_grant"}))
    with pytest.raises(AuthenticationError):
        api.exchange_code(client_id="ak", client_secret="sk", code="bad")


def test_refresh_success():
    seen: dict[str, str] = {}
    api = make_api(lambda request: httpx.Response(200, json=TOKEN_PAYLOAD), seen)
    token = api.refresh(client_id="ak", client_secret="sk", refresh_token="rt-1")
    assert token.access_token == "126.aaaa.bbbb"
    assert seen["grant_type"] == "refresh_token"
    assert seen["refresh_token"] == "rt-1"


def test_refresh_failure_raises():
    api = make_api(lambda request: httpx.Response(200, json={"error": "invalid_grant"}))
    with pytest.raises(AuthenticationError):
        api.refresh(client_id="ak", client_secret="sk", refresh_token="old")
