"""批量传输编排: 任务记录、并发调度与失败汇总.

CLI 与 SDK 共用这个入口:
- 单文件方法失败时直接抛异常, 保持单次操作的语义;
- 目录方法收集每个文件的失败, 继续处理其余文件.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from baidu_automation.adapters.baidu.download import DownloadResult
from baidu_automation.adapters.baidu.progress import (
    DownloadProgressCallback,
    ProgressCallback,
)
from baidu_automation.adapters.baidu.upload import UploadResult
from baidu_automation.core.config import Settings
from baidu_automation.core.exceptions import BaiduAutomationError, ConfigError
from baidu_automation.runtime import run_batch
from baidu_automation.services.download_service import DownloadService
from baidu_automation.services.file_service import FileService
from baidu_automation.services.upload_service import UploadService
from baidu_automation.tasks.manager import TaskManager
from baidu_automation.tasks.models import Task
from baidu_automation.tasks.states import TaskType

# 批量计划确定后的回调: (文件数, 并发数)
PlanCallback = Callable[[int, int], None]


@dataclass
class BatchItemResult:
    """单个文件的执行结果."""

    source: str
    target: str
    task: Task
    error: str | None = None
    upload: UploadResult | None = None
    download: DownloadResult | None = None

    @property
    def ok(self) -> bool:
        return self.error is None


@dataclass
class BatchResult:
    """批量执行汇总, 保持输入文件的顺序."""

    items: list[BatchItemResult] = field(default_factory=list)

    @property
    def total(self) -> int:
        return len(self.items)

    @property
    def failures(self) -> list[BatchItemResult]:
        return [item for item in self.items if not item.ok]

    @property
    def succeeded(self) -> int:
        return self.total - len(self.failures)


@dataclass
class _UploadItem:
    path: Path
    target: str
    task: Task


@dataclass
class _DownloadItem:
    remote: str
    target: Path
    task: Task


class BatchService:
    """带任务记录的传输编排.

    三个依赖按需传入: 只用上传时不必构造下载与文件服务.
    """

    def __init__(
        self,
        settings: Settings,
        tasks: TaskManager,
        *,
        upload: UploadService | None = None,
        download: DownloadService | None = None,
        files: FileService | None = None,
    ) -> None:
        self._settings = settings
        self._tasks = tasks
        self._upload = upload
        self._download = download
        self._files = files

    # --- 上传

    def upload_file(
        self,
        local_path: str | Path,
        remote_dir: str | None = None,
        *,
        name: str | None = None,
        overwrite: bool = False,
        progress: ProgressCallback | None = None,
    ) -> BatchItemResult:
        """上传单个文件并记录任务; 失败时抛异常."""
        upload = self._require_upload()
        path = Path(local_path).expanduser()
        target = upload.target_path(path, remote_dir, name)
        size = path.stat().st_size if path.is_file() else 0

        task = self._tasks.create(TaskType.UPLOAD, str(path), target, size=size)
        result = self.run_upload_task(
            task,
            path,
            remote_dir,
            name=name,
            overwrite=overwrite,
            progress=progress,
        )
        return BatchItemResult(source=str(path), target=target, task=task, upload=result)

    def run_upload_task(
        self,
        task: Task,
        local_path: str | Path,
        remote_dir: str | None = None,
        *,
        name: str | None = None,
        overwrite: bool = False,
        progress: ProgressCallback | None = None,
    ) -> UploadResult:
        """执行一个已创建的上传任务.

        HTTP 服务等调用方可以先返回任务 ID, 再在后台调用本方法;
        失败时任务会被标为 FAILED, 并继续抛出异常.
        """
        upload = self._require_upload()
        self._tasks.start(task)
        try:
            result = upload.upload_file(
                Path(local_path).expanduser(),
                remote_dir,
                name=name,
                overwrite=overwrite,
                progress=progress,
            )
        except BaiduAutomationError as exc:
            self._tasks.fail(task, str(exc))
            raise
        self._tasks.complete(task)
        return result

    def upload_dir(
        self,
        local_dir: str | Path,
        remote_dir: str | None = None,
        *,
        overwrite: bool = False,
        concurrency: int | None = None,
        progress: ProgressCallback | None = None,
        on_plan: PlanCallback | None = None,
    ) -> BatchResult:
        """递归上传目录, 保留相对目录结构."""
        upload = self._require_upload()
        root = Path(local_dir).expanduser()
        if not root.is_dir():
            raise ConfigError("本地目录不存在", detail=str(root))

        files = sorted(path for path in root.rglob("*") if path.is_file())
        if not files:
            return BatchResult()

        base_dir = remote_dir or self._settings.app_dir
        if not base_dir:
            raise ConfigError("未配置 BD_APP_NAME, 请用 --remote 指定上传目录")

        workers = concurrency or self._settings.max_concurrency
        items: list[_UploadItem] = []
        for path in files:
            relative = path.relative_to(root)
            sub_dir = relative.parent.as_posix()
            target_dir = base_dir.rstrip("/")
            if sub_dir != ".":
                target_dir = f"{target_dir}/{sub_dir}"
            target = f"{target_dir}/{path.name}"
            task = self._tasks.create(TaskType.UPLOAD, str(path), target, size=path.stat().st_size)
            items.append(_UploadItem(path, target, task))

        if on_plan is not None:
            on_plan(len(items), workers)

        def worker(item: _UploadItem) -> None:
            if self._tasks.is_cancelled(item.task):
                return
            self._tasks.start(item.task)
            try:
                upload.upload_file(
                    item.path,
                    str(PurePosixPath(item.target).parent),
                    name=PurePosixPath(item.target).name,
                    overwrite=overwrite,
                    progress=progress,
                )
            except BaiduAutomationError as exc:
                self._tasks.fail(item.task, str(exc))
                raise
            self._tasks.complete(item.task)

        results = run_batch(items, worker, max_workers=workers)
        return self._collect(
            items,
            results,
            lambda item: (str(item.path), item.target, item.task),
        )

    # --- 下载

    def download_file(
        self,
        remote_path: str,
        local_dir: str | Path | None = None,
        *,
        name: str | None = None,
        resume: bool = True,
        progress: DownloadProgressCallback | None = None,
    ) -> BatchItemResult:
        """下载单个文件并记录任务; 失败时抛异常."""
        download = self._require_download()
        local_path = download.local_path(remote_path, local_dir, name)

        task = self._tasks.create(TaskType.DOWNLOAD, remote_path, str(local_path), size=0)
        result = self.run_download_task(
            task,
            remote_path,
            local_dir,
            name=name,
            resume=resume,
            progress=progress,
        )
        return BatchItemResult(
            source=remote_path,
            target=str(result.local_path),
            task=task,
            download=result,
        )

    def run_download_task(
        self,
        task: Task,
        remote_path: str,
        local_dir: str | Path | None = None,
        *,
        name: str | None = None,
        resume: bool = True,
        progress: DownloadProgressCallback | None = None,
    ) -> DownloadResult:
        """执行一个已创建的下载任务; 失败时任务会被标为 FAILED."""
        download = self._require_download()
        self._tasks.start(task)
        try:
            result = download.download_file(
                remote_path,
                local_dir,
                name=name,
                resume=resume,
                progress=progress,
            )
        except BaiduAutomationError as exc:
            self._tasks.fail(task, str(exc))
            raise
        task.size = result.size
        self._tasks.complete(task, transferred=result.size)
        return result

    def download_dir(
        self,
        remote_dir: str,
        local_dir: str | Path,
        *,
        resume: bool = True,
        concurrency: int | None = None,
        progress: DownloadProgressCallback | None = None,
        on_plan: PlanCallback | None = None,
    ) -> BatchResult:
        """递归下载目录, 保留相对目录结构."""
        download = self._require_download()
        files_service = self._require_files()

        files = files_service.list_files(remote_dir)
        if not files:
            return BatchResult()

        workers = concurrency or self._settings.max_concurrency
        base = remote_dir.rstrip("/")
        local_root = Path(local_dir).expanduser()
        items: list[_DownloadItem] = []
        for entry in files:
            if entry.is_dir or not entry.path:
                continue
            relative = (
                entry.path[len(base) :].lstrip("/")
                if entry.path.startswith(base)
                else entry.path.lstrip("/")
            )
            target = local_root / relative
            task = self._tasks.create(TaskType.DOWNLOAD, entry.path, str(target), size=entry.size)
            items.append(_DownloadItem(entry.path, target, task))

        if not items:
            return BatchResult()

        if on_plan is not None:
            on_plan(len(items), workers)

        def worker(item: _DownloadItem) -> None:
            if self._tasks.is_cancelled(item.task):
                return
            self._tasks.start(item.task)
            try:
                download.download_file(
                    item.remote,
                    item.target.parent,
                    name=item.target.name,
                    resume=resume,
                    progress=progress,
                )
            except BaiduAutomationError as exc:
                self._tasks.fail(item.task, str(exc))
                raise
            self._tasks.complete(item.task, transferred=item.task.size)

        results = run_batch(items, worker, max_workers=workers)
        return self._collect(
            items,
            results,
            lambda item: (item.remote, str(item.target), item.task),
        )

    # --- 内部

    def _collect[T](
        self,
        items: list[T],
        results: list[tuple[T, Exception | None]],
        describe: Callable[[T], tuple[str, str, Task]],
    ) -> BatchResult:
        """按输入顺序汇总并发结果."""
        described = {id(item): describe(item) for item in items}
        by_task: dict[int, Exception | None] = {
            int(described[id(item)][2].id or 0): exc for item, exc in results
        }
        outcomes: list[BatchItemResult] = []
        for item in items:
            source, target, task = described[id(item)]
            exc = by_task.get(int(task.id or 0))
            outcomes.append(
                BatchItemResult(
                    source=source,
                    target=target,
                    task=task,
                    error=None if exc is None else str(exc),
                )
            )
        return BatchResult(outcomes)

    def _require_upload(self) -> UploadService:
        if self._upload is None:
            raise ConfigError("BatchService 未配置上传服务")
        return self._upload

    def _require_download(self) -> DownloadService:
        if self._download is None:
            raise ConfigError("BatchService 未配置下载服务")
        return self._download

    def _require_files(self) -> FileService:
        if self._files is None:
            raise ConfigError("BatchService 未配置文件服务")
        return self._files
