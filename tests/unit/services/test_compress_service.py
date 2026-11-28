"""批量压缩服务测试."""

from __future__ import annotations

from pathlib import Path
from typing import cast

import pytest

from baidu_automation.adapters.sevenzip import SevenZipCancelled, SevenZipResult
from baidu_automation.core.config import Settings
from baidu_automation.core.exceptions import CompressError
from baidu_automation.services.compress_service import (
    CompressItemResult,
    CompressProgress,
    CompressService,
)
from baidu_automation.storage.task_store import TaskStore
from baidu_automation.tasks.manager import TaskManager
from baidu_automation.tasks.states import TaskStatus, TaskType


class FakeRunner:
    """按需成功、失败或取消的压缩执行器."""

    def __init__(
        self,
        *,
        fail: set[str] | None = None,
        parts: int = 1,
        cancel: bool = False,
    ) -> None:
        self.fail = fail or set()
        self.parts = parts
        self.cancel = cancel
        self.calls: list[dict[str, object]] = []

    def compress(
        self,
        source: Path | str,
        target: Path | str,
        *,
        format: str = "7z",
        level: int = 5,
        volume_size: str | None = None,
        password: str | None = None,
        progress=None,
        should_cancel=None,
    ) -> SevenZipResult:
        source_path = Path(source)
        target_path = Path(target)
        self.calls.append(
            {
                "source": source_path,
                "target": target_path,
                "format": format,
                "level": level,
                "volume_size": volume_size,
                "password": password,
            }
        )
        if progress is not None:
            progress(50.0)
        if self.cancel or (should_cancel is not None and should_cancel()):
            raise SevenZipCancelled("压缩已取消")
        if source_path.name in self.fail:
            raise CompressError("模拟压缩失败", detail=source_path.name)
        if progress is not None:
            progress(100.0)

        target_path.parent.mkdir(parents=True, exist_ok=True)
        target_path.write_bytes(b"archive")
        parts = [target_path]
        for index in range(1, self.parts):
            part = target_path.with_name(f"{target_path.name}.{index:03d}")
            part.write_bytes(b"part")
            parts.append(part)
        return SevenZipResult(target=target_path, parts=parts, command="7z a ...")


def _service(tmp_path: Path, runner: FakeRunner) -> tuple[CompressService, TaskManager]:
    settings = Settings(user_config_dir=tmp_path, compress_format="7z", compress_level=5)
    manager = TaskManager(TaskStore(tmp_path / "tasks.db"))
    return CompressService(settings, manager, runner=runner), manager


def _source_tree(tmp_path: Path) -> Path:
    root = tmp_path / "src"
    root.mkdir()
    (root / "a.txt").write_text("aaa", encoding="utf-8")
    sub = root / "sub"
    sub.mkdir()
    (sub / "b.txt").write_text("bbbb", encoding="utf-8")
    return root


def test_scan_returns_first_level_only(tmp_path):
    root = _source_tree(tmp_path)
    service, _ = _service(tmp_path, FakeRunner())

    children = service.scan(root)

    assert [child.name for child in children] == ["a.txt", "sub"]


def test_scan_rejects_missing_directory(tmp_path):
    service, _ = _service(tmp_path, FakeRunner())
    with pytest.raises(CompressError):
        service.scan(tmp_path / "missing")


def test_compress_dir_creates_archives_and_tasks(tmp_path):
    root = _source_tree(tmp_path)
    service, manager = _service(tmp_path, FakeRunner())

    result = service.compress_dir(root)

    assert result.total == 2
    assert result.succeeded == 2
    assert result.skipped == 0
    assert result.failures == []
    assert (root / "a.txt.7z").exists()
    assert (root / "sub.7z").exists()

    tasks = manager.list_tasks()
    assert len(tasks) == 2
    assert all(task.type is TaskType.COMPRESS for task in tasks)
    assert all(task.status is TaskStatus.COMPLETED for task in tasks)
    assert all(task.transferred == task.size for task in tasks)
    assert {task.source for task in tasks} == {str(root / "a.txt"), str(root / "sub")}


def test_compress_dir_skips_existing_archive(tmp_path):
    root = _source_tree(tmp_path)
    existing = root / "a.txt.7z"
    existing.write_bytes(b"old")
    runner = FakeRunner()
    service, manager = _service(tmp_path, runner)

    result = service.compress_dir(root)

    assert result.total == 2
    assert result.skipped == 1
    assert result.succeeded == 1
    skipped = [item for item in result.items if item.skipped]
    assert skipped[0].source.name == "a.txt"
    assert skipped[0].task is None
    assert [cast(Path, call["source"]).name for call in runner.calls] == ["sub"]
    assert len(manager.list_tasks()) == 1


