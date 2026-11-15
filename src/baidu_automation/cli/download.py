"""download 命令组: 文件与目录下载, 任务记录与并发控制."""

from __future__ import annotations

import sys
from pathlib import Path

import typer

from baidu_automation.adapters.baidu.progress import DownloadProgress
from baidu_automation.cli.deps import (
    build_client,
    build_tasks,
    current_settings,
    emit_json,
    format_bytes,
    run_batch,
)
from baidu_automation.core.exceptions import BaiduAutomationError
from baidu_automation.services.download_service import DownloadService
from baidu_automation.services.file_service import FileService
from baidu_automation.tasks.models import Task
from baidu_automation.tasks.states import TaskType

download_app = typer.Typer(help="下载文件与目录", no_args_is_help=True)


def _progress_printer(progress: DownloadProgress) -> None:
    if not sys.stdout.isatty():
        return
    if progress.total_bytes:
        typer.echo(f"\r  {progress.percent:5.1f}%", nl=False)
    else:
        typer.echo(f"\r  {format_bytes(progress.downloaded_bytes)}", nl=False)


@download_app.command("file")
def download_file(
    ctx: typer.Context,
    remote: str = typer.Argument(..., help="远端文件绝对路径"),
    local: str = typer.Option(None, "--local", "-l", help="本地目录, 默认当前目录"),
    name: str = typer.Option(None, "--name", help="本地文件名, 默认同名"),
    no_resume: bool = typer.Option(False, "--no-resume", help="不续传, 从头下载"),
    json_out: bool = typer.Option(False, "--json", help="以 JSON 输出结果"),
) -> None:
    """下载单个文件."""
    settings = current_settings(ctx)
    manager = build_tasks(settings, recover=True)

    with build_client(settings) as client:
        service = DownloadService(client)
        local_path = service.local_path(remote, local, name)
        task = manager.create(TaskType.DOWNLOAD, remote, str(local_path), size=0)
        manager.start(task)
        try:
            result = service.download_file(
                remote,
                local,
                name=name,
                resume=not no_resume,
                progress=_progress_printer,
            )
        except BaiduAutomationError as exc:
            manager.fail(task, str(exc))
            raise
        task.size = result.size
        manager.complete(task, transferred=result.size)

    if json_out:
        emit_json({"task": task.to_dict(), "local_path": str(result.local_path)})
        return

    if sys.stdout.isatty():
        typer.echo()
    typer.echo(f"下载完成: {result.local_path}")
    typer.echo(f"  大小 {format_bytes(result.size)}")
    if result.resumed_from:
        typer.echo(f"  从 {format_bytes(result.resumed_from)} 处续传")
    if result.attempts > 1:
        typer.echo(f"  重试 {result.attempts - 1} 次后成功")
    typer.echo(f"  任务 #{task.id}")


@download_app.command("dir")
def download_dir(
    ctx: typer.Context,
    remote: str = typer.Argument(..., help="远端目录绝对路径"),
    local: str = typer.Option(..., "--local", "-l", help="本地目录"),
    no_resume: bool = typer.Option(False, "--no-resume", help="不续传, 从头下载"),
    concurrency: int = typer.Option(None, "--concurrency", "-c", help="并发数, 默认取配置"),
    json_out: bool = typer.Option(False, "--json", help="以 JSON 输出结果"),
) -> None:
    """递归下载目录."""
    settings = current_settings(ctx)
    manager = build_tasks(settings, recover=True)
    workers = concurrency or settings.max_concurrency

    with build_client(settings) as client:
        service = DownloadService(client)
        files = FileService(client).list_files(remote)
        base = remote.rstrip("/")
        if not files:
            typer.echo("目录下没有可下载的文件")
            return

        items: list[tuple[str, Path, Task]] = []
        for entry in files:
            relative = (
                entry.path[len(base) :].lstrip("/")
                if entry.path.startswith(base)
                else entry.path.lstrip("/")
            )
            target = Path(local).expanduser() / relative
            task = manager.create(TaskType.DOWNLOAD, entry.path, str(target), size=entry.size)
            items.append((entry.path, target, task))

        def worker(item: tuple[str, Path, Task]) -> None:
            remote_path, target, task = item
            if manager.is_cancelled(task):
                return
            manager.start(task)
            try:
                service.download_file(
                    remote_path,
                    target.parent,
                    name=target.name,
                    resume=not no_resume,
                )
            except BaiduAutomationError as exc:
                manager.fail(task, str(exc))
                raise
            manager.complete(task, transferred=task.size)

        typer.echo(f"开始下载 {len(items)} 个文件, 并发 {workers}")
        results = run_batch(items, worker, max_workers=workers)

    failures = [(item[0], exc) for item, exc in results if exc is not None]
    succeeded = len(results) - len(failures)

    if json_out:
        emit_json(
            {
                "total": len(items),
                "succeeded": succeeded,
                "failed": len(failures),
                "failures": [{"path": path, "error": str(exc)} for path, exc in failures],
            }
        )
    else:
        typer.echo(f"下载完成: {succeeded} 个文件, 失败 {len(failures)}")
        for path, exc in failures:
            typer.echo(f"  - {path}: {exc}")

    if failures:
        raise typer.Exit(code=1)
