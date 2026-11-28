"""压缩上传流水线测试."""

from __future__ import annotations

from pathlib import Path

from baidu_automation.adapters.sevenzip import SevenZipCancelled, SevenZipResult
from baidu_automation.core.config import Settings
from baidu_automation.core.exceptions import BaiduAutomationError
from baidu_automation.services.batch_service import BatchItemResult
from baidu_automation.services.compress_pipeline import CompressPipelineService
from baidu_automation.services.compress_service import CompressService
from baidu_automation.storage.task_store import TaskStore
from baidu_automation.tasks.manager import TaskManager
from baidu_automation.tasks.models import Task
from baidu_automation.tasks.states import TaskType


class FakeRunner:
    def __init__(self, *, parts: int = 1, cancel: bool = False, fail: set[str] | None = None):
        self.parts = parts
        self.cancel = cancel
        self.fail = fail or set()
        self.calls: list[Path] = []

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
        self.calls.append(source_path)
        if progress is not None:
            progress(100.0)
        if self.cancel:
            raise SevenZipCancelled("压缩已取消")
        if should_cancel is not None and should_cancel():
            raise SevenZipCancelled("压缩已取消")
        if source_path.name in self.fail:
            raise BaiduAutomationError("模拟压缩失败")
        target_path.parent.mkdir(parents=True, exist_ok=True)
        target_path.write_bytes(b"archive")
        parts = [target_path]
        for index in range(1, self.parts):
            part = target_path.with_name(f"{target_path.name}.{index:03d}")
            part.write_bytes(b"part")
            parts.append(part)
        return SevenZipResult(target=target_path, parts=parts, command="7z a ...")


class FakeUploader:
    def __init__(self, *, fail: set[str] | None = None, raise_error: bool = False) -> None:
        self.fail = fail or set()
        self.raise_error = raise_error
        self.calls: list[Path] = []

    def upload_file(
        self,
        local_path: str | Path,
        remote_dir: str | None = None,
        *,
        name: str | None = None,
        overwrite: bool = False,
        progress=None,
    ) -> BatchItemResult:
        path = Path(local_path)
        self.calls.append(path)
        if self.raise_error:
            raise BaiduAutomationError("模拟上传异常")
        error = "模拟上传失败" if path.name in self.fail else None
        task = Task(
            type=TaskType.UPLOAD,
            source=str(path),
            target=f"{remote_dir or '/apps/demo'}/{path.name}",
            id=len(self.calls),
        )
        return BatchItemResult(
            source=str(path),
            target=task.target,
            task=task,
            error=error,
        )


def _source_tree(tmp_path: Path) -> Path:
    root = tmp_path / "src"
    root.mkdir()
    (root / "a.txt").write_text("aaa", encoding="utf-8")
    sub = root / "sub"
    sub.mkdir()
    (sub / "b.txt").write_text("bbbb", encoding="utf-8")
    return root


def _pipeline(
    tmp_path: Path,
    runner: FakeRunner,
    uploader: FakeUploader,
) -> CompressPipelineService:
    settings = Settings(user_config_dir=tmp_path, compress_format="7z", compress_level=5)
    manager = TaskManager(TaskStore(tmp_path / "tasks.db"))
    service = CompressService(settings, manager, runner=runner)
    return CompressPipelineService(service, uploader)


def test_pipeline_uploads_all_parts_and_deletes_source(tmp_path):
    root = _source_tree(tmp_path)
    runner = FakeRunner(parts=2)
    uploader = FakeUploader()
    pipeline = _pipeline(tmp_path, runner, uploader)

    result = pipeline.run(root, delete_source=True)

    assert result.total == 2
    assert result.succeeded == 2
    assert result.failures == []
    assert [path.name for path in uploader.calls] == [
        "a.txt.7z",
        "a.txt.7z.001",
        "sub.7z",
        "sub.7z.001",
    ]
    assert all(item.deleted_source for item in result.items)
    assert not (root / "a.txt").exists()
    assert not (root / "sub").exists()


def test_pipeline_keeps_source_when_upload_fails(tmp_path):
    root = _source_tree(tmp_path)
    runner = FakeRunner(parts=2)
    uploader = FakeUploader(fail={"a.txt.7z.001"})
    pipeline = _pipeline(tmp_path, runner, uploader)

    result = pipeline.run(root, delete_source=True)

    assert result.succeeded == 1
    assert len(result.failures) == 1
    assert result.failures[0].source.name == "a.txt"
    assert (root / "a.txt").exists()
    assert not (root / "sub").exists()


def test_pipeline_keeps_source_for_skipped_item(tmp_path):
    root = _source_tree(tmp_path)
    (root / "a.txt.7z").write_bytes(b"old")
    runner = FakeRunner()
    uploader = FakeUploader()
    pipeline = _pipeline(tmp_path, runner, uploader)

    result = pipeline.run(root, delete_source=True)

    assert result.skipped == 1
    assert (root / "a.txt").exists()
    assert (root / "a.txt.7z").exists()
    assert "a.txt.7z" in [path.name for path in uploader.calls]


def test_pipeline_cancel_skips_uploads(tmp_path):
    root = _source_tree(tmp_path)
    runner = FakeRunner(cancel=True)
    uploader = FakeUploader()
    pipeline = _pipeline(tmp_path, runner, uploader)

    result = pipeline.run(root)

    assert result.cancelled is True
    assert uploader.calls == []
    assert (root / "a.txt").exists()


def test_pipeline_upload_exception_marks_item_failed(tmp_path):
    root = _source_tree(tmp_path)
    runner = FakeRunner()
    uploader = FakeUploader(raise_error=True)
    pipeline = _pipeline(tmp_path, runner, uploader)

    result = pipeline.run(root, delete_source=True)

    assert result.total == 2
    assert result.failures
    assert (root / "a.txt").exists()
    assert (root / "sub").exists()


def test_pipeline_compression_failure_is_not_uploaded(tmp_path):
    root = _source_tree(tmp_path)
    runner = FakeRunner(fail={"a.txt"})
    uploader = FakeUploader()
    pipeline = _pipeline(tmp_path, runner, uploader)

    result = pipeline.run(root)

    assert result.total == 2
    assert result.succeeded == 1
    assert [path.name for path in uploader.calls] == ["sub.7z"]
    assert (root / "a.txt").exists()
