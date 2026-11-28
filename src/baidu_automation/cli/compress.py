"""compress 命令组: 本地批量压缩, 可选压缩后上传."""

from __future__ import annotations

import getpass
import os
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
    json_active,
)
from baidu_automation.core.exceptions import ConfigError
from baidu_automation.services.batch_service import BatchItemResult, BatchService
from baidu_automation.services.compress_pipeline import (
    CompressPipelineService,
    CompressUploadItem,
    CompressUploadResult,
)
from baidu_automation.services.compress_service import (
    CompressItemResult,
    CompressProgress,
    CompressResult,
    CompressService,
)
from baidu_automation.services.upload_service import UploadService

compress_app = typer.Typer(help="本地批量压缩, 可选上传", no_args_is_help=True)


def _compress_printer(progress: CompressProgress) -> None:
    if json_active() or not sys.stdout.isatty():
        return
    typer.echo(
        f"\r  [{progress.index}/{progress.total}] {progress.source.name} "
        f"{progress.percent:5.1f}%  总体 {progress.overall:5.1f}%",
        nl=False,
    )


def _upload_printer(progress: UploadProgress) -> None:
    if json_active() or not sys.stdout.isatty():
        return
    typer.echo(f"\r    上传 {progress.percent:5.1f}%", nl=False)


def _resolve_password(env_name: str | None, prompt: bool) -> str | None:
    if prompt:
        if not sys.stdin.isatty():
            raise ConfigError(
                "--password-prompt 只能在交互终端使用",
                detail="非交互环境请改用 --password-env",
            )
        password = getpass.getpass("压缩密码: ")
        if not password:
            raise ConfigError("压缩密码不能为空")
        return password
    if env_name:
        return os.environ.get(env_name) or None
    return None


def _confirm_delete_source(root: Path, yes: bool) -> None:
    if yes:
        return
    if not sys.stdin.isatty():
        raise ConfigError(
            "非交互环境使用 --delete-source 必须同时传 --yes",
            detail="删除源目录不可恢复",
        )
    if not typer.confirm(f"压缩/上传成功后删除源目录下的各子项: {root}? 此操作不可恢复"):
        raise typer.Exit(code=1)


def _compress_item_dict(item: CompressItemResult) -> dict:
    return {
        "source": str(item.source),
        "target": str(item.target),
        "archives": [str(part) for part in item.parts],
        "task_id": item.task.id if item.task is not None else None,
        "status": item.task.status.value if item.task is not None else "SKIPPED",
        "skipped": item.skipped,
        "error": item.error or "",
    }


def _upload_item_dict(upload: BatchItemResult) -> dict:
    return {
        "path": upload.target,
        "task_id": upload.task.id,
        "status": upload.task.status.value,
        "error": upload.error or "",
    }


def _pipeline_item_dict(item: CompressUploadItem) -> dict:
    payload = _compress_item_dict(item.compress)
    payload["uploads"] = [_upload_item_dict(upload) for upload in item.uploads]
    payload["deleted_source"] = item.deleted_source
    payload["error"] = item.error or payload["error"]
    return payload


def _emit_compress(result: CompressResult, json_out: bool) -> None:
    if json_out:
        emit_json(
            {
                "total": result.total,
                "succeeded": result.succeeded,
                "skipped": result.skipped,
                "failed": len(result.failures),
                "cancelled": result.cancelled,
                "items": [_compress_item_dict(item) for item in result.items],
            }
        )
        return
    for item in result.items:
        if item.skipped:
            typer.echo(f"跳过: {item.source.name} (压缩包已存在)")
        elif item.error:
            typer.echo(f"失败: {item.source.name}: {item.error}")
        else:
            typer.echo(f"完成: {item.source.name} -> {item.target.name}")
    typer.echo(f"汇总: 成功 {result.succeeded}, 跳过 {result.skipped}, 失败 {len(result.failures)}")
    if result.cancelled:
        typer.echo("已取消")


