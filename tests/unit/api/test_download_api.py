"""下载相关接口封装测试: 两条路线与 Range."""

from __future__ import annotations

import httpx
import pytest

from baidu_automation.adapters.baidu.auth import TokenAuth
from baidu_automation.adapters.baidu.transport import HttpTransport
from baidu_automation.api.transfer import TransferAPI
from baidu_automation.core.exceptions import DownloadError


def make_api(handler) -> TransferAPI:
    client = httpx.Client(
        transport=httpx.MockTransport(handler),
        headers={"User-Agent": "pan.baidu.com"},
    )
    return TransferAPI(HttpTransport(client=client, backoff=0.0), TokenAuth("tok"))


def test_open_download_uses_method_download(tmp_path):
    seen: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(dict(request.url.params))
        seen["range"] = request.headers.get("range", "")
        return httpx.Response(200, content=b"hello", headers={"content-length": "5"})

    api = make_api(handler)
    with api.open_download("/apps/demo/a.txt", app_id="123", user_id=456, start=2) as stream:
        body = b"".join(stream.chunks)
        assert stream.total_size == 5

    assert body == b"hello"
    assert seen["method"] == "download"
    assert seen["app_id"] == "123"
    assert seen["user_id"] == "456"
    assert seen["range"] == "bytes=2-"


def test_open_download_supports_bounded_range():
    seen: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["range"] = request.headers.get("range", "")
        return httpx.Response(
            206,
            content=b"llo",
            headers={"content-range": "bytes 2-4/5", "content-length": "3"},
        )

    api = make_api(handler)
    with api.open_download("/apps/demo/a.txt", app_id="1", user_id=2, start=2, end=4) as stream:
        assert b"".join(stream.chunks) == b"llo"
        assert stream.range_start == 2
        assert stream.total_size == 5

    assert seen["range"] == "bytes=2-4"


def test_open_download_falls_back_to_dlink():
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if request.method == "POST":
            return httpx.Response(
                200,
                json={"errno": 0, "info": [{"dlink": "https://d.example/file/abc?x=1"}]},
            )
        return httpx.Response(200, content=b"data", headers={"content-length": "4"})

    api = make_api(handler)
    with api.open_download("/apps/demo/a.txt") as stream:
        body = b"".join(stream.chunks)

    assert body == b"data"
    assert calls[0].method == "POST"
    assert calls[0].url.params["method"] == "filemetas"
    assert calls[1].url.host == "d.example"
    assert calls[1].url.params["x"] == "1"
    assert calls[1].url.params["access_token"] == "tok"


def test_get_dlink_raises_without_link():
    api = make_api(lambda request: httpx.Response(200, json={"errno": 0, "info": [{}]}))
    with pytest.raises(DownloadError):
        api.get_dlink("/apps/demo/a.txt")


def test_content_range_total_is_parsed():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            206,
            content=b"xyz",
            headers={"content-range": "bytes 7-9/10", "content-length": "3"},
        )

    api = make_api(handler)
    with api.open_download("/apps/demo/a.txt", app_id="1", user_id=2, start=7) as stream:
        assert stream.status_code == 206
        assert stream.range_start == 7
        assert stream.total_size == 10
        b"".join(stream.chunks)


def test_json_error_body_is_flagged(tmp_path):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            content=b'{"errno": 31360}',
            headers={"content-type": "application/json"},
        )

    api = make_api(handler)
    with api.open_download("/apps/demo/a.txt", app_id="1", user_id=2) as stream:
        assert "json" in stream.content_type
        b"".join(stream.chunks)
