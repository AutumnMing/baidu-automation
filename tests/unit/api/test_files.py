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


def test_probe_path_uses_restricted_listall():
    seen: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(request.url.params)
        return httpx.Response(200, json={"errno": 0, "request_id": 1, "list": []})

    api = make_api(handler)
    api.probe_path("/")

    assert seen["method"] == "listall"
    assert seen["path"] == "/"
    assert seen["recursion"] == "0"
    assert seen["limit"] == "1"


def test_probe_path_raises_out_of_scope():
    api = make_api(lambda request: httpx.Response(200, json={"errno": 20020, "errmsg": "denied"}))

    with pytest.raises(APIError) as excinfo:
        api.probe_path("/")

    assert excinfo.value.errno == 20020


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


def test_filemetas_posts_target_and_flags():
    seen: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["method_http"] = request.method
        seen.update(dict(request.url.params))
        seen["body"] = request.content.decode()
        return httpx.Response(
            200,
            json={
                "errno": 0,
                "info": [
                    {
                        "fs_id": 101,
                        "path": "/apps/autobp/a.txt",
                        "server_filename": "a.txt",
                        "size": 128,
                        "dlink": "https://d.pcs.baidu.com/file/xxx",
                    }
                ],
            },
        )

    entries = make_api(handler).filemetas(["/apps/autobp/a.txt"], dlink=True, blocks=True)

    assert seen["method_http"] == "POST"
    assert seen["method"] == "filemetas"
    assert "dlink=1" in seen["body"]
    assert "blocks=1" in seen["body"]
    assert len(entries) == 1
    assert entries[0].dlink == "https://d.pcs.baidu.com/file/xxx"


def test_filemetas_empty_paths_returns_empty():
    called = False

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json={"errno": 0, "info": []})

    assert make_api(handler).filemetas([]) == []
    assert called is False


def test_filemetas_by_fsids_gets_multimedia():
    seen: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["path"] = request.url.path
        seen.update(dict(request.url.params))
        return httpx.Response(
            200,
            json={
                "errno": 0,
                "list": [{"fs_id": 10, "path": "/apps/autobp/a.txt", "server_filename": "a.txt"}],
            },
        )

    entries = make_api(handler).filemetas_by_fsids([10], dlink=True)

    assert seen["path"].endswith("/rest/2.0/xpan/multimedia")
    assert seen["method"] == "filemetas"
    assert seen["fsids"] == "[10]"
    assert seen["dlink"] == "1"
    assert [e.fs_id for e in entries] == [10]


def test_filemetas_by_fsids_rejects_over_100():
    api = make_api(lambda request: httpx.Response(200, json={"errno": 0, "list": []}))
    with pytest.raises(ValueError, match="100"):
        api.filemetas_by_fsids(list(range(101)))


def test_list_all_follows_cursor():
    """cursor 分页: 第二次请求必须用响应里的 cursor 作为 start."""
    pages = [
        {"errno": 0, "list": [{"fs_id": 1, "path": "/apps/d/a.txt"}], "has_more": 1, "cursor": 5},
        {"errno": 0, "list": [{"fs_id": 2, "path": "/apps/d/b.txt"}], "has_more": 0},
    ]
    starts: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        starts.append(request.url.params.get("start", ""))
        return httpx.Response(200, json=pages[len(starts) - 1])

    entries = make_api(handler).list_all("/apps/d")

    assert [entry.fs_id for entry in entries] == [1, 2]
    assert starts == ["0", "5"]


def test_list_all_stops_without_cursor():
    payload = {"errno": 0, "list": [{"fs_id": 1, "path": "/apps/d/a.txt"}], "has_more": 1}
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.params.get("method", ""))
        return httpx.Response(200, json=payload)

    entries = make_api(handler).list_all("/apps/d")

    # has_more=1 但没有 cursor 时必须停止, 否则会死循环
    assert len(entries) == 1
    assert len(calls) == 1


def test_create_dir_posts_form():
    seen: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(dict(request.url.params))
        seen["body"] = request.content.decode()
        return httpx.Response(200, json={"errno": 0, "fs_id": 1, "path": "/apps/d/new"})

    result = make_api(handler).create_dir("/apps/d/new")

    assert result["fs_id"] == 1
    assert seen["method"] == "create"
    assert "isdir=1" in seen["body"]


def test_file_manager_serializes_filelist():
    seen: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(dict(request.url.params))
        seen["body"] = request.content.decode()
        return httpx.Response(200, json={"errno": 0, "info": []})

    make_api(handler).rename("/apps/d/a.txt", "b.txt")

    assert seen["method"] == "filemanager"
    assert seen["opera"] == "rename"
    assert "newname" in seen["body"]


def test_move_and_copy_include_dest():
    bodies: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        bodies.append(request.content.decode())
        return httpx.Response(200, json={"errno": 0, "info": []})

    api = make_api(handler)
    api.move("/apps/d/a.txt", "/apps/d/sub")
    api.copy("/apps/d/a.txt", "/apps/d/sub", newname="b.txt")

    assert "dest=" in bodies[0] or "dest" in bodies[0]
    assert "ondup=fail" in bodies[1]


def test_delete_sends_path_list():
    bodies: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        bodies.append(request.content.decode())
        return httpx.Response(200, json={"errno": 0, "info": []})

    make_api(handler).delete(["/apps/d/a.txt", "/apps/d/b.txt"])

    assert "a.txt" in bodies[0] and "b.txt" in bodies[0]