def test_compress_dir_excludes_output_subdirectory(tmp_path):
    root = _source_tree(tmp_path)
    output = root / "archives"
    runner = FakeRunner()
    service, _ = _service(tmp_path, runner)

    result = service.compress_dir(root, output)

    assert result.total == 2
    assert [cast(Path, call["source"]).name for call in runner.calls] == ["a.txt", "sub"]
    assert (output / "a.txt.7z").exists()
    assert (output / "sub.7z").exists()


def test_compress_dir_excludes_archives_of_other_formats(tmp_path):
    root = _source_tree(tmp_path)
    (root / "a.txt.7z").write_bytes(b"old")
    runner = FakeRunner()
    service, _ = _service(tmp_path, runner)

    result = service.compress_dir(root, format="zip")

    assert result.total == 2
    assert [cast(Path, call["source"]).name for call in runner.calls] == ["a.txt", "sub"]
    assert (root / "a.txt.zip").exists()


def test_compress_dir_overwrites_and_removes_stale_parts(tmp_path):
    root = _source_tree(tmp_path)
    (root / "a.txt.7z").write_bytes(b"old")
    stale = root / "a.txt.7z.001"
    stale.write_bytes(b"old-part")
    runner = FakeRunner()
    service, _ = _service(tmp_path, runner)

    result = service.compress_dir(root, overwrite=True)

    assert result.skipped == 0
    assert (root / "a.txt.7z").read_bytes() == b"archive"
    assert not stale.exists()


def test_compress_dir_continues_after_failure(tmp_path):
    root = _source_tree(tmp_path)
    runner = FakeRunner(fail={"a.txt"})
    service, manager = _service(tmp_path, runner)

    result = service.compress_dir(root)

    assert result.total == 2
    assert result.succeeded == 1
    assert len(result.failures) == 1
    assert result.failures[0].source.name == "a.txt"
    assert (root / "sub.7z").exists()

    tasks = {Path(task.source).name: task for task in manager.list_tasks()}
    assert tasks["a.txt"].status is TaskStatus.FAILED
    assert "模拟压缩失败" in tasks["a.txt"].error
    assert tasks["sub"].status is TaskStatus.COMPLETED


def test_compress_dir_cancel_stops_remaining_items(tmp_path):
    root = _source_tree(tmp_path)
    runner = FakeRunner(cancel=True)
    service, manager = _service(tmp_path, runner)

    result = service.compress_dir(root)

    assert result.cancelled is True
    assert result.total == 1
    assert result.items[0].error == "用户取消"
    assert result.items[0].task is not None
    assert result.items[0].task.status is TaskStatus.CANCELLED
    assert len(runner.calls) == 1
    assert len(manager.list_tasks()) == 1


def test_compress_dir_reports_progress(tmp_path):
    root = _source_tree(tmp_path)
    service, _ = _service(tmp_path, FakeRunner())

    events: list[CompressProgress] = []
    service.compress_dir(root, progress=events.append)

    assert [event.percent for event in events] == [50.0, 100.0, 50.0, 100.0]
    assert [event.index for event in events] == [1, 1, 2, 2]
    assert events[0].overall == 25.0
    assert events[1].overall == 50.0
    assert events[3].overall == 100.0


def test_compress_dir_delete_source_only_after_success(tmp_path):
    root = _source_tree(tmp_path)
    runner = FakeRunner(fail={"sub"})
    service, _ = _service(tmp_path, runner)

    result = service.compress_dir(root, delete_source=True)

    assert not (root / "a.txt").exists()
    assert (root / "sub").exists()
    assert result.succeeded == 1
    assert len(result.failures) == 1


def test_delete_source_rejects_failed_item(tmp_path):
    root = _source_tree(tmp_path)
    service, _ = _service(tmp_path, FakeRunner())
    item = CompressItemResult(
        source=root / "a.txt",
        target=root / "a.txt.7z",
        error="失败",
    )

    with pytest.raises(CompressError):
        service.delete_source(item)


def test_delete_source_rejects_skipped_item(tmp_path):
    root = _source_tree(tmp_path)
    service, _ = _service(tmp_path, FakeRunner())
    item = CompressItemResult(
        source=root / "a.txt",
        target=root / "a.txt.7z",
        skipped=True,
    )

    with pytest.raises(CompressError):
        service.delete_source(item)
