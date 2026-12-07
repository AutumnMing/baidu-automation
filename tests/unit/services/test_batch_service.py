"""批量服务测试: 任务记录、相对路径与失败汇总."""

from __future__ import annotations

from pathlib import Path, PurePosixPath
from typing import Any

import pytest

from baidu_automation.adapters.baidu.download import DownloadResult
from baidu_automation.adapters.baidu.models import FileEntry
from baidu_automation.adapters.baidu.upload import UploadResult
from baidu_automation.core.config import Settings
from baidu_automation.core.exceptions import ConfigError, UploadCancelledError, UploadError
from baidu_automation.services.batch_service import BatchService
from baidu_automation.storage.task_store import TaskStore
from baidu_automation.tasks.manager import TaskManager
from baidu_automation.tasks.states import TaskStatus, TaskType


class FakeUpload:
    def __init__(
        self, *, fail_on: set[str] | None = None, skip_on: set[str] | None = None
    ) -> None:
        self.calls: list[tuple] = []
        self.fail_on = fail_on or set()
        self.skip_on = skip_on or set()

    def target_path(self, local, remote_dir=None, name=None):
        return f"{remote_dir or '/apps/demo'}/{name or Path(local).name}"

    def upload_file(
        self,
        local,
        remote_dir=None,
        *,
        name=None,
        overwrite=False,
        skip_existing=False,
        progress=None,
        is_cancelled=None,
        resume=True,
        chunk_concurrency=None,
    ):
        self.calls.append((str(local), remote_dir, name, overwrite))
        if is_cancelled is not None and is_cancelled():
            raise UploadCancelledError("上传任务已取消")
        if str(local) in self.fail_on:
            raise UploadError("上传失败")
        filename = name or Path(local).name
        if skip_existing and str(local) in self.skip_on:
            return UploadResult(
                path=f"{remote_dir or '/apps/demo'}/{filename}",
                size=10,
                part_count=0,
                fs_id=1,
                skipped=True,
            )
        return UploadResult(
            path=f"{remote_dir or '/apps/demo'}/{filename}",
            size=10,
            part_count=1,
            fs_id=1,
        )


class FakeDownload:
    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def local_path(self, remote, local_dir=None, name=None):
        return Path(local_dir or ".") / (name or PurePosixPath(remote).name)

    def download_file(
        self, remote, local=None, *, name=None, resume=True, progress=None, is_cancelled=None
    ):
        self.calls.append((remote, local, name, resume))
        target = Path(local or ".") / (name or PurePosixPath(remote).name)
        return DownloadResult(path=remote, local_path=target, size=100)


class FakeFiles:
    def __init__(self, entries: list[FileEntry] | None = None) -> None:
        self.entries = entries or []

    def list_files(self, remote_dir):
        return self.entries


def _service(
    tmp_path: Path,
    **overrides: Any,
) -> tuple[BatchService, TaskManager]:
    settings = Settings(app_name="demo", max_concurrency=2)
    manager = TaskManager(TaskStore(tmp_path / "tasks.db"))
    deps: dict[str, Any] = {
        "upload": FakeUpload(),
        "download": FakeDownload(),
        "files": FakeFiles(),
    }
    deps.update(overrides)
    return BatchService(settings, manager, **deps), manager


def test_upload_file_records_completed_task(tmp_path):
    service, manager = _service(tmp_path)
    local = tmp_path / "a.txt"
    local.write_bytes(b"data")

    item = service.upload_file(local)

    assert item.ok
    assert item.upload is not None
    assert item.target == "/apps/demo/a.txt"
    assert item.task.status == TaskStatus.COMPLETED
    assert manager.list_tasks()[0].status == TaskStatus.COMPLETED


def test_upload_file_failure_marks_task_and_raises(tmp_path):
    local = tmp_path / "a.txt"
    local.write_bytes(b"data")
    service, manager = _service(tmp_path, upload=FakeUpload(fail_on={str(local)}))

    with pytest.raises(UploadError):
        service.upload_file(local)

    assert manager.list_tasks()[0].status == TaskStatus.FAILED


def test_run_upload_task_cancelled_marks_task_cancelled(tmp_path):
    local = tmp_path / "a.txt"
    local.write_bytes(b"data")
    service, manager = _service(tmp_path)
    task = manager.create(TaskType.UPLOAD, str(local), "/apps/demo/a.txt", size=4)
    assert task.id is not None
    manager.cancel_event(task.id).set()

    with pytest.raises(UploadCancelledError):
        service.run_upload_task(task, local)

    assert manager.get(task.id).status == TaskStatus.CANCELLED


def test_upload_dir_counts_skipped_files(tmp_path):
    root = tmp_path / "src"
    root.mkdir()
    a = root / "a.txt"
    b = root / "b.txt"
    a.write_bytes(b"1")
    b.write_bytes(b"2")

    service, _ = _service(tmp_path, upload=FakeUpload(skip_on={str(a)}))

    outcome = service.upload_dir(root, skip_existing=True)

    assert outcome.total == 2
    assert outcome.succeeded == 2
    assert outcome.skipped == 1
    assert outcome.failures == []


