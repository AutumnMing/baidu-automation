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
    content_type: str = "application/octet-stream",
) -> DownloadStream:
    return DownloadStream(
        status_code=status_code,
        total_size=len(data) if total is None else total,
        content_type=content_type,
        chunks=iter([data[i : i + 3] for i in range(0, len(data), 3)]),
    )


class FakeSource:
    def __init__(self, streams: list[object]) -> None:
        self.streams = list(streams)
        self.calls: list[dict] = []

    @contextmanager
    def open(self, remote_path, *, start, app_id, user_id):
        self.calls.append(
            {"path": remote_path, "start": start, "app_id": app_id, "user_id": user_id}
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
    target.write_bytes(b"abc")
    source = FakeSource([make_stream(b"def", status_code=206, total=6)])

    result = make_adapter(source).download("/apps/demo/a.bin", target)

    assert target.read_bytes() == b"abcdef"
    assert source.calls[0]["start"] == 3
    assert result.resumed_from == 3


def test_server_ignoring_range_restarts(tmp_path):
    target = tmp_path / "a.bin"
    target.write_bytes(b"abc")
    # 服务器返回 200 全量, 必须覆盖而不是追加
    source = FakeSource([make_stream(b"abcdef", status_code=200)])

    result = make_adapter(source).download("/apps/demo/a.bin", target)

    assert target.read_bytes() == b"abcdef"
    assert result.resumed_from == 0


def test_size_mismatch_raises(tmp_path):
    source = FakeSource([make_stream(b"abc", total=10)])
    with pytest.raises(DownloadError) as excinfo:
        make_adapter(source).download("/apps/demo/a.bin", tmp_path / "a.bin")
    assert "不一致" in str(excinfo.value)


def test_retries_after_network_error_and_resumes(tmp_path):
    target = tmp_path / "a.bin"
    source = FakeSource(
        [
            NetworkError("连接中断"),
            make_stream(b"cdef", status_code=206, total=6),
        ]
    )
    # 第一次尝试前先写入部分内容, 模拟中断
    target.write_bytes(b"ab")

    result = make_adapter(source).download("/apps/demo/a.bin", target)

    assert target.read_bytes() == b"abcdef"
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
