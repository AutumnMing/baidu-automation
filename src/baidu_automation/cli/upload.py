"""upload 命令组: 文件与目录上传, 任务记录与并发控制."""

from __future__ import annotations

import sys
from pathlib import Path, PurePosixPath

import typer

from baidu_automation.adapters.baidu.progress import UploadProgress
from baidu_automation.cli.deps import (
    build_client,
    build_tasks,
    current_settings,
    emit_json,
    format_bytes,
    run_batch,
)
from baidu_automation.core.exceptions import BaiduAutomationError, ConfigError
from baidu_automation.services.upload_service import UploadService
from baidu_automation.tasks.models import Task
from baidu_automation.tasks.states import TaskType

upload_app = typer.Typer(help="上传文件与目录", no_args_is_help=True)


def _progress_printer(progress: UploadProgress) -> None:
    if not sys.stdout.isatty():
        return
    typer.echo(
        f"\r  {progress.percent:5.1f}%  {progress.part_index}/{progress.part_total}",
        nl=False,
    )


@upload_app.command("file")
def upload_file(
    ctx: typer.Context,
    local: Path = typer.Argument(..., help="本地文件路径"),
    remote: str = typer.Option(None, "--remote", "-r", help="远端目录, 默认应用目录"),
    name: str = typer.Option(None, "--name", help="远端文件名, 默认同名"),
    overwrite: bool = typer.Option(False, "--overwrite", help="覆盖同名文件"),
    json_out: bool = typer.Option(False, "--json", help="以 JSON 输出结果"),
) -> None:
    """上传单个文件."""
    settings = current_settings(ctx)
    manager = build_tasks(settings, recover=True)
    with build_client(settings) as client:
        service = UploadService(client)
        target = service.target_path(local, remote, name)
        size = local.stat().st_size if local.is_file() else 0

        task = manager.create(TaskType.UPLOAD, str(local), target, size=size)
        manager.start(task)
        try:
            result = service.upload_file(
                local,
                remote,
                name=name,
                overwrite=overwrite,
                progress=_progress_printer,
            )
        except BaiduAutomationError as exc:
            manager.fail(task, str(exc))
            raise
        manager.complete(task)

    if json_out:
        emit_json({"task": task.to_dict(), "path": result.path, "size": result.size})
        return

    if sys.stdout.isatty():
        typer.echo()
    typer.echo(f"上传完成: {result.path}")
    typer.echo(
        f"  大小 {format_bytes(result.size)}  分片 {result.part_count}  fs_id {result.fs_id}"
    )
    typer.echo(f"  任务 #{task.id}")


@upload_app.command("dir")
def upload_dir(
    ctx: typer.Context,
    local: Path = typer.Argument(..., help="本地目录路径"),
    remote: str = typer.Option(None, "--remote", "-r", help="远端根目录, 默认应用目录"),
    overwrite: bool = typer.Option(False, "--overwrite", help="覆盖同名文件"),
    concurrency: int = typer.Option(None, "--concurrency", "-c", help="并发数, 默认取配置"),
    json_out: bool = typer.Option(False, "--json", help="以 JSON 输出结果"),
) -> None:
    """递归上传目录下的所有文件."""
    settings = current_settings(ctx)
    root = Path(local).expanduser()
    if not root.is_dir():
        raise ConfigError("本地目录不存在", detail=str(root))

    files = sorted(path for path in root.rglob("*") if path.is_file())
    if not files:
        typer.echo("目录下没有可上传的文件")
        return

    manager = build_tasks(settings, recover=True)
    workers = concurrency or settings.max_concurrency

    with build_client(settings) as client:
        service = UploadService(client)
        base_dir = remote or settings.app_dir
        if not base_dir:
            raise ConfigError("未配置 BD_APP_NAME, 请用 --remote 指定上传目录")

        items: list[tuple[Path, str, Task]] = []
        for path in files:
            relative = path.relative_to(root)
            sub_dir = relative.parent.as_posix()
            target_dir = base_dir.rstrip("/")
            if sub_dir != ".":
                target_dir = f"{target_dir}/{sub_dir}"
            target = f"{target_dir}/{path.name}"
            task = manager.create(TaskType.UPLOAD, str(path), target, size=path.stat().st_size)
            items.append((path, target, task))

        def worker(item: tuple[Path, str, Task]) -> None:
            path, target, task = item
            if manager.is_cancelled(task):
                return
            manager.start(task)
            try:
                service.upload_file(
                    path,
                    str(PurePosixPath(target).parent),
                    name=PurePosixPath(target).name,
                    overwrite=overwrite,
                )
            except BaiduAutomationError as exc:
                manager.fail(task, str(exc))
                raise
            manager.complete(task)

        typer.echo(f"开始上传 {len(items)} 个文件, 并发 {workers}")
        results = run_batch(items, worker, max_workers=workers)

    failures = [(item[0], exc) for item, exc in results if exc is not None]
    succeeded = len(results) - len(failures)

    if json_out:
        emit_json(
            {
                "total": len(items),
                "succeeded": succeeded,
                "failed": len(failures),
                "failures": [{"path": str(path), "error": str(exc)} for path, exc in failures],
            }
        )
    else:
        typer.echo(f"完成: 成功 {succeeded}, 失败 {len(failures)}")
        for path, exc in failures:
            typer.echo(f"  - {path}: {exc}")

    if failures:
        raise typer.Exit(code=1)