def _emit_pipeline(result: CompressUploadResult, json_out: bool) -> None:
    if json_out:
        emit_json(
            {
                "total": result.total,
                "succeeded": result.succeeded,
                "skipped": result.skipped,
                "failed": len(result.failures),
                "cancelled": result.cancelled,
                "items": [_pipeline_item_dict(item) for item in result.items],
            }
        )
        return
    for item in result.items:
        name = item.source.name
        if item.compress.skipped:
            typer.echo(f"跳过压缩: {name} (压缩包已存在)")
        elif item.error:
            typer.echo(f"失败: {name}: {item.error}")
        else:
            typer.echo(
                f"完成: {name} -> {item.compress.target.name}, 上传 {len(item.uploads)} 个文件"
            )
        if item.deleted_source:
            typer.echo(f"  已删除源: {item.source}")
    typer.echo(f"汇总: 成功 {result.succeeded}, 跳过 {result.skipped}, 失败 {len(result.failures)}")
    if result.cancelled:
        typer.echo("已取消")


@compress_app.command("dir")
def compress_dir(
    ctx: typer.Context,
    local: Path = typer.Argument(..., help="本地源目录, 第一层子项各压成一个包"),
    output: Path | None = typer.Option(None, "--output", "-o", help="输出目录, 默认源目录"),
    fmt: str | None = typer.Option(None, "--format", help="压缩格式: 7z / zip, 默认取配置"),
    level: int | None = typer.Option(None, "--level", help="压缩级别 0-9, 默认取配置"),
    volume_size: str | None = typer.Option(None, "--volume-size", help="分卷大小, 例如 500m"),
    password_env: str | None = typer.Option(
        "BD_7Z_PASSWORD",
        "--password-env",
        help="从该环境变量读取密码; 传空字符串表示不加密",
    ),
    password_prompt: bool = typer.Option(
        False,
        "--password-prompt",
        help="交互输入压缩密码",
    ),
    overwrite: bool = typer.Option(False, "--overwrite", help="已存在压缩包时重新压缩"),
    delete_source: bool = typer.Option(
        False,
        "--delete-source",
        help="压缩及上传全部成功后删除源",
    ),
    yes: bool = typer.Option(False, "--yes", "-y", help="跳过删除源确认"),
    upload: bool = typer.Option(False, "--upload", help="压缩成功后上传压缩包"),
    remote: str | None = typer.Option(None, "--remote", "-r", help="上传目标目录, 默认应用目录"),
    upload_overwrite: bool = typer.Option(
        False,
        "--upload-overwrite",
        help="上传时覆盖同名远端文件",
    ),
    json_out: bool = typer.Option(False, "--json", help="以 JSON 输出结果"),
) -> None:
    """批量压缩源目录第一层的每个子项, 可选上传."""
    bind_json(json_out)
    settings = current_settings(ctx)
    root = Path(local).expanduser()
    if not root.is_dir():
        raise ConfigError("本地目录不存在", detail=str(root))
    if remote is not None and not upload:
        raise ConfigError("--remote 只能与 --upload 一起使用")
    if upload_overwrite and not upload:
        raise ConfigError("--upload-overwrite 只能与 --upload 一起使用")
    if delete_source:
        _confirm_delete_source(root, yes)

    password = _resolve_password(password_env, password_prompt)
    manager = build_tasks(settings, recover=True)
    service = CompressService(settings, manager)

    if upload:
        with build_client(settings) as client:
            batch = BatchService(settings, manager, upload=UploadService(client))
            pipeline = CompressPipelineService(service, batch)
            outcome = pipeline.run(
                root,
                output,
                remote_dir=remote,
                format=fmt,
                level=level,
                volume_size=volume_size,
                password=password,
                overwrite=overwrite,
                upload_overwrite=upload_overwrite,
                delete_source=delete_source,
                compress_progress=_compress_printer,
                upload_progress=_upload_printer,
            )
        if sys.stdout.isatty() and not json_out:
            typer.echo()
        _emit_pipeline(outcome, json_out)
        if outcome.failures or outcome.cancelled:
            raise typer.Exit(code=1)
        return

    result = service.compress_dir(
        root,
        output,
        format=fmt,
        level=level,
        volume_size=volume_size,
        password=password,
        overwrite=overwrite,
        delete_source=delete_source,
        progress=_compress_printer,
    )
    if sys.stdout.isatty() and not json_out:
        typer.echo()
    _emit_compress(result, json_out)
    if result.failures or result.cancelled:
        raise typer.Exit(code=1)
