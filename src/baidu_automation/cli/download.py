"""download 命令组: 文件与目录下载.

业务编排与任务记录在 BatchService; 这里只处理参数和输出.
"""

from __future__ import annotations

import sys

import typer

from baidu_automation.adapters.baidu.progress import DownloadProgress
from baidu_automation.cli.deps import (
    bind_json,
    build_client,
    build_tasks,
    current_settings,
    emit_json,
    format_bytes,
    json_active,
)
from baidu_automation.services.batch_service import BatchService
from baidu_automation.services.download_service import DownloadService
from baidu_automation.services.file_service import FileService

download_app = typer.Typer(help="下载文件与目录", no_args_is_help=True)


def _progress_printer(progress: DownloadProgress) -> None:
    # JSON 模式要求 stdout 只包含结构体, 进度条写到 stderr 会与日志混杂, 直接跳过
    if json_active() or not sys.stdout.isatty():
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
    bind_json(json_out)
    settings = current_settings(ctx)
    manager = build_tasks(settings, recover=True)
    with build_client(settings) as client:
        service = BatchService(
            settings,
            manager,
            download=DownloadService(client),
            files=FileService(client),
        )
        item = service.download_file(
            remote,
            local,
            name=name,
            resume=not no_resume,
            progress=_progress_printer,
        )

    result = item.download
    assert result is not None
    if json_out:
        emit_json({"task": item.task.to_dict(), "local_path": item.target})
        return

    if sys.stdout.isatty():
        typer.echo()
    typer.echo(f"下载完成: {item.target}")
    typer.echo(f"  大小 {format_bytes(result.size)}")
    if result.resumed_from:
        typer.echo(f"  从 {format_bytes(result.resumed_from)} 处续传")
    if result.attempts > 1:
        typer.echo(f"  重试 {result.attempts - 1} 次后成功")
    typer.echo(f"  任务 #{item.task.id}")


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
    bind_json(json_out)
    settings = current_settings(ctx)
    manager = build_tasks(settings, recover=True)
    with build_client(settings) as client:
        service = BatchService(
            settings,
            manager,
            download=DownloadService(client),
            files=FileService(client),
        )
        outcome = service.download_dir(
            remote,
            local,
            resume=not no_resume,
            concurrency=concurrency,
            on_plan=lambda count, workers: typer.echo(
                f"开始下载 {count} 个文件, 并发 {workers}", err=json_active()
            ),
        )

    if outcome.total == 0:
        if json_out:
            emit_json({"total": 0, "succeeded": 0, "failed": 0, "failures": []})
        else:
            typer.echo("目录下没有可下载的文件")
        return

    failures = outcome.failures
    if json_out:
        emit_json(
            {
                "total": outcome.total,
                "succeeded": outcome.succeeded,
                "failed": len(failures),
                "failures": [{"path": item.source, "error": item.error} for item in failures],
            }
        )
    else:
        typer.echo(f"下载完成: {outcome.succeeded} 个文件, 失败 {len(failures)}")
        for item in failures:
            typer.echo(f"  - {item.source}: {item.error}")

    if failures:
        raise typer.Exit(code=1)
