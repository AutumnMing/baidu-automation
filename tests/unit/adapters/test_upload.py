"""上传适配器测试: 分片、MD5、进度与错误映射."""

from __future__ import annotations

import hashlib

import pytest

from baidu_automation.adapters.baidu.progress import UploadProgress
from baidu_automation.adapters.baidu.upload import UploadAdapter, compute_block_md5
from baidu_automation.core.exceptions import APIError, UploadError


class StubTransfer:
    """记录调用顺序的传输接口替身."""

    def __init__(
        self, *, needed: list[int] | None = None, host: str = "https://pcs.example"
    ) -> None:
        self.needed = needed
        self.host = host
        self.precreate_args: tuple | None = None
        self.parts: list[tuple[int, bytes]] = []
        self.create_args: tuple | None = None
        self.fail_with: APIError | None = None

    def precreate(self, path, size, block_list, *, isdir=0, rtype=1):
        if self.fail_with is not None:
            raise self.fail_with
        self.precreate_args = (path, size, list(block_list), rtype)
        return {"uploadid": "uid-1", "block_list": self.needed or []}

    def locate_upload(self, path, uploadid):
        return self.host

    def upload_part(self, host, path, uploadid, partseq, data):
        self.parts.append((partseq, data))
        return {"md5": hashlib.md5(data).hexdigest()}

    def create_file(self, path, size, block_list, uploadid, *, isdir=0, rtype=1):
        self.create_args = (path, size, list(block_list), uploadid)
        return {"path": path, "size": size, "fs_id": 42, "md5": "cloud-md5"}


def make_adapter(stub: StubTransfer) -> UploadAdapter:
    return UploadAdapter(stub)  # type: ignore[arg-type]


def test_compute_block_md5_matches_slices(tmp_path):
    payload = bytes(range(256)) * 2
    target = tmp_path / "a.bin"
    target.write_bytes(payload)

    digests = compute_block_md5(target, 100)

    expected = [hashlib.md5(payload[i : i + 100]).hexdigest() for i in range(0, len(payload), 100)]
    assert digests == expected


def test_single_chunk_upload(tmp_path):
    payload = b"hello baidu"
    local = tmp_path / "a.txt"
    local.write_bytes(payload)
    stub = StubTransfer()

    result = make_adapter(stub).upload_file(local, "/apps/demo/a.txt", chunk_size=4096)

    assert result.size == len(payload)
    assert result.fs_id == 42
    assert result.part_count == 1
    assert stub.precreate_args is not None
    assert stub.precreate_args[2] == [hashlib.md5(payload).hexdigest()]
    assert stub.parts == [(0, payload)]
    assert stub.create_args is not None
    assert stub.create_args[2] == [hashlib.md5(payload).hexdigest()]


def test_multi_chunk_upload_splits_correctly(tmp_path):
    payload = b"0123456789"
    local = tmp_path / "b.bin"
    local.write_bytes(payload)
    stub = StubTransfer()

    result = make_adapter(stub).upload_file(local, "/apps/demo/b.bin", chunk_size=4)

    assert result.part_count == 3
    assert [seq for seq, _ in stub.parts] == [0, 1, 2]
    assert [data for _, data in stub.parts] == [b"0123", b"4567", b"89"]


def test_only_uploads_needed_parts(tmp_path):
    local = tmp_path / "c.bin"
    local.write_bytes(b"0123456789")
    stub = StubTransfer(needed=[1])

    make_adapter(stub).upload_file(local, "/apps/demo/c.bin", chunk_size=4)

    assert [seq for seq, _ in stub.parts] == [1]
    assert stub.parts[0][1] == b"4567"


def test_progress_events(tmp_path):
    local = tmp_path / "d.bin"
    local.write_bytes(b"0123456789")
    events: list[UploadProgress] = []

    make_adapter(StubTransfer()).upload_file(
        local, "/apps/demo/d.bin", chunk_size=4, progress=events.append
    )

    assert [event.part_index for event in events] == [1, 2, 3]
    assert events[-1].percent == 100.0
    assert events[-1].uploaded_bytes == 10


def test_upload_respects_rtype(tmp_path):
    local = tmp_path / "e.txt"
    local.write_bytes(b"data")
    stub = StubTransfer()

    make_adapter(stub).upload_file(local, "/apps/demo/e.txt", rtype=3)

    assert stub.precreate_args is not None
    assert stub.precreate_args[3] == 3
    assert stub.create_args is not None


def test_empty_file_rejected(tmp_path):
    local = tmp_path / "empty.txt"
    local.write_bytes(b"")
    with pytest.raises(UploadError) as excinfo:
        make_adapter(StubTransfer()).upload_file(local, "/apps/demo/empty.txt")
    assert "空文件" in str(excinfo.value)


def test_too_many_parts_rejected(tmp_path):
    local = tmp_path / "big.bin"
    local.write_bytes(b"x" * 1025)
    with pytest.raises(UploadError) as excinfo:
        make_adapter(StubTransfer()).upload_file(local, "/apps/demo/big.bin", chunk_size=1)
    assert "超过上限" in str(excinfo.value)


def test_capacity_error_is_translated(tmp_path):
    local = tmp_path / "f.bin"
    local.write_bytes(b"data")
    stub = StubTransfer()
    stub.fail_with = APIError("接口返回错误码 -10", errno=-10)

    with pytest.raises(UploadError) as excinfo:
        make_adapter(stub).upload_file(local, "/apps/demo/f.bin")

    assert "容量不足" in str(excinfo.value)
    assert "-10" in str(excinfo.value)
