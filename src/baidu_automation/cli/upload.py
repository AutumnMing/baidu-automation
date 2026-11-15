"""upload 命令组: 文件与目录上传."""

from __future__ import annotations

import sys
from pathlib import Path

import typer

from baidu_automation.adapters.baidu.progress import UploadProgress
from baidu_automation.cli.deps import build_client, current_settings, format_bytes
from baidu_automation.core.exceptions import BaiduAutomationError, ConfigError
from baidu_automation.services.upload_service import UploadService

upload_app = typer.Typer(help="上传文件与目录", no_args_is_help=True)


def _progress_printer(progress: UploadProgress) -> None:
    """只在交互式终端打印进度, 管道/重定向时不刷屏."""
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
) -> None:
    """上传单个文件."""
    settings = current_settings(ctx)
    with build_client(settings) as client:
        service = UploadService(client)
        result = service.upload_file(
            local,
            remote,
            name=name,
            overwrite=overwrite,
            progress=_progress_printer,
        )

    if sys.stdout.isatty():
        typer.echo()
    typer.echo(f"上传完成: {result.path}")
    typer.echo(
        f"  大小 {format_bytes(result.size)}  分片 {result.part_count}  fs_id {result.fs_id}"
    )


@upload_app.command("dir")
def upload_dir(
    ctx: typer.Context,
    local: Path = typer.Argument(..., help="本地目录路径"),
    remote: str = typer.Option(None, "--remote", "-r", help="远端根目录, 默认应用目录"),
    overwrite: bool = typer.Option(False, "--overwrite", help="覆盖同名文件"),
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

    base_dir = remote or settings.app_dir
    if not base_dir:
        raise ConfigError("未配置 BD_APP_NAME, 请用 --remote 指定上传目录")

    succeeded = 0
    failures: list[tuple[str, str]] = []
    with build_client(settings) as client:
        service = UploadService(client)
        for index, path in enumerate(files, start=1):
            relative = path.relative_to(root)
            sub_dir = relative.parent.as_posix()
            target = base_dir.rstrip("/")
            if sub_dir != ".":
                target = f"{target}/{sub_dir}"
            typer.echo(f"[{index}/{len(files)}] {relative.as_posix()}")
            try:
                service.upload_file(path, target, overwrite=overwrite)
            except BaiduAutomationError as exc:
                failures.append((relative.as_posix(), str(exc)))
                typer.echo(f"  失败: {exc}")
            else:
                succeeded += 1

    typer.echo(f"完成: 成功 {succeeded}, 失败 {len(failures)}")
    if failures:
        for name, reason in failures:
            typer.echo(f"  - {name}: {reason}")
        raise typer.Exit(code=1)
