"""用户接口封装测试."""

from __future__ import annotations

import httpx
import pytest

from baidu_automation.adapters.baidu.auth import TokenAuth
from baidu_automation.adapters.baidu.transport import HttpTransport
from baidu_automation.api.user import UserAPI
from baidu_automation.core.exceptions import AuthenticationError

UINFO = {
    "errno": 0,
    "errmsg": "succ",
    "baidu_name": "HelpLineage5w",
    "netdisk_name": "netdiskuser",
    "avatar_url": "https://example.com/a.jpg",
    "vip_type": 2,
    "uk": 2125833979,
    "request_id": "674030589892501935",
}

QUOTA = {"errno": 0, "total": 2205465706496, "used": 686653888910, "free": 1518811817586}


def make_api(handler, token: str | None = "tok") -> UserAPI:
    client = httpx.Client(
        transport=httpx.MockTransport(handler),
        headers={"User-Agent": "pan.baidu.com"},
    )
    return UserAPI(HttpTransport(client=client, backoff=0.0), TokenAuth(token))


def test_uinfo_maps_fields():
    api = make_api(lambda request: httpx.Response(200, json=UINFO))
    info = api.uinfo()
    assert info.baidu_name == "HelpLineage5w"
    assert info.uk == 2125833979
    assert info.is_svip is True


def test_uinfo_sends_method_and_token():
    seen: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(request.url.params)
        return httpx.Response(200, json=UINFO)

    make_api(handler).uinfo()
    assert seen["method"] == "uinfo"
    assert seen["access_token"] == "tok"
    assert seen["vip_version"] == "v2"


def test_quota_computes_ratio():
    api = make_api(lambda request: httpx.Response(200, json=QUOTA))
    quota = api.quota()
    assert quota.total == 2205465706496
    assert 0.3 < quota.used_ratio < 0.32


def test_missing_token_raises_before_request():
    api = make_api(lambda request: httpx.Response(200, json=UINFO), token=None)
    with pytest.raises(AuthenticationError):
        api.uinfo()
