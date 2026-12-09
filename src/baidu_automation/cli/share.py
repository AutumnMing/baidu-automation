"""share 命令组: 创建、查看与取消分享."""

from __future__ import annotations

from datetime import datetime

import typer

from baidu_automation.cli.deps import (
    bind_json,
    build_client,
    current_settings,
    emit_json,
    format_bytes,
)
from baidu_automation.services.share_service import ShareService

share_app = typer.Typer(help="网盘分享管理", no_args_is_help=True)


def _format_period(expired_type: int) -> str:
    return "永久" if expired_type == 0 else f"{expired_type}天"


def _format_ctime(ctime: int) -> str:
    if ctime <= 0:
        return "-"
    return datetime.fromtimestamp(ctime).strftime("%Y-%m-%d %H:%M")


@share_app.command("create")
def create_cmd(
    ctx: typer.Context,
    paths: list[str] | None = typer.Argument(None, help="要分享的网盘路径, 可多个"),
    fs_ids: list[int] | None = typer.Option(
        None, "--fs-id", help="直接指定 fs_id, 可重复传入"
    ),
    period: int = typer.Option(
        7, "--period", "-p", help="有效期天数: 1 / 7 / 30 / 0(永久)"
    ),
    pwd: str | None = typer.Option(None, "--pwd", help="4 位提取码, 留空自动生成"),
    json_out: bool = typer.Option(False, "--json", help="以 JSON 输出"),
) -> None:
    """创建网盘私密分享链接."""
    bind_json(json_out)
    settings = current_settings(ctx)
    with build_client(settings) as client:
        result = ShareService(client).create(
            paths,
            fs_ids=fs_ids,
            period=period,
            pwd=pwd,
        )
    if json_out:
        emit_json(result.model_dump())
        return
    typer.echo(f"share_id: {result.share_id}")
    typer.echo(f"链接:     {result.link or result.shorturl}")
    typer.echo(f"提取码:   {result.pwd or '-'}")
    typer.echo(f"有效期:   {_format_period(result.expired_type)}")


@share_app.command("list")
def list_cmd(
    ctx: typer.Context,
    page: int = typer.Option(1, "--page", help="页码(从 1 开始)"),
    limit: int = typer.Option(20, "--limit", "-l", help="每页条数"),
    fetch_all: bool = typer.Option(False, "--all", help="拉取全部页"),
    json_out: bool = typer.Option(False, "--json", help="以 JSON 输出"),
) -> None:
    """列出我的分享记录."""
    bind_json(json_out)
    settings = current_settings(ctx)
    with build_client(settings) as client:
        result = ShareService(client).list_shares(
            page=page,
            limit=limit,
            fetch_all=fetch_all,
        )
    if json_out:
        emit_json(result.model_dump())
        return
    if not result.records:
        typer.echo("(空)")
        return
    for item in result.records:
        state = "有效" if item.is_active else f"失效({item.status})"
        url = item.shortlink or item.shorturl or "-"
        typer.echo(
            f"{item.share_id}  [{state}]  {_format_period(item.expired_type):<4}  "
            f"pwd={item.passwd or '-':<4}  {_format_ctime(item.ctime)}  "
            f"{url}  {item.typical_path}"
        )


@share_app.command("cancel")
def cancel_cmd(
    ctx: typer.Context,
    share_ids: list[int] = typer.Argument(..., help="要取消的 share_id, 可多个"),
    yes: bool = typer.Option(False, "--yes", "-y", help="跳过确认"),
    json_out: bool = typer.Option(False, "--json", help="以 JSON 输出"),
) -> None:
    """取消一个或多个分享链接."""
    bind_json(json_out)
    if not yes:
        typer.confirm(f"确认取消 {len(share_ids)} 个分享?", abort=True)
    settings = current_settings(ctx)
    with build_client(settings) as client:
        payload = ShareService(client).cancel(share_ids)
    if json_out:
        emit_json({"cancelled": share_ids, **payload})
        return
    typer.echo(f"已取消 {len(share_ids)} 个分享")


@share_app.command("inspect")
def inspect_cmd(
    ctx: typer.Context,
    link: str = typer.Argument(..., help="分享链接、短码或包含提取码的完整分享文案"),
    pwd: str | None = typer.Option(None, "--pwd", help="4 位提取码(覆盖文案中提取码)"),
    dir_path: str | None = typer.Option(None, "--dir", help="浏览分享内的指定子目录"),
    page: int = typer.Option(1, "--page", help="页码(从 1 开始)"),
    limit: int = typer.Option(100, "--limit", "-l", help="每页条数"),
    json_out: bool = typer.Option(False, "--json", help="以 JSON 输出"),
) -> None:
    """解析分享链接并列出其中文件."""
    bind_json(json_out)
    settings = current_settings(ctx)
    with build_client(settings) as client:
        result = ShareService(client).inspect(
            link,
            pwd=pwd,
            dir_path=dir_path,
            page=page,
            limit=limit,
        )
    if json_out:
        emit_json(result.model_dump())
        return
    typer.echo(f"分享: {result.title or result.surl} (share_id={result.share_id}, uk={result.uk})")
    if not result.entries:
        typer.echo("(空)")
        return
    for entry in result.entries:
        kind = "DIR " if entry.is_dir else "FILE"
        size = "-" if entry.is_dir else format_bytes(entry.size)
        typer.echo(f"{kind}  {size:>10}  {entry.fs_id}  {entry.server_filename or entry.path}")


@share_app.command("save")
def save_cmd(
    ctx: typer.Context,
    link: str = typer.Argument(..., help="分享链接、短码或包含提取码的完整分享文案"),
    dest: str | None = typer.Option(
        None, "--dest", "-d", help="转存目标网盘目录(缺省读取 share_save_dir 配置)"
    ),
    pwd: str | None = typer.Option(None, "--pwd", help="4 位提取码(覆盖文案中提取码)"),
    fs_ids: list[int] | None = typer.Option(
        None, "--fs-id", help="仅转存指定 fs_id, 可重复传入"
    ),
    names: list[str] | None = typer.Option(
        None, "--name", help="仅转存分享根目录下的指定名称条目, 可重复传入"
    ),
    json_out: bool = typer.Option(False, "--json", help="以 JSON 输出"),
) -> None:
    """将分享链接中的文件转存到个人网盘."""
    bind_json(json_out)
    settings = current_settings(ctx)
    with build_client(settings) as client:
        result = ShareService(client).save(
            link,
            dest=dest,
            pwd=pwd,
            fs_ids=fs_ids,
            names=names,
        )
    if json_out:
        emit_json(result.model_dump())
        return
    typer.echo(f"已转存 {len(result.fs_ids)} 项到: {result.dest_dir}")
    for path in result.transferred_paths:
        typer.echo(f"  -> {path}")
