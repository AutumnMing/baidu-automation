"""task 命令组: 查看、取消与恢复任务."""

from __future__ import annotations

import sqlite3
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
from baidu_automation.core.config import Settings
from baidu_automation.core.exceptions import BaiduAutomationError, StorageError, TaskError
from baidu_automation.core.logging import get_logger
from baidu_automation.services.download_service import DownloadService
from baidu_automation.services.upload_service import UploadService
from baidu_automation.storage.profile_store import ProfileStore
from baidu_automation.storage.task_store import TaskStore
from baidu_automation.tasks.manager import TaskManager
from baidu_automation.tasks.models import Task
from baidu_automation.tasks.states import TaskStatus, TaskType

logger = get_logger()

task_app = typer.Typer(help="任务查询、取消与恢复", no_args_is_help=True)


def _print_task(task: Task, *, account: str | None = None) -> None:
    prefix = f"[{account}] " if account else ""
    typer.echo(
        f"{prefix}#{task.id:<4} {task.type.value:<8} {task.status.value:<10} "
        f"{task.percent:5.1f}%  {format_bytes(task.transferred)}/{format_bytes(task.size)}"
    )
    typer.echo(f"      {task.source} -> {task.target}")
    if task.error:
        typer.echo(f"      错误: {task.error}")
    typer.echo(f"      更新于 {task.updated_at}")


def _list_all_accounts_tasks(
    settings: Settings, wanted: TaskStatus | None, limit: int
) -> list[tuple[str, Task]]:
    """只读遍历全部账户的任务库, 损坏库跳过并告警."""
    store = ProfileStore(settings.user_config_dir)
    collected: list[tuple[str, Task]] = []
    for meta in store.list():
        db_path = store.profile_dir(meta.alias) / "tasks.db"
        if not db_path.exists():
            continue
        try:
            tasks = TaskManager(TaskStore(db_path)).list_tasks(status=wanted, limit=limit)
        except (sqlite3.Error, StorageError, OSError) as exc:
            logger.warning("跳过损坏的任务库 {}: {}", db_path, exc)
            typer.echo(f"警告: 跳过损坏的任务库 ({meta.alias}): {exc}", err=True)
            continue
        collected.extend((meta.alias, item) for item in tasks)
    collected.sort(key=lambda pair: (pair[1].updated_at, pair[1].id or 0), reverse=True)
    return collected[:limit]


@task_app.command("list")
def list_tasks(
    ctx: typer.Context,
    status: str = typer.Option(None, "--status", "-s", help="按状态过滤"),
    limit: int = typer.Option(20, "--limit", "-l", help="返回条数"),
    all_accounts: bool = typer.Option(False, "--all", help="查看全部账户的任务"),
    json_out: bool = typer.Option(False, "--json", help="以 JSON 输出"),
) -> None:
    """列出任务."""
    bind_json(json_out)
    settings = current_settings(ctx)

    wanted: TaskStatus | None = None
    if status:
        try:
            wanted = TaskStatus(status.upper())
        except ValueError as exc:
            valid = ", ".join(item.value for item in TaskStatus)
            raise TaskError("未知的任务状态", detail=f"可选: {valid}") from exc

    if all_accounts:
        items = _list_all_accounts_tasks(settings, wanted, limit)
        if json_out:
            emit_json([{**task.to_dict(), "account": alias} for alias, task in items])
            return
        if not items:
            typer.echo("没有任务")
            return
        for alias, task in items:
            _print_task(task, account=alias)
        return

    manager = build_tasks(settings)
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
