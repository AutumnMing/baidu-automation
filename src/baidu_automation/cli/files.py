"""files 命令组: 列表、搜索与文件管理."""

from __future__ import annotations

import typer

from baidu_automation.adapters.baidu.models import FileEntry
from baidu_automation.cli.deps import (
    build_client,
    current_settings,
    emit_json,
    format_bytes,
)
from baidu_automation.core.config import Settings
from baidu_automation.core.exceptions import APIError

files_app = typer.Typer(help="文件列表、搜索与管理", no_args_is_help=True)


def _default_path(settings: Settings, path: str | None) -> str:
    return path or settings.app_dir or "/"


def _print_entries(entries: list[FileEntry]) -> None:
    if not entries:
        typer.echo("(空)")
        return
    for entry in entries:
        kind = "DIR " if entry.is_dir else "FILE"
        size = "-" if entry.is_dir else format_bytes(entry.size)
        typer.echo(f"{kind}  {size:>10}  {entry.path}")


@files_app.command("list")
def list_cmd(
    ctx: typer.Context,
    path: str = typer.Argument(None, help="目录路径, 默认应用目录"),
    limit: int = typer.Option(100, "--limit", "-l", help="返回条数上限"),
    order: str = typer.Option("time", "--order", help="排序字段: time / name / size"),
    desc: bool = typer.Option(True, "--desc/--asc", help="是否降序"),
    json_out: bool = typer.Option(False, "--json", help="以 JSON 输出"),
) -> None:
    """列出目录内容."""
    settings = current_settings(ctx)
    target = _default_path(settings, path)
    with build_client(settings) as client:
        try:
            entries = client.files.list_dir(target, order=order, desc=int(desc), limit=limit)
        except APIError as exc:
            # 新账号首次使用应用时应用目录还不存在, 自动回落到根目录
            if exc.errno == -9 and target == settings.app_dir:
                typer.echo(f"应用目录 {target} 尚未创建, 已改为列出网盘根目录")
                entries = client.files.list_dir("/", order=order, desc=int(desc), limit=limit)
            else:
                raise
    if json_out:
        emit_json([entry.model_dump() for entry in entries])
        return
    _print_entries(entries)


@files_app.command("search")
def search(
    ctx: typer.Context,
    key: str = typer.Argument(..., help="搜索关键词, 最长 30 个字符"),
    path: str = typer.Option(None, "--dir", help="搜索目录, 默认全盘"),
    recursion: bool = typer.Option(True, "--recursion/--no-recursion", help="是否递归"),
) -> None:
    """按关键词搜索文件."""
    settings = current_settings(ctx)
    with build_client(settings) as client:
        entries = client.files.search(key, dir_path=path, recursion=int(recursion))
    _print_entries(entries)


@files_app.command("info")
def info(
    ctx: typer.Context,
    path: str = typer.Argument(..., help="文件或目录的绝对路径"),
) -> None:
    """查看文件详情(大小、云端 MD5、分片 MD5)."""
    settings = current_settings(ctx)
    with build_client(settings) as client:
        entry = client.files.meta(path)

    kind = "目录" if entry.is_dir else "文件"
    typer.echo(f"路径    : {entry.path}")
    typer.echo(f"类型    : {kind}")
    typer.echo(f"大小    : {format_bytes(entry.size)} ({entry.size} 字节)")
    typer.echo(f"fs_id   : {entry.fs_id}")
    if entry.md5:
        typer.echo(f"云端 md5: {entry.md5}")
    if entry.block_list:
        typer.echo(f"分片数  : {len(entry.block_list)}")
        for index, digest in enumerate(entry.block_list):
            typer.echo(f"  [{index}] {digest}")


@files_app.command("mkdir")
def mkdir(
    ctx: typer.Context,
    path: str = typer.Argument(..., help="要创建的目录绝对路径"),
) -> None:
    """创建目录."""
    settings = current_settings(ctx)
    with build_client(settings) as client:
        result = client.files.create_dir(path)
    typer.echo(f"已创建: {result.get('path', path)}")


@files_app.command("rename")
def rename(
    ctx: typer.Context,
    path: str = typer.Argument(..., help="原文件路径"),
    newname: str = typer.Argument(..., help="新名称(不含目录)"),
) -> None:
    """重命名文件或目录."""
    settings = current_settings(ctx)
    with build_client(settings) as client:
        client.files.rename(path, newname)
    typer.echo(f"已重命名: {path} -> {newname}")


@files_app.command("move")
def move(
    ctx: typer.Context,
    path: str = typer.Argument(..., help="源路径"),
    dest: str = typer.Argument(..., help="目标目录"),
    newname: str = typer.Option(None, "--name", help="移动后重命名"),
) -> None:
    """移动文件或目录."""
    settings = current_settings(ctx)
    with build_client(settings) as client:
        client.files.move(path, dest, newname=newname)
    typer.echo(f"已移动: {path} -> {dest}")


@files_app.command("copy")
def copy(
    ctx: typer.Context,
    path: str = typer.Argument(..., help="源路径"),
    dest: str = typer.Argument(..., help="目标目录"),
    newname: str = typer.Option(None, "--name", help="复制后重命名"),
) -> None:
    """复制文件或目录."""
    settings = current_settings(ctx)
    with build_client(settings) as client:
        client.files.copy(path, dest, newname=newname)
    typer.echo(f"已复制: {path} -> {dest}")


@files_app.command("delete")
def delete(
    ctx: typer.Context,
    paths: list[str] = typer.Argument(..., help="要删除的路径, 可多个"),
    yes: bool = typer.Option(False, "--yes", "-y", help="跳过确认"),
) -> None:
    """删除文件或目录(进入回收站)."""
    if not yes:
        typer.confirm(f"确认删除 {len(paths)} 项?", abort=True)
    settings = current_settings(ctx)
    with build_client(settings) as client:
        result = client.files.delete(paths)
    typer.echo(f"已删除 {len(result.get('info') or paths)} 项")
