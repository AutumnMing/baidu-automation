"""并发执行与输出辅助测试."""

from __future__ import annotations

import threading
import time

from baidu_automation.cli.deps import format_bytes, run_batch


def test_run_batch_respects_max_workers():
    lock = threading.Lock()
    state = {"current": 0, "peak": 0}

    def worker(_item: int) -> None:
        with lock:
            state["current"] += 1
            state["peak"] = max(state["peak"], state["current"])
        time.sleep(0.05)
        with lock:
            state["current"] -= 1

    results = run_batch(range(6), worker, max_workers=2)

    assert len(results) == 6
    assert all(exc is None for _, exc in results)
    assert state["peak"] == 2


def test_run_batch_collects_single_failure():
    def worker(item: int) -> int:
        if item == 2:
            raise ValueError("boom")
        return item

    results = dict(run_batch([1, 2, 3], worker, max_workers=3))

    assert results[1] is None
    assert isinstance(results[2], ValueError)
    assert results[3] is None


def test_format_bytes():
    assert format_bytes(0) == "0B"
    assert format_bytes(1023) == "1023B"
    assert format_bytes(1024) == "1.0KB"
    assert format_bytes(1024 * 1024 * 3) == "3.0MB"
