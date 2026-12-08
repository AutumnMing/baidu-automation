"""上传适配器测试: 分片、MD5、进度与错误映射."""

from __future__ import annotations

import hashlib

import pytest

from baidu_automation.adapters.baidu.progress import UploadProgress
from baidu_automation.adapters.baidu.upload import UploadAdapter, compute_block_md5
from baidu_automation.core.exceptions import (
    APIError,
    NetworkError,
    UploadCancelledError,
    UploadError,
)


class StubTransfer:
    """记录调用顺序的传输接口替身."""

    def __init__(
        self,
        *,
        needed: list[int] | None = None,
        host: str = "https://pcs.example",
        hosts: list[str] | None = None,
        return_type: int = 1,
    ) -> None:
        self.needed = needed
        self.host = host
        self.hosts = hosts
        self.return_type = return_type
        self.precreate_args: tuple | None = None
        self.locate_called = False
        self.parts: list[tuple[int, bytes]] = []
        self.part_hosts: list[str] = []
        self.create_args: tuple | None = None
        self.fail_with: APIError | None = None
        self.fail_hosts: set[str] = set()
        self.fail_part_once: int | None = None
        self.create_fail_with: APIError | None = None
        self.precreate_calls = 0
        self.rapid_calls: list[tuple[str, str, bytes, str]] = []
        self.rapid_fail_with: Exception | None = None

    def precreate(self, path, size, block_list, *, isdir=0, rtype=1):
        if self.fail_with is not None:
            raise self.fail_with
        self.precreate_calls += 1
        self.precreate_args = (path, size, list(block_list), rtype)
        return {
            "uploadid": "uid-1",
            "return_type": self.return_type,
            "block_list": self.needed or [],
        }

    def locate_upload(self, path, uploadid):
        self.locate_called = True
        return self.host

    def locate_uploads(self, path, uploadid):
        self.locate_called = True
        return self.hosts if self.hosts is not None else [self.host]

    def upload_part(self, host, path, uploadid, partseq, data):
        if host in self.fail_hosts:
            raise NetworkError("node unreachable")
        if self.fail_part_once == partseq:
            self.fail_part_once = None
            raise NetworkError("transient part error")
        self.part_hosts.append(host)
        self.parts.append((partseq, data))
        return {"md5": hashlib.md5(data).hexdigest()}

    def create_file(self, path, size, block_list, uploadid, *, isdir=0, rtype=1):
        if self.create_fail_with is not None:
            raise self.create_fail_with
        self.create_args = (path, size, list(block_list), uploadid)
        return {"path": path, "size": size, "fs_id": 42, "md5": "cloud-md5"}

    def rapid_upload(self, host, path, data, *, ondup="fail"):
        if self.rapid_fail_with is not None:
            raise self.rapid_fail_with
        self.rapid_calls.append((host, path, data, ondup))
        return {"path": path, "size": len(data), "fs_id": 99, "md5": "rapid-md5"}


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


def test_rapid_upload_skips_part_uploads(tmp_path):
    local = tmp_path / "rapid.bin"
    local.write_bytes(b"0123456789")
    stub = StubTransfer(needed=[], return_type=2)
    events: list[UploadProgress] = []

    result = make_adapter(stub).upload_file(
        local, "/apps/demo/rapid.bin", chunk_size=4, progress=events.append
    )

    assert result.rapid_uploaded is True
    assert not stub.locate_called
    assert stub.parts == []
    assert stub.create_args is not None
    assert events and events[-1].percent == 100.0


def test_host_failover_switches_to_backup_server(tmp_path):
    local = tmp_path / "failover.bin"
    local.write_bytes(b"0123456789")
    stub = StubTransfer(hosts=["https://bad.example", "https://good.example"])
    stub.fail_hosts.add("https://bad.example")

    make_adapter(stub).upload_file(local, "/apps/demo/failover.bin", chunk_size=4)

    assert len(stub.parts) == 3
    assert stub.part_hosts == ["https://good.example"] * 3


def test_upload_cancelled_stops_remaining_parts(tmp_path):
    local = tmp_path / "cancel.bin"
    local.write_bytes(b"0123456789")
    stub = StubTransfer()
    calls = 0

    def is_cancelled() -> bool:
        nonlocal calls
        calls += 1
        # precreate, locate_upload, part 0 ok; cancel before part 1
        return calls >= 5

    with pytest.raises(UploadCancelledError):
        make_adapter(stub).upload_file(
            local, "/apps/demo/cancel.bin", chunk_size=4, is_cancelled=is_cancelled
        )

    assert len(stub.parts) == 1


def test_resume_skips_completed_parts_and_cleans_state(tmp_path):
    local = tmp_path / "resume.bin"
    local.write_bytes(b"0123456789")
    state_dir = tmp_path / "state"
    stub = StubTransfer()
    stub.fail_part_once = 1
    adapter = UploadAdapter(stub, state_dir=state_dir)  # type: ignore[arg-type]

    with pytest.raises(NetworkError):
        adapter.upload_file(local, "/apps/demo/resume.bin", chunk_size=4)

    assert [seq for seq, _ in stub.parts] == [0]
    assert len(list(state_dir.glob("*.json"))) == 1

    stub.parts.clear()
    result = adapter.upload_file(local, "/apps/demo/resume.bin", chunk_size=4)

    assert stub.precreate_calls == 1
    assert [seq for seq, _ in stub.parts] == [1, 2]
    assert result.resumed_parts == 1
    assert list(state_dir.glob("*.json")) == []


