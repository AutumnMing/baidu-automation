"""分享管理接口封装测试."""

from __future__ import annotations

import json
from urllib.parse import parse_qs

import httpx
import pytest

from baidu_automation.adapters.baidu.auth import TokenAuth
from baidu_automation.adapters.baidu.transport import HttpTransport
from baidu_automation.api.share import ShareAPI
from baidu_automation.core.exceptions import APIError


def _make_api(handler) -> ShareAPI:
    client = httpx.Client(transport=httpx.MockTransport(handler))
    transport = HttpTransport(client=client, max_attempts=1)
    return ShareAPI(transport, TokenAuth("test-token"))


def test_create_share_sends_expected_form_and_parses_result() -> None:
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["method"] = request.url.params.get("method")
        captured["form"] = parse_qs(request.content.decode())
        return httpx.Response(
            200,
            json={
                "errno": 0,
                "request_id": 123,
                "shareid": 2184666582,
                "link": "https://pan.baidu.com/s/1abc",
                "shorturl": "https://pan.baidu.com/s/1abc",
                "ctime": 1796743814,
                "expiredType": 7,
                "premis": False,
            },
        )

    api = _make_api(handler)
    result = api.create([1001, 1002], period=7, pwd="ab12")

    assert captured["method"] == "set"
    form = captured["form"]
    assert isinstance(form, dict)
    assert json.loads(form["fid_list"][0]) == [1001, 1002]
    assert form["period"] == ["7"]
    assert form["pwd"] == ["ab12"]
    assert form["schannel"] == ["4"]
    assert result.share_id == 2184666582
    assert result.link == "https://pan.baidu.com/s/1abc"
    assert result.pwd == "ab12"
    assert result.expired_type == 7


def test_cancel_share_sends_shareid_list() -> None:
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["method"] = request.url.params.get("method")
        captured["form"] = parse_qs(request.content.decode())
        return httpx.Response(200, json={"errno": 0, "request_id": 456, "err_msg": ""})

    api = _make_api(handler)
    payload = api.cancel([111, 222])

    assert captured["method"] == "cancel"
    form = captured["form"]
    assert isinstance(form, dict)
    assert json.loads(form["shareid_list"][0]) == [111, 222]
    assert payload["errno"] == 0


def test_record_parses_page_and_records() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.params.get("method") == "record"
        assert request.url.params.get("page") == "2"
        assert request.url.params.get("num") == "10"
        return httpx.Response(
            200,
            json={
                "errno": 0,
                "count": 1,
                "nextpage": 0,
                "list": [
                    {
                        "shareId": 999,
                        "fsIds": [101],
                        "shortlink": "https://pan.baidu.com/s/1xyz",
                        "shorturl": "1xyz",
                        "passwd": "qwer",
                        "expiredType": 1,
                        "status": 0,
                        "ctime": 1700000000,
                        "typicalPath": "/apps/demo/a.txt",
                        "vCnt": 3,
                        "dCnt": 1,
                        "tCnt": 2,
                    }
                ],
            },
        )

    api = _make_api(handler)
    page = api.record(page=2, num=10)

    assert page.count == 1
    assert page.nextpage == 0
    assert len(page.records) == 1
    item = page.records[0]
    assert item.share_id == 999
    assert item.is_active is True
    assert item.passwd == "qwer"
    assert item.view_count == 3


def test_share_api_validation_and_error_handling() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"errno": 2, "show_msg": "参数错误"})

    api = _make_api(handler)
    with pytest.raises(ValueError):
        api.create([])
    with pytest.raises(ValueError):
        api.cancel([])
    with pytest.raises(ValueError):
        api.record(page=0)
    with pytest.raises(ValueError):
        api.record(num=0)
    with pytest.raises(APIError):
        api.create([123])


def test_verify_list_shared_and_transfer() -> None:
    calls: list[tuple[str, str, dict[str, str]]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append((request.method, request.url.path, dict(request.headers)))
        if request.url.path == "/share/verify":
            assert request.url.params.get("surl") == "abcXYZ"
            return httpx.Response(200, json={"errno": 0, "randsk": "rk%3D1"})
        if request.url.path == "/share/list":
            assert request.url.params.get("shorturl") == "abcXYZ"
            assert request.url.params.get("root") == "0"
            assert request.url.params.get("dir") == "/sub"
            assert request.headers.get("Cookie") == "BDCLND=rk%3D1"
            return httpx.Response(
                200,
                json={
                    "errno": 0,
                    "share_id": 555,
                    "uk": 666,
                    "title": "demo",
                    "expired_type": 7,
                    "list": [
                        {
                            "fs_id": "1001",
                            "path": "/sub/a.txt",
                            "server_filename": "a.txt",
                            "size": "42",
                            "isdir": "0",
                        }
                    ],
                },
            )
        if request.url.path == "/share/transfer":
            assert request.url.params.get("shareid") == "555"
            assert request.url.params.get("from") == "666"
            assert request.headers.get("Cookie") == "BDCLND=rk%3D1"
            form = parse_qs(request.content.decode())
            assert json.loads(form["fsidlist"][0]) == [1001]
            assert form["path"] == ["/apps/demo/share_saved"]
            return httpx.Response(
                200,
                json={
                    "errno": 0,
                    "extra": {
                        "list": [{"from": "/sub/a.txt", "to": "/apps/demo/share_saved/a.txt"}]
                    },
                },
            )
        raise AssertionError(f"unexpected path: {request.url.path}")

    api = _make_api(handler)
    randsk = api.verify("1abcXYZ", "ab12")
    assert randsk == "rk%3D1"

    browse = api.list_shared("1abcXYZ", randsk=randsk, dir_path="/sub")
    assert browse.share_id == 555
    assert browse.uk == 666
    assert browse.entries[0].fs_id == 1001

    transfer = api.transfer(
        555, 666, [1001], "/apps/demo/share_saved", randsk=randsk, surl="1abcXYZ"
    )
    assert transfer.dest_dir == "/apps/demo/share_saved"
    assert transfer.transferred_paths == ["/apps/demo/share_saved/a.txt"]
