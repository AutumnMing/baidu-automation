"""后台传输执行.

HTTP 请求只负责创建任务并返回 ID; 实际传输在线程池中执行,
进度与状态仍写入账户级 SQLite 任务库.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from baidu_automation.adapters.baidu.client import BaiduClient
from baidu_automation.core.config import Settings, resolve_account
from baidu_automation.core.exceptions import BaiduAutomationError
from baidu_automation.core.logging import get_logger
from baidu_automation.runtime import build_tasks
from baidu_automation.sdk import Baidu
from baidu_automation.server.models import DownloadDirCreated, DownloadDirRequest, TransferRequest
from baidu_automation.services.download_service import DownloadService
from baidu_automation.services.upload_service import UploadService
from baidu_automation.tasks.states import TaskType

logger = get_logger()


class TransferRunner:
    """为传输请求创建任务记录并异步执行."""

    def __init__(self, max_workers: int = 4) -> None:
        self._pool = ThreadPoolExecutor(max_workers=max_workers)

    def submit(
        self,
        base_settings: Settings,
        account: str | None,
        job: TransferRequest,
    ) -> int:
        """创建 PENDING 任务并提交执行, 返回任务 ID."""
        settings = base_settings.with_account(resolve_account(account, base_settings))
        manager = build_tasks(settings)
        if job.type == "upload":
            task = manager.create(
                TaskType.UPLOAD,
                str(job.local_path),
                self._upload_target(settings, job),
                size=self._local_size(job.local_path),
            )
        else:
            task = manager.create(
                TaskType.DOWNLOAD,
                str(job.remote_path),
                self._download_target(settings, job),
                size=0,
            )
        task_id = int(task.id or 0)
        self._pool.submit(self._run, settings, task_id, job)
        return task_id

    def submit_download_dir(
        self,
        base_settings: Settings,
        account: str | None,
        job: DownloadDirRequest,
    ) -> DownloadDirCreated:
        """列出目录文件并创建下载任务, 异步批量执行."""
        settings = base_settings.with_account(resolve_account(account, base_settings))
        base = job.remote_dir.rstrip("/")
        local_root = Path(job.local_dir).expanduser()
        task_specs: list[tuple[int, str, Path]] = []

        with Baidu.from_settings(settings) as bd:
            entries = bd.files.list_files(job.remote_dir)
            for entry in entries:
                if entry.is_dir or not entry.path:
                    continue
                relative = (
                    entry.path[len(base) :].lstrip("/")
                    if entry.path.startswith(base)
                    else entry.path.lstrip("/")
                )
                target = local_root / relative
                task = bd.tasks.create(
                    TaskType.DOWNLOAD, entry.path, str(target), size=entry.size
                )
                task_id = int(task.id or 0)
                task_specs.append((task_id, entry.path, target))

        for task_id, remote_path, target in task_specs:
            item_job = TransferRequest(
                type="download",
                remote_path=remote_path,
                local_dir=str(target.parent),
                name=target.name,
                resume=job.resume,
            )
            self._pool.submit(self._run, settings, task_id, item_job)

        return DownloadDirCreated(
            total=len(task_specs),
            task_ids=[spec[0] for spec in task_specs],
        )

    def close(self) -> None:
        self._pool.shutdown(wait=False)

    # --- 内部

    def _run(self, settings: Settings, task_id: int, job: TransferRequest) -> None:
        try:
            with Baidu.from_settings(settings) as bd:
                task = bd.tasks.get(task_id)
                if job.type == "upload":
                    bd.batches.run_upload_task(
                        task,
                        job.local_path or "",
                        job.remote_dir,
                        name=job.name,
                        overwrite=job.overwrite,
                    )
                else:
                    bd.batches.run_download_task(
                        task,
                        job.remote_path or "",
                        job.local_dir,
                        name=job.name,
                        resume=job.resume,
                    )
        except BaiduAutomationError as exc:
            # run_*_task 已把任务标为 FAILED, 这里只记录原因
            logger.warning("后台传输失败 task={} error={}", task_id, exc)
        except Exception:  # noqa: BLE001 - 后台线程需要兜底记录
            logger.exception("后台传输异常 task={}", task_id)

    def _upload_target(self, settings: Settings, job: TransferRequest) -> str:
        client = BaiduClient(settings)
        try:
            return UploadService(client).target_path(job.local_path or "", job.remote_dir, job.name)
        finally:
            client.close()

    def _download_target(self, settings: Settings, job: TransferRequest) -> str:
        client = BaiduClient(settings)
        try:
            return str(
                DownloadService(client).local_path(job.remote_path or "", job.local_dir, job.name)
            )
        finally:
            client.close()

    @staticmethod
    def _local_size(local_path: str | None) -> int:
        if not local_path:
            return 0
        path = Path(local_path).expanduser()
        return path.stat().st_size if path.is_file() else 0
