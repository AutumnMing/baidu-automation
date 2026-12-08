"""传输层: 响应解析、重试与错误分类测试."""

from __future__ import annotations

import httpx
import pytest
from loguru import logger

from baidu_automation.adapters.baidu.transport import HttpTransport, parse_payload
from baidu_automation.core.exceptions import (
    APIError,
    AuthenticationError,
    HTTPError,
    NetworkError,
)

TOKEN = "126.ee2ca5592d5289e2885eeba126bc98ff.YHmyFbqEz_EUyG0EnsTXREp9VqDJmyIDpxeA1zw.EzfneA"


def make_transport(handler, *, max_attempts: int = 3) -> HttpTransport:
    client = httpx.Client(
        transport=httpx.MockTransport(handler),
        headers={"User-Agent": "pan.baidu.com"},
    )
    return HttpTransport(client=client, max_attempts=max_attempts, backoff=0.0)


# ---------------------------------------------------------------- 响应解析


def test_parse_success_envelope():
    payload = {"errno": 0, "errmsg": "succ", "request_id": "1"}
    assert parse_payload(payload) == payload


def test_parse_business_error_raises_api_error():
    with pytest.raises(APIError) as excinfo:
        parse_payload({"errno": -9, "request_id": "42"})
    err = excinfo.value
    assert err.errno == -9
    assert err.request_id == "42"
    assert "不存在" in str(err)


def test_parse_error_code_envelope():
    with pytest.raises(APIError) as excinfo:
        parse_payload({"error_code": 31066, "error_msg": "file does not exist"})
    assert excinfo.value.errno == 31066


def test_parse_oauth_error_raises_auth_error():
    with pytest.raises(AuthenticationError):
        parse_payload({"error": "invalid_client", "error_description": "unknown client"})


def test_parse_without_envelope_is_success():
    """实测 meta 与单步上传成功时不返回 errno."""
    payload = {"list": [{"fs_id": 1}], "request_id": "9"}
    assert parse_payload(payload) == payload


def test_parse_non_dict_payload():
    with pytest.raises(APIError):
        parse_payload(["not", "an", "object"])


# ---------------------------------------------------------------- 请求与重试


def test_get_json_returns_parsed_payload():
    transport = make_transport(lambda request: httpx.Response(200, json={"errno": 0, "uk": 1}))
    assert transport.get_json("https://pan.baidu.com/x")["uk"] == 1


def test_retry_then_success():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url)
        if len(calls) == 1:
            return httpx.Response(503, text="busy")
        return httpx.Response(200, json={"errno": 0})

    transport = make_transport(handler, max_attempts=3)
    assert transport.get_json("https://pan.baidu.com/x")["errno"] == 0
    assert len(calls) == 2


def test_retry_exhausted_raises_http_error():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url)
        return httpx.Response(500, text="boom")

    transport = make_transport(handler, max_attempts=3)
    with pytest.raises(HTTPError) as excinfo:
        transport.get_json("https://pan.baidu.com/x")
    assert excinfo.value.status_code == 500
    assert len(calls) == 3


def test_4xx_not_retried():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url)
        return httpx.Response(403, text="forbidden")

    transport = make_transport(handler)
    with pytest.raises(HTTPError) as excinfo:
        transport.get_json("https://pan.baidu.com/x")
    assert excinfo.value.status_code == 403
    assert len(calls) == 1


def test_4xx_returned_when_not_raising():
    """OAuth 轮询用 HTTP 400 表示"尚未授权", 需要原样拿到响应."""
    transport = make_transport(
        lambda request: httpx.Response(400, json={"error": "authorization_pending"})
    )
    response = transport.request(
        "GET", "https://openapi.baidu.com/oauth/2.0/token", raise_for_status=False
    )
    assert response.status_code == 400


def test_5xx_still_raises_when_not_raising():
    transport = make_transport(lambda request: httpx.Response(500, text="boom"), max_attempts=1)
    with pytest.raises(HTTPError):
        transport.request("GET", "https://x", raise_for_status=False)


def test_timeout_raises_network_error():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.TimeoutException("timed out")

    transport = make_transport(handler, max_attempts=2)
    with pytest.raises(NetworkError):
        transport.get_json("https://pan.baidu.com/x")


def test_non_json_body_raises_api_error():
    transport = make_transport(lambda request: httpx.Response(200, text="<html>nope</html>"))
    with pytest.raises(APIError):
        transport.get_json("https://pan.baidu.com/x")


def test_access_token_not_in_logs():
    captured: list[str] = []
    sink_id = logger.add(lambda message: captured.append(message), level="DEBUG")
    try:
        transport = make_transport(lambda request: httpx.Response(200, json={"errno": 0}))
        transport.get_json(
            "https://pan.baidu.com/rest/2.0/xpan/nas",
            params={"method": "uinfo", "access_token": TOKEN},
        )
    finally:
        logger.remove(sink_id)

    joined = "".join(captured)
    assert TOKEN not in joined
    assert "access_token" in joined


def test_rate_limit_errno_retries_then_succeeds():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.method)
        if len(calls) == 1:
            return httpx.Response(200, json={"errno": 20012, "errmsg": "rate limited"})
        return httpx.Response(200, json={"errno": 0, "ok": True})

    transport = make_transport(handler, max_attempts=3)
    assert transport.get_json("https://pan.baidu.com/x")["ok"] is True
    assert len(calls) == 2


def test_rate_limit_errno_exhausted_raises_api_error():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.method)
        return httpx.Response(200, json={"errno": 31034, "errmsg": "freq limited"})

    transport = make_transport(handler, max_attempts=3)
    with pytest.raises(APIError) as excinfo:
        transport.post_json("https://pan.baidu.com/x", data={"a": "1"})
    assert excinfo.value.errno == 31034
    assert len(calls) == 3


def test_non_rate_limit_errno_not_retried():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.method)
        return httpx.Response(200, json={"errno": -9})

    transport = make_transport(handler, max_attempts=3)
    with pytest.raises(APIError) as excinfo:
        transport.get_json("https://pan.baidu.com/x")
    assert excinfo.value.errno == -9
    assert len(calls) == 1