def test_resume_invalidated_when_file_changes(tmp_path):
    local = tmp_path / "changed.bin"
    local.write_bytes(b"0123456789")
    state_dir = tmp_path / "state"
    stub = StubTransfer()
    stub.fail_part_once = 1
    adapter = UploadAdapter(stub, state_dir=state_dir)  # type: ignore[arg-type]

    with pytest.raises(NetworkError):
        adapter.upload_file(local, "/apps/demo/changed.bin", chunk_size=4)

    local.write_bytes(b"0123456789AB")
    stub.parts.clear()
    result = adapter.upload_file(local, "/apps/demo/changed.bin", chunk_size=4)

    assert stub.precreate_calls == 2
    assert [seq for seq, _ in stub.parts] == [0, 1, 2]
    assert result.resumed_parts == 0


def test_stale_upload_state_cleaned_on_create_error(tmp_path):
    local = tmp_path / "stale.bin"
    local.write_bytes(b"0123456789")
    state_dir = tmp_path / "state"
    stub = StubTransfer()
    stub.create_fail_with = APIError("分片不一致", errno=31190)
    adapter = UploadAdapter(stub, state_dir=state_dir)  # type: ignore[arg-type]

    with pytest.raises(UploadError):
        adapter.upload_file(local, "/apps/demo/stale.bin", chunk_size=4)

    assert list(state_dir.glob("*.json")) == []


def test_concurrent_chunk_upload_completes_all_parts(tmp_path):
    payload = b"AAAABBBBCCCCDDDD"
    local = tmp_path / "concurrent.bin"
    local.write_bytes(payload)
    state_dir = tmp_path / "state"
    stub = StubTransfer()
    events: list[UploadProgress] = []
    adapter = UploadAdapter(stub, state_dir=state_dir)  # type: ignore[arg-type]

    result = adapter.upload_file(
        local,
        "/apps/demo/concurrent.bin",
        chunk_size=4,
        chunk_concurrency=3,
        progress=events.append,
    )

    assert result.part_count == 4
    assert sorted(stub.parts) == [(0, b"AAAA"), (1, b"BBBB"), (2, b"CCCC"), (3, b"DDDD")]
    assert events[-1].percent == 100.0
    assert list(state_dir.glob("*.json")) == []


def test_small_file_uses_single_step_upload_without_create(tmp_path):
    payload = b"small payload"
    local = tmp_path / "small.txt"
    local.write_bytes(payload)
    stub = StubTransfer()
    events: list[UploadProgress] = []

    result = make_adapter(stub).upload_file(
        local,
        "/apps/demo/small.txt",
        single_upload_limit=1024,
        rtype=3,
        progress=events.append,
    )

    assert len(stub.rapid_calls) == 1
    assert stub.rapid_calls[0][1:] == ("/apps/demo/small.txt", payload, "overwrite")
    assert stub.precreate_calls == 0
    assert stub.locate_called is False
    assert stub.create_args is None
    assert result.fs_id == 99
    assert events[-1].percent == 100.0


def test_large_file_above_limit_uses_chunked_upload(tmp_path):
    payload = b"A" * 20
    local = tmp_path / "large.bin"
    local.write_bytes(payload)
    stub = StubTransfer()

    result = make_adapter(stub).upload_file(
        local,
        "/apps/demo/large.bin",
        chunk_size=8,
        single_upload_limit=10,
    )

    assert stub.rapid_calls == []
    assert stub.precreate_calls == 1
    assert stub.create_args is not None
    assert result.part_count == 3


def test_single_step_upload_falls_back_on_unsupported_error(tmp_path):
    payload = b"fallback"
    local = tmp_path / "fb.txt"
    local.write_bytes(payload)
    stub = StubTransfer()
    stub.rapid_fail_with = APIError("无上传权限", errno=31024)

    result = make_adapter(stub).upload_file(
        local,
        "/apps/demo/fb.txt",
        single_upload_limit=1024,
    )

    assert stub.rapid_calls == []
    assert stub.precreate_calls == 1
    assert len(stub.parts) == 1
    assert stub.create_args is not None
    assert result.fs_id == 42


def test_single_step_upload_does_not_fallback_on_conflict_error(tmp_path):
    local = tmp_path / "dup.txt"
    local.write_bytes(b"dup")
    stub = StubTransfer()
    stub.rapid_fail_with = APIError("文件已存在", errno=31061)

    with pytest.raises(UploadError, match="31061"):
        make_adapter(stub).upload_file(
            local,
            "/apps/demo/dup.txt",
            single_upload_limit=1024,
            rtype=0,
        )

    assert stub.precreate_calls == 0
    assert stub.parts == []
