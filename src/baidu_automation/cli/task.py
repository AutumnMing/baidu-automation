"""task 命令组: 查看、取消与恢复任务."""

from __future__ import annotations

from pathlib import Path, PurePosixPath

import typer

from baidu_automation.cli.deps import (
    bind_json,
    build_client,
    build_tasks,
    current_settings,
    emit_json,
    format_bytes,
)
from baidu_automation.core.exceptions import BaiduAutomationError, TaskError
from baidu_automation.services.download_service import DownloadService
from baidu_automation.services.upload_service import UploadService
from baidu_automation.tasks.models import Task
from baidu_automation.tasks.states import TaskStatus, TaskType

task_app = typer.Typer(help="任务查询、取消与恢复", no_args_is_help=True)


def _print_task(task: Task) -> None:
    typer.echo(
        f"#{task.id:<4} {task.type.value:<8} {task.status.value:<10} "
        f"{task.percent:5.1f}%  {format_bytes(task.transferred)}/{format_bytes(task.size)}"
    )
    typer.echo(f"      {task.source} -> {task.target}")
    if task.error:
        typer.echo(f"      错误: {task.error}")
    typer.echo(f"      更新于 {task.updated_at}")


@task_app.command("list")
def list_tasks(
    ctx: typer.Context,
    status: str = typer.Option(None, "--status", "-s", help="按状态过滤"),
    limit: int = typer.Option(20, "--limit", "-l", help="返回条数"),
    json_out: bool = typer.Option(False, "--json", help="以 JSON 输出"),
) -> None:
    """列出任务."""
    bind_json(json_out)
    settings = current_settings(ctx)
    manager = build_tasks(settings)

    wanted: TaskStatus | None = None
    if status:
        try:
            wanted = TaskStatus(status.upper())
        except ValueError as exc:
            valid = ", ".join(item.value for item in TaskStatus)
            raise TaskError("未知的任务状态", detail=f"可选: {valid}") from exc

    tasks = manager.list_tasks(status=wanted, limit=limit)
    if json_out:
        emit_json([task.to_dict() for task in tasks])
        return
    if not tasks:
        typer.echo("没有任务")
        return
    for task in tasks:
        _print_task(task)


@task_app.command("show")
def show_task(
    ctx: typer.Context,
    task_id: int = typer.Argument(..., help="任务 ID"),
    json_out: bool = typer.Option(False, "--json", help="以 JSON 输出"),
) -> None:
    """查看单个任务."""
    bind_json(json_out)
    manager = build_tasks(current_settings(ctx))
    task = manager.get(task_id)
    if json_out:
        emit_json(task.to_dict())
    else:
        _print_task(task)


@task_app.command("cancel")
def cancel_task(
    ctx: typer.Context,
    task_id: int = typer.Argument(..., help="任务 ID"),
) -> None:
    """取消任务. 运行中的批量任务会在下一个文件前停止."""
    manager = build_tasks(current_settings(ctx))
    task = manager.cancel(task_id)
    typer.echo(f"任务 #{task.id} 状态: {task.status.value}")


@task_app.command("resume")
def resume_task(
    ctx: typer.Context,
    task_id: int = typer.Argument(..., help="任务 ID"),
) -> None:
    """恢复已暂停或失败的任务.

    下载任务会从本地已下载部分继续; 上传任务会重新上传(官方协议不保留上传会话)。
    压缩任务不支持恢复, 请重新执行 `bd compress dir`。
    """
    settings = current_settings(ctx)
    manager = build_tasks(settings, recover=True)
    task = manager.get(task_id)
    if task.status == TaskStatus.COMPLETED:
        raise TaskError("任务已完成, 无需恢复")
    if task.type == TaskType.COMPRESS:
        raise TaskError(
            "压缩任务不支持恢复",
            detail="请重新执行 bd compress dir, 已存在的压缩包会默认跳过",
        )

    # 必须用 resume 返回的任务对象: 它是状态已流转到 RUNNING 的新实例,
    # 沿用旧对象后续 complete/fail 会因状态不匹配而失败
    task = manager.resume(task_id)

    with build_client(settings) as client:
        try:
            if task.type == TaskType.DOWNLOAD:
                service = DownloadService(client)
                target = Path(task.target)
                service.download_file(
                    task.source,
                    target.parent,
                    name=target.name,
                    resume=True,
                )
            elif task.type == TaskType.UPLOAD:
                uploader = UploadService(client)
                remote = PurePosixPath(task.target)
                uploader.upload_file(
                    task.source,
                    str(remote.parent),
                    name=remote.name,
                    overwrite=True,
                )
            else:
                raise TaskError("不支持的任务类型", detail=task.type.value)
        except BaiduAutomationError as exc:
            manager.fail(task, str(exc))
            raise

    manager.complete(task)
    typer.echo(f"任务 #{task.id} 已恢复完成")
