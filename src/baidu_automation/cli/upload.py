"""upload 命令组: 文件与目录上传.

业务编排与任务记录在 BatchService; 这里只处理参数和输出.
"""

from __future__ import annotations

import sys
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
            progress=_progress_printer,
        )

    result = item.upload
    assert result is not None
    if json_out:
        emit_json({"task": item.task.to_dict(), "path": result.path, "size": result.size})
        return

    if sys.stdout.isatty():
        typer.echo()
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
    concurrency: int = typer.Option(None, "--concurrency", "-c", help="并发数, 默认取配置"),
    json_out: bool = typer.Option(False, "--json", help="以 JSON 输出结果"),
) -> None:
    """递归上传目录下的所有文件."""
    bind_json(json_out)
    settings = current_settings(ctx)
    root = Path(local).expanduser()
    if not root.is_dir():
        raise ConfigError("本地目录不存在", detail=str(root))

    manager = build_tasks(settings, recover=True)
    with build_client(settings) as client:
        service = BatchService(settings, manager, upload=UploadService(client))
        outcome = service.upload_dir(
            root,
            remote,
            overwrite=overwrite,
            concurrency=concurrency,
            on_plan=lambda count, workers: typer.echo(
                f"开始上传 {count} 个文件, 并发 {workers}", err=json_active()
            ),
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
                "failed": len(failures),
                "failures": [{"path": item.source, "error": item.error} for item in failures],
            }
        )
    else:
        typer.echo(f"完成: 成功 {outcome.succeeded}, 失败 {len(failures)}")
        for item in failures:
            typer.echo(f"  - {item.source}: {item.error}")

    if failures:
        raise typer.Exit(code=1)
