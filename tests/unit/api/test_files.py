"""文件查询接口封装测试."""

from __future__ import annotations

import httpx
import pytest

from baidu_automation.adapters.baidu.auth import TokenAuth
from baidu_automation.adapters.baidu.transport import HttpTransport
from baidu_automation.api.files import FilesAPI
from baidu_automation.core.exceptions import APIError

LIST_PAYLOAD = {
    "errno": 0,
    "guid_info": "",
    "request_id": 123,
    "list": [
        {
            "fs_id": 123456789012345,
            "path": "/apps/autobp/docs",
            "server_filename": "docs",
            "size": 0,
            "isdir": 1,
            "category": 6,
            "server_ctime": 1596078019,
            "server_mtime": 1596078019,
        },
        {
            "fs_id": 123456789012346,
            "path": "/apps/autobp/a.txt",
            "server_filename": "a.txt",
            "size": 1024,
            "isdir": 0,
            "category": 4,
            "md5": "d41d8cd98f00b204e9800998ecf8427e",
        },
    ],
}

META_PAYLOAD = {
    # 实测: meta 成功响应没有 errno
    "request_id": "474618446568887789",
    "list": [
        {
            "fs_id": 809283205237884,
            "path": "/apps/autobp/a.txt",
            "server_filename": "a.txt",
            "size": 256,
            "isdir": 0,
            "md5": "557e09ac0t4448b32f687ffd9468374c",
            "block_list": ["84ef855c545d4ccb1dc3faa32e4b3a9a"],
        }
    ],
}


def make_api(handler) -> FilesAPI:
    client = httpx.Client(
        transport=httpx.MockTransport(handler),
        headers={"User-Agent": "pan.baidu.com"},
    )
    return FilesAPI(HttpTransport(client=client, backoff=0.0), TokenAuth("tok"))


def test_list_dir_returns_entries():
    api = make_api(lambda request: httpx.Response(200, json=LIST_PAYLOAD))
    entries = api.list_dir("/apps/autobp")
    assert len(entries) == 2
    assert entries[0].is_dir is True
    assert entries[1].server_filename == "a.txt"
    assert entries[1].size == 1024


def test_list_dir_passes_paging_params():
    seen: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(request.url.params)
        return httpx.Response(200, json=LIST_PAYLOAD)

    make_api(handler).list_dir("/apps/autobp", start=20, limit=50)
    assert seen["dir"] == "/apps/autobp"
    assert seen["start"] == "20"
    assert seen["limit"] == "50"


def test_meta_without_errno_is_success():
    api = make_api(lambda request: httpx.Response(200, json=META_PAYLOAD))
    entry = api.meta("/apps/autobp/a.txt")
    assert entry.size == 256
    assert entry.block_list == ["84ef855c545d4ccb1dc3faa32e4b3a9a"]


def test_meta_dlink_flag_adds_param():
    seen: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(request.url.params)
        return httpx.Response(200, json=META_PAYLOAD)

    make_api(handler).meta("/apps/autobp/a.txt", dlink=True)
    assert seen["dlink"] == "1"


def test_meta_empty_list_raises():
    api = make_api(lambda request: httpx.Response(200, json={"list": []}))
    with pytest.raises(APIError):
        api.meta("/apps/autobp/missing.txt")
