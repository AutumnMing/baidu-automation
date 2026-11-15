"""BaiduClient 组装测试."""

from __future__ import annotations

import httpx

from baidu_automation.adapters.baidu.client import BaiduClient
from baidu_automation.adapters.baidu.transport import HttpTransport
from baidu_automation.core.config import Settings


def make_client(token: str | None, handler) -> BaiduClient:
    transport = HttpTransport(
        client=httpx.Client(transport=httpx.MockTransport(handler)),
        backoff=0.0,
    )
    return BaiduClient(Settings(), access_token=token, transport=transport)


def test_client_exposes_user_and_files():
    client = make_client("tok", lambda request: httpx.Response(200, json={"errno": 0}))
    assert client.user is not None
    assert client.files is not None
    assert client.is_authenticated is True


def test_client_without_token_is_unauthenticated():
    client = make_client(None, lambda request: httpx.Response(200, json={"errno": 0}))
    assert client.is_authenticated is False


def test_set_token_switches_state():
    client = make_client(None, lambda request: httpx.Response(200, json={"errno": 0}))
    client.set_token("new-token")
    assert client.is_authenticated is True


def test_repr_hides_token():
    client = make_client("super-secret-token", lambda request: httpx.Response(200, json={}))
    assert "super-secret-token" not in repr(client)
    assert "已认证" in repr(client)


def test_external_transport_is_not_closed():
    """外部注入的 httpx.Client 由调用方管理, 关闭客户端时不应连带关闭."""
    client = make_client("tok", lambda request: httpx.Response(200, json={"errno": 0}))
    with client as opened:
        assert opened is client
    assert client.transport._client.is_closed is False


def test_transport_closes_own_client():
    transport = HttpTransport()
    transport.close()
    assert transport._client.is_closed is True
