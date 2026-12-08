"""下载适配器测试: 流式写入、断点续传与重试."""

from __future__ import annotations

from contextlib import contextmanager

import pytest

from baidu_automation.adapters.baidu.download import DownloadAdapter
from baidu_automation.adapters.baidu.progress import DownloadProgress
from baidu_automation.api.transfer import DownloadStream
from baidu_automation.core.exceptions import DownloadError, HTTPError, NetworkError


def make_stream(
    data: bytes,
    *,
    status_code: int = 200,
    total: int | None = None,
    range_start: int | None = None,
    content_type: str = "application/octet-stream",
) -> DownloadStream:
    return DownloadStream(
        status_code=status_code,
        total_size=len(data) if total is None else total,
        content_type=content_type,
        chunks=iter([data[i : i + 3] for i in range(0, len(data), 3)]),
        range_start=range_start,
    )


class FakeSource:
    def __init__(self, streams: list[object]) -> None:
        self.streams = list(streams)
        self.calls: list[dict] = []

    @contextmanager
    def open(self, remote_path, *, start, end=None, app_id, user_id):
        self.calls.append(
            {
                "path": remote_path,
                "start": start,
                "end": end,
                "app_id": app_id,
                "user_id": user_id,
            }
        )
        item = self.streams.pop(0)
        if isinstance(item, Exception):
            raise item
        yield item


def make_adapter(source: FakeSource, *, max_attempts: int = 3) -> DownloadAdapter:
    return DownloadAdapter(source, max_attempts=max_attempts, sleep=lambda _s: None)


def test_download_writes_complete_file(tmp_path):
    source = FakeSource([make_stream(b"hello world")])
    target = tmp_path / "a.bin"

    result = make_adapter(source).download("/apps/demo/a.bin", target)

    assert target.read_bytes() == b"hello world"
    assert result.size == 11
    assert result.attempts == 1
    assert result.resumed_from == 0
    assert source.calls[0]["start"] is None


def test_progress_events(tmp_path):
    events: list[DownloadProgress] = []
    source = FakeSource([make_stream(b"abcdef")])

    make_adapter(source).download("/apps/demo/a.bin", tmp_path / "a.bin", progress=events.append)

    assert events[-1].downloaded_bytes == 6
    assert events[-1].percent == 100.0


def test_resume_appends_remaining_bytes(tmp_path):
    target = tmp_path / "a.bin"
    part = tmp_path / "a.bin.part"
    part.write_bytes(b"abc")
    source = FakeSource([make_stream(b"def", status_code=206, total=6, range_start=3)])

    result = make_adapter(source).download("/apps/demo/a.bin", target)

    assert target.read_bytes() == b"abcdef"
    assert not part.exists()
    assert not (tmp_path / "a.bin.part.meta").exists()
    assert source.calls[0]["start"] == 3
    assert result.resumed_from == 3


def test_server_ignoring_range_restarts(tmp_path):
    target = tmp_path / "a.bin"
    part = tmp_path / "a.bin.part"
    part.write_bytes(b"abc")
    # 服务器返回 200 全量, 必须覆盖而不是追加
    source = FakeSource([make_stream(b"abcdef", status_code=200)])

    result = make_adapter(source).download("/apps/demo/a.bin", target)

    assert target.read_bytes() == b"abcdef"
    assert not part.exists()
    assert result.resumed_from == 0


def test_size_mismatch_raises(tmp_path):
    source = FakeSource([make_stream(b"abc", total=10)])
    target = tmp_path / "a.bin"
    with pytest.raises(DownloadError) as excinfo:
        make_adapter(source).download("/apps/demo/a.bin", target)
    assert "不一致" in str(excinfo.value)
    assert not target.exists()
    assert (tmp_path / "a.bin.part").exists()


def test_retries_after_network_error_and_resumes(tmp_path):
    target = tmp_path / "a.bin"
    part = tmp_path / "a.bin.part"
    source = FakeSource(
        [
            NetworkError("连接中断"),
            make_stream(b"cdef", status_code=206, total=6, range_start=2),
        ]
    )
    # 第一次尝试前先写入部分内容, 模拟中断
    part.write_bytes(b"ab")

    result = make_adapter(source).download("/apps/demo/a.bin", target)

    assert target.read_bytes() == b"abcdef"
    assert not part.exists()
    assert result.attempts == 2
    assert source.calls[0]["start"] == 2
    assert source.calls[1]["start"] == 2


def test_non_retryable_http_error_stops(tmp_path):
    source = FakeSource([HTTPError("forbidden", status_code=403)])
    with pytest.raises(DownloadError) as excinfo:
        make_adapter(source).download("/apps/demo/a.bin", tmp_path / "a.bin")
    assert "下载失败" in str(excinfo.value)


