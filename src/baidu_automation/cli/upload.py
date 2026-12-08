"""upload 命令组: 文件与目录上传.

业务编排与任务记录在 BatchService; 这里只处理参数和输出.
"""

from __future__ import annotations

import sys
import threading
import time
from pathlib import Path

import typer

from baidu_automation.adapters.baidu.progress import UploadProgress
from baidu_automation.cli.deps import (
    bind_json,
    build_client,
    build_tasks,
    current_settings,
    emit_json,
    format_bytes,
    json_active,
)
from baidu_automation.core.exceptions import ConfigError
from baidu_automation.services.batch_service import BatchService
from baidu_automation.services.upload_service import UploadService

upload_app = typer.Typer(help="上传文件与目录", no_args_is_help=True)


def _progress_printer(progress: UploadProgress) -> None:
    # JSON 模式要求 stdout 只包含结构体, 进度条写到 stderr 会与日志混杂, 直接跳过
    if json_active() or not sys.stdout.isatty():
        return
    typer.echo(
        f"\r  {progress.percent:5.1f}%  {progress.part_index}/{progress.part_total}",
        nl=False,
    )


class _DirUploadProgress:
    """并发目录上传时聚合多文件进度, 避免终端输出互相踩踏."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._by_file: dict[str, tuple[int, int]] = {}
        self._total_files = 0
        self._started_at = time.monotonic()
        self._last_render = 0.0

    def set_total_files(self, count: int) -> None:
        with self._lock:
            self._total_files = count

    def __call__(self, event: UploadProgress) -> None:
        if json_active() or not sys.stdout.isatty():
            return
        now = time.monotonic()
        with self._lock:
            self._by_file[event.filename] = (event.uploaded_bytes, event.total_bytes)
            if now - self._last_render < 0.2 and event.uploaded_bytes < event.total_bytes:
                return
            self._last_render = now
            uploaded = sum(item[0] for item in self._by_file.values())
            known_total = sum(item[1] for item in self._by_file.values())
            done_files = sum(1 for u, t in self._by_file.values() if t > 0 and u >= t)
            elapsed = max(0.001, now - self._started_at)
            speed = int(uploaded / elapsed)
            total_files = self._total_files or len(self._by_file)

        if known_total > 0:
            pct = min(100.0, uploaded / known_total * 100)
            line = (
                f"\r  [{done_files}/{total_files}] {pct:5.1f}% "
                f"({format_bytes(uploaded)}/{format_bytes(known_total)}, {format_bytes(speed)}/s)"
            )
        else:
            line = f"\r  [{done_files}/{total_files}] {format_bytes(uploaded)} ({format_bytes(speed)}/s)"
        typer.echo(line, nl=False)


@upload_app.command("file")
def upload_file(
    ctx: typer.Context,
    local: Path = typer.Argument(..., help="本地文件路径"),
    remote: str = typer.Option(None, "--remote", "-r", help="远端目录, 默认应用目录"),
    name: str = typer.Option(None, "--name", help="远端文件名, 默认同名"),
    overwrite: bool = typer.Option(False, "--overwrite", help="覆盖同名文件"),
    skip_existing: bool = typer.Option(
        False, "--skip-existing", help="远端存在同大小/MD5 文件时跳过"
    ),
    no_resume: bool = typer.Option(False, "--no-resume", help="不续传, 从头上传"),
    json_out: bool = typer.Option(False, "--json", help="以 JSON 输出结果"),
) -> None:
    """上传单个文件."""
    bind_json(json_out)
    settings = current_settings(ctx)
    manager = build_tasks(settings, recover=True)
    with build_client(settings) as client:
        service = BatchService(settings, manager, upload=UploadService(client))
        item = service.upload_file(
            local,
            remote,
            name=name,
            overwrite=overwrite,
            skip_existing=skip_existing,
            resume=not no_resume,
            progress=_progress_printer,
        )

    result = item.upload
    assert result is not None
    if json_out:
        emit_json(
            {
                "task": item.task.to_dict(),
                "path": result.path,
                "size": result.size,
                "skipped": result.skipped,
            }
        )
        return

    if sys.stdout.isatty() and not result.skipped:
        typer.echo()
    if result.skipped:
        typer.echo(f"已跳过(远端存在相同文件): {result.path}")
    else:
        typer.echo(f"上传完成: {result.path}")
    typer.echo(
        f"  大小 {format_bytes(result.size)}  分片 {result.part_count}  fs_id {result.fs_id}"
    )
    typer.echo(f"  任务 #{item.task.id}")


@upload_app.command("dir")
def upload_dir(
    ctx: typer.Context,
    local: Path = typer.Argument(..., help="本地目录路径"),
    remote: str = typer.Option(None, "--remote", "-r", help="远端根目录, 默认应用目录"),
    overwrite: bool = typer.Option(False, "--overwrite", help="覆盖同名文件"),
    skip_existing: bool = typer.Option(
        False, "--skip-existing", help="远端存在同大小/MD5 文件时跳过"
    ),
    no_resume: bool = typer.Option(False, "--no-resume", help="不续传, 从头上传"),
    concurrency: int = typer.Option(None, "--concurrency", "-c", help="并发数, 默认取配置"),
    json_out: bool = typer.Option(False, "--json", help="以 JSON 输出结果"),
) -> None:
    """递归上传目录下的所有文件."""
    bind_json(json_out)
    settings = current_settings(ctx)
    root = Path(local).expanduser()
    if not root.is_dir():
        raise ConfigError("本地目录不存在", detail=str(root))

    dir_progress = _DirUploadProgress()

    def _on_plan(count: int, workers: int) -> None:
        dir_progress.set_total_files(count)
        typer.echo(f"开始上传 {count} 个文件, 并发 {workers}", err=json_active())

    manager = build_tasks(settings, recover=True)
    with build_client(settings) as client:
        service = BatchService(settings, manager, upload=UploadService(client))
        outcome = service.upload_dir(
            root,
            remote,
            overwrite=overwrite,
            skip_existing=skip_existing,
            resume=not no_resume,
            concurrency=concurrency,
            progress=dir_progress,
            on_plan=_on_plan,
        )

    if outcome.total == 0:
        if json_out:
            emit_json({"total": 0, "succeeded": 0, "failed": 0, "failures": []})
        else:
            typer.echo("目录下没有可上传的文件")
        return

    failures = outcome.failures
    if json_out:
        emit_json(
            {
                "total": outcome.total,
                "succeeded": outcome.succeeded,
                "skipped": outcome.skipped,
                "failed": len(failures),
                "failures": [{"path": item.source, "error": item.error} for item in failures],
            }
        )
    else:
        if sys.stdout.isatty():
            typer.echo()
        if outcome.skipped > 0:
            typer.echo(
                f"完成: 成功 {outcome.succeeded - outcome.skipped}, "
                f"跳过 {outcome.skipped}, 失败 {len(failures)}"
            )
        else:
            typer.echo(f"完成: 成功 {outcome.succeeded}, 失败 {len(failures)}")
        for item in failures:
            typer.echo(f"  - {item.source}: {item.error}")

    if failures:
        raise typer.Exit(code=1)