def test_upload_dir_keeps_structure_and_collects_failure(tmp_path):
    root = tmp_path / "src"
    (root / "sub").mkdir(parents=True)
    good = root / "good.txt"
    bad = root / "sub" / "bad.txt"
    good.write_bytes(b"1")
    bad.write_bytes(b"2")

    service, manager = _service(tmp_path, upload=FakeUpload(fail_on={str(bad)}))

    outcome = service.upload_dir(root)

    assert outcome.total == 2
    assert outcome.succeeded == 1
    assert [item.source for item in outcome.failures] == [str(bad)]
    targets = {item.source: item.target for item in outcome.items}
    assert targets[str(good)] == "/apps/demo/good.txt"
    assert targets[str(bad)] == "/apps/demo/sub/bad.txt"
    statuses = {task.source: task.status for task in manager.list_tasks()}
    assert statuses[str(good)] == TaskStatus.COMPLETED
    assert statuses[str(bad)] == TaskStatus.FAILED


def test_upload_dir_empty_returns_empty_result(tmp_path):
    root = tmp_path / "empty"
    root.mkdir()
    service, _ = _service(tmp_path)

    outcome = service.upload_dir(root)

    assert outcome.total == 0
    assert outcome.failures == []


def test_upload_dir_requires_target_dir(tmp_path):
    root = tmp_path / "src"
    root.mkdir()
    (root / "a.txt").write_bytes(b"1")
    manager = TaskManager(TaskStore(tmp_path / "tasks.db"))
    service = BatchService(
        Settings(app_name=None),
        manager,
        upload=FakeUpload(),  # type: ignore[arg-type]
    )

    with pytest.raises(ConfigError):
        service.upload_dir(root)


def test_download_file_records_completed_task(tmp_path):
    service, manager = _service(tmp_path)

    item = service.download_file("/apps/demo/a.bin", tmp_path)

    assert item.ok
    assert item.download is not None
    assert item.target == str(tmp_path / "a.bin")
    assert item.task.status == TaskStatus.COMPLETED
    assert item.task.size == 100
    assert item.task.transferred == 100
    assert manager.list_tasks()[0].status == TaskStatus.COMPLETED


def test_download_dir_records_each_file(tmp_path):
    entries = [
        FileEntry(fs_id=1, path="/apps/demo/a.txt", server_filename="a.txt", size=10),
        FileEntry(fs_id=2, path="/apps/demo/sub/b.txt", server_filename="b.txt", size=20),
    ]
    service, manager = _service(tmp_path, files=FakeFiles(entries))

    outcome = service.download_dir("/apps/demo", tmp_path / "out")

    assert outcome.total == 2
    assert outcome.succeeded == 2
    assert {item.target for item in outcome.items} == {
        str(tmp_path / "out" / "a.txt"),
        str(tmp_path / "out" / "sub" / "b.txt"),
    }
    assert all(task.status == TaskStatus.COMPLETED for task in manager.list_tasks())


def test_download_dir_skips_directories(tmp_path):
    entries = [
        FileEntry(fs_id=1, path="/apps/demo/sub", server_filename="sub", isdir=1),
        FileEntry(fs_id=2, path="/apps/demo/a.txt", server_filename="a.txt", size=10),
    ]
    service, _ = _service(tmp_path, files=FakeFiles(entries))

    outcome = service.download_dir("/apps/demo", tmp_path / "out")

    assert outcome.total == 1
    assert outcome.items[0].source == "/apps/demo/a.txt"


def test_missing_upload_service_raises(tmp_path):
    manager = TaskManager(TaskStore(tmp_path / "tasks.db"))
    service = BatchService(Settings(), manager)

    with pytest.raises(ConfigError):
        service.upload_file(tmp_path / "a.txt")


def test_missing_download_service_raises(tmp_path):
    manager = TaskManager(TaskStore(tmp_path / "tasks.db"))
    service = BatchService(Settings(), manager)

    with pytest.raises(ConfigError):
        service.download_file("/apps/demo/a.bin", tmp_path)


def test_run_download_task_marks_cancelled_on_cancel_error(tmp_path):
    from baidu_automation.core.exceptions import DownloadCancelledError

    class CancellingDownloadService(FakeDownload):
        def download_file(
            self, remote, local=None, *, name=None, resume=True, progress=None, is_cancelled=None
        ):
            raise DownloadCancelledError("下载已取消")

    service, manager = _service(tmp_path, download=CancellingDownloadService())
    task = manager.create(TaskType.DOWNLOAD, "/apps/demo/a.bin", str(tmp_path / "a.bin"))

    with pytest.raises(DownloadCancelledError):
        service.run_download_task(task, "/apps/demo/a.bin", tmp_path)

    saved = manager.get(int(task.id or 0))
    assert saved.status == TaskStatus.CANCELLED


def test_track_download_progress_persists_transferred_bytes(tmp_path):
    from baidu_automation.adapters.baidu.progress import DownloadProgress

    service, manager = _service(tmp_path)
    task = manager.create(TaskType.DOWNLOAD, "/apps/demo/a.bin", str(tmp_path / "a.bin"))
    manager.start(task)
    seen: list[int] = []

    cb = service._track_download_progress(
        task, lambda ev: seen.append(ev.downloaded_bytes), min_bytes=5, min_interval=60.0
    )
    cb(DownloadProgress("a.bin", 3, 10))
    assert manager.get(int(task.id or 0)).transferred == 0
    cb(DownloadProgress("a.bin", 6, 10))
    assert manager.get(int(task.id or 0)).transferred == 6
    assert manager.get(int(task.id or 0)).size == 10
    assert seen == [3, 6]