def test_json_error_body_raises(tmp_path):
    source = FakeSource([make_stream(b'{"errno": 31360}', content_type="application/json")])
    with pytest.raises(DownloadError) as excinfo:
        make_adapter(source).download("/apps/demo/a.bin", tmp_path / "a.bin")
    assert "错误而非文件内容" in str(excinfo.value)


def test_unknown_total_skips_size_check(tmp_path):
    stream = DownloadStream(
        status_code=200,
        total_size=None,
        content_type="application/octet-stream",
        chunks=iter([b"xy"]),
    )
    source = FakeSource([stream])

    result = make_adapter(source).download("/apps/demo/a.bin", tmp_path / "a.bin")

    assert result.size == 2


def test_passes_app_id_and_user_id(tmp_path):
    source = FakeSource([make_stream(b"x")])
    make_adapter(source).download("/apps/demo/a.bin", tmp_path / "a.bin", app_id="123", user_id=456)
    assert source.calls[0]["app_id"] == "123"
    assert source.calls[0]["user_id"] == 456


def test_skips_already_complete_target(tmp_path):
    target = tmp_path / "a.bin"
    target.write_bytes(b"hello")
    source = FakeSource([])

    result = make_adapter(source).download("/apps/demo/a.bin", target, expected_size=5)

    assert result.skipped is True
    assert result.attempts == 0
    assert result.size == 5
    assert source.calls == []


def test_overwrite_redownloads_existing_target(tmp_path):
    target = tmp_path / "a.bin"
    target.write_bytes(b"old!!")
    source = FakeSource([make_stream(b"new!!")])

    result = make_adapter(source).download(
        "/apps/demo/a.bin", target, expected_size=5, overwrite=True
    )

    assert result.skipped is False
    assert target.read_bytes() == b"new!!"


def test_commits_already_complete_part_without_network(tmp_path):
    target = tmp_path / "a.bin"
    part = tmp_path / "a.bin.part"
    part.write_bytes(b"hello")
    source = FakeSource([])

    result = make_adapter(source).download("/apps/demo/a.bin", target, expected_size=5)

    assert target.read_bytes() == b"hello"
    assert not part.exists()
    assert result.attempts == 0
    assert result.resumed_from == 5


def test_recovers_from_416_range_not_satisfiable(tmp_path):
    target = tmp_path / "a.bin"
    part = tmp_path / "a.bin.part"
    part.write_bytes(b"stale-data")
    source = FakeSource(
        [
            HTTPError("range not satisfiable", status_code=416),
            make_stream(b"fresh", status_code=200),
        ]
    )

    result = make_adapter(source).download("/apps/demo/a.bin", target)

    assert target.read_bytes() == b"fresh"
    assert not part.exists()
    assert result.attempts == 2
    assert source.calls[1]["start"] is None


def test_remote_version_mismatch_invalidates_part(tmp_path):
    import hashlib
    import json

    target = tmp_path / "a.bin"
    part = tmp_path / "a.bin.part"
    meta = tmp_path / "a.bin.part.meta"
    part.write_bytes(b"old")
    meta.write_text(
        json.dumps({"remote_path": "/apps/demo/a.bin", "size": 100, "md5": "aaa"}),
        encoding="utf-8",
    )
    source = FakeSource([make_stream(b"newfile", status_code=200)])

    result = make_adapter(source).download(
        "/apps/demo/a.bin",
        target,
        expected_size=7,
        expected_md5=hashlib.md5(b"newfile").hexdigest(),
    )

    assert target.read_bytes() == b"newfile"
    assert source.calls[0]["start"] is None
    assert result.resumed_from == 0


def test_content_range_start_mismatch_restarts_from_zero(tmp_path):
    target = tmp_path / "a.bin"
    part = tmp_path / "a.bin.part"
    part.write_bytes(b"ab")
    # 服务端返回 206 但 range_start=0 与 start=2 不符, 必须覆写而非追加
    source = FakeSource([make_stream(b"abcdef", status_code=206, total=6, range_start=0)])

    result = make_adapter(source).download("/apps/demo/a.bin", target)

    assert target.read_bytes() == b"abcdef"
    assert result.resumed_from == 0


def test_md5_mismatch_raises_and_cleans_staging(tmp_path):
    target = tmp_path / "a.bin"
    source = FakeSource([make_stream(b"hello")])

    with pytest.raises(DownloadError) as excinfo:
        make_adapter(source).download("/apps/demo/a.bin", target, expected_md5="0" * 32)

    assert "MD5" in str(excinfo.value)
    assert not target.exists()
    assert not (tmp_path / "a.bin.part").exists()
    assert not (tmp_path / "a.bin.part.meta").exists()


