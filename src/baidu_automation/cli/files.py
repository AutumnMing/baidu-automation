"""files 命令组: 列表、搜索与文件管理."""

from __future__ import annotations

import typer

from baidu_automation.adapters.baidu.models import FileEntry
from baidu_automation.cli.deps import (
    bind_json,
    build_client,
    current_settings,
    emit_json,
    format_bytes,
    json_active,
)
from baidu_automation.services.file_service import FileService

files_app = typer.Typer(help="文件列表、搜索与管理", no_args_is_help=True)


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
    path: str = typer.Argument(None, help="目录路径, 默认网盘根目录"),
    limit: int | None = typer.Option(
        None, "--limit", "-l", help="返回条数上限, 默认 100(递归时 1000)"
    ),
    order: str = typer.Option("time", "--order", help="排序字段: time / name / size"),
    desc: bool = typer.Option(True, "--desc/--asc", help="是否降序"),
    recursive: bool = typer.Option(False, "--recursive", "-R", help="递归列出所有层级"),
    dirs_only: bool = typer.Option(False, "--dirs-only", "-d", help="只显示目录"),
    depth: int | None = typer.Option(
        None, "--depth", help="递归深度, 直接子项为 1; 默认不限(隐含 --recursive)"
    ),
    json_out: bool = typer.Option(False, "--json", help="以 JSON 输出"),
) -> None:
    """列出目录内容."""
    bind_json(json_out)
    settings = current_settings(ctx)
    recursive = recursive or depth is not None
    effective_limit = limit if limit is not None else (1000 if recursive else 100)
    with build_client(settings) as client:
        service = FileService(client)
        if recursive:
            result = service.list_tree(
                path, dirs_only=dirs_only, max_depth=depth, order=order, desc=desc
            )
        else:
            result = service.list_dir(path, order=order, desc=desc, limit=effective_limit)
            if dirs_only:
                result.entries = [entry for entry in result.entries if entry.is_dir]
    entries = result.entries[:effective_limit]

    if result.fell_back_to_app_dir:
        typer.echo(
            f"无权访问根目录, 已改为列出应用目录 {settings.app_dir}",
            err=json_active(),
        )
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
        entries = FileService(client).search(key, dir_path=path, recursion=recursion)
    _print_entries(entries)


@files_app.command("info")
def info(
    ctx: typer.Context,
    path: str = typer.Argument(..., help="文件或目录的绝对路径"),
) -> None:
    """查看文件详情(大小、云端 MD5、分片 MD5)."""
    settings = current_settings(ctx)
    with build_client(settings) as client:
        entry = FileService(client).info(path)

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
        result = FileService(client).mkdir(path)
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
        FileService(client).rename(path, newname)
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
        FileService(client).move(path, dest, newname=newname)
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
        FileService(client).copy(path, dest, newname=newname)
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
        result = FileService(client).delete(paths)
    typer.echo(f"已删除 {len(result.get('info') or paths)} 项")
