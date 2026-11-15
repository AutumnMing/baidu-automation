"""download 命令组: 文件与目录下载."""

from __future__ import annotations

import sys

import typer

from baidu_automation.adapters.baidu.progress import DownloadProgress
from baidu_automation.cli.deps import build_client, current_settings, format_bytes
from baidu_automation.services.download_service import DownloadService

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
) -> None:
    """下载单个文件."""
    settings = current_settings(ctx)
    with build_client(settings) as client:
        service = DownloadService(client)
        result = service.download_file(
            remote,
            local,
            name=name,
            resume=not no_resume,
            progress=_progress_printer,
        )

    if sys.stdout.isatty():
        typer.echo()
    typer.echo(f"下载完成: {result.local_path}")
    typer.echo(f"  大小 {format_bytes(result.size)}")
    if result.resumed_from:
        typer.echo(f"  从 {format_bytes(result.resumed_from)} 处续传")
    if result.attempts > 1:
        typer.echo(f"  重试 {result.attempts - 1} 次后成功")


@download_app.command("dir")
def download_dir(
    ctx: typer.Context,
    remote: str = typer.Argument(..., help="远端目录绝对路径"),
    local: str = typer.Option(..., "--local", "-l", help="本地目录"),
    no_resume: bool = typer.Option(False, "--no-resume", help="不续传, 从头下载"),
) -> None:
    """递归下载目录."""
    settings = current_settings(ctx)
    with build_client(settings) as client:
        service = DownloadService(client)
        results = service.download_dir(remote, local, resume=not no_resume)

    if not results:
        typer.echo("目录下没有可下载的文件")
        return

    total = sum(item.size for item in results)
    typer.echo(f"下载完成: {len(results)} 个文件, 共 {format_bytes(total)}")
    for item in results:
        typer.echo(f"  {item.local_path}  ({format_bytes(item.size)})")