class RangeSource:
    """支持按 start-end 动态切片的模拟下载源."""

    def __init__(
        self,
        payload: bytes,
        *,
        status_code: int = 206,
        fail_first_chunk_with: Exception | None = None,
    ) -> None:
        self.payload = payload
        self.status_code = status_code
        self.fail_first_chunk_with = fail_first_chunk_with
        self.calls: list[tuple[int | None, int | None]] = []

    @contextmanager
    def open(self, remote_path, *, start, end=None, app_id, user_id):
        self.calls.append((start, end))
        if self.fail_first_chunk_with is not None and end is not None:
            err = self.fail_first_chunk_with
            self.fail_first_chunk_with = None
            raise err
        if self.status_code != 206 or start is None:
            yield make_stream(self.payload, status_code=200, total=len(self.payload))
            return
        slice_end = len(self.payload) - 1 if end is None else end
        data = self.payload[start : slice_end + 1]
        yield make_stream(
            data,
            status_code=206,
            total=len(self.payload),
            range_start=start,
        )


def test_multipart_download_combines_chunks(tmp_path):
    payload = b"0123456789ABCDEF"
    source = RangeSource(payload)
    adapter = DownloadAdapter(
        source,
        sleep=lambda _s: None,
        multipart_threshold=8,
        part_size=5,
        part_concurrency=2,
    )
    target = tmp_path / "big.bin"

    result = adapter.download("/apps/demo/big.bin", target, expected_size=len(payload))

    assert target.read_bytes() == payload
    assert result.size == 16
    assert not (tmp_path / "big.bin.part").exists()
    assert not (tmp_path / "big.bin.part.meta").exists()
    # 16 字节按 5 字节切分共 4 片: (0,4), (5,9), (10,14), (15,15)
    assert sorted(source.calls) == [(0, 4), (5, 9), (10, 14), (15, 15)]


def test_multipart_resume_skips_completed_chunks(tmp_path):
    import json

    payload = b"0123456789ABCDEF"
    target = tmp_path / "big.bin"
    part = tmp_path / "big.bin.part"
    meta = tmp_path / "big.bin.part.meta"

    # 预置第 0 片与第 2 片已完成
    buf = bytearray(len(payload))
    buf[0:5] = payload[0:5]
    buf[10:15] = payload[10:15]
    part.write_bytes(bytes(buf))
    meta.write_text(
        json.dumps(
            {
                "remote_path": "/apps/demo/big.bin",
                "size": len(payload),
                "md5": None,
                "part_size": 5,
                "done": [0, 2],
            }
        ),
        encoding="utf-8",
    )

    source = RangeSource(payload)
    adapter = DownloadAdapter(
        source,
        sleep=lambda _s: None,
        multipart_threshold=8,
        part_size=5,
        part_concurrency=2,
    )
    result = adapter.download("/apps/demo/big.bin", target, expected_size=len(payload))

    assert target.read_bytes() == payload
    assert result.resumed_from == 10
    assert sorted(source.calls) == [(5, 9), (15, 15)]


def test_multipart_falls_back_to_single_on_429(tmp_path):
    payload = b"0123456789ABCDEF"
    source = RangeSource(payload, fail_first_chunk_with=HTTPError("rate limited", status_code=429))
    adapter = DownloadAdapter(
        source,
        sleep=lambda _s: None,
        multipart_threshold=8,
        part_size=5,
        part_concurrency=2,
    )
    target = tmp_path / "big.bin"

    result = adapter.download("/apps/demo/big.bin", target, expected_size=len(payload))

    assert target.read_bytes() == payload
    assert result.size == 16
    assert any(end is None for _, end in source.calls)


def test_cancel_mid_download_preserves_part_for_resume(tmp_path):
    from baidu_automation.core.exceptions import DownloadCancelledError

    target = tmp_path / "a.bin"
    part = tmp_path / "a.bin.part"
    stream = DownloadStream(
        status_code=200,
        total_size=6,
        content_type="application/octet-stream",
        chunks=iter([b"abc", b"def"]),
    )
    source = FakeSource([stream])
    checks = 0

    def is_cancelled() -> bool:
        nonlocal checks
        checks += 1
        # 前 3 次检查依次在入口、attempt 1、第 1 块写入前; 第 4 次(第 2 块写入前)触发取消
        return checks >= 4

    with pytest.raises(DownloadCancelledError):
        make_adapter(source).download(
            "/apps/demo/a.bin", target, is_cancelled=is_cancelled
        )

    assert not target.exists()
    assert part.read_bytes() == b"abc"
    assert (tmp_path / "a.bin.part.meta").exists()
