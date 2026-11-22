"""user 命令组: 用户信息与容量."""

from __future__ import annotations

import typer

from baidu_automation.cli.deps import (
    bind_json,
    build_client,
    current_settings,
    emit_json,
    format_bytes,
)
from baidu_automation.services.user_service import UserService

user_app = typer.Typer(help="用户信息与网盘容量", no_args_is_help=True)


@user_app.command("info")
def info(
    ctx: typer.Context,
    json_out: bool = typer.Option(False, "--json", help="以 JSON 输出"),
) -> None:
    """查询账号信息."""
    bind_json(json_out)
    settings = current_settings(ctx)
    with build_client(settings) as client:
        user = UserService(client).info()

    if json_out:
        emit_json(user.model_dump())
        return

    typer.echo(f"百度账号  : {user.baidu_name}")
    typer.echo(f"网盘账号  : {user.netdisk_name}")
    typer.echo(f"用户 ID   : {user.uk}")
    typer.echo(f"会员类型  : {'超级会员' if user.is_svip else user.vip_type}")


@user_app.command("quota")
def quota(
    ctx: typer.Context,
    json_out: bool = typer.Option(False, "--json", help="以 JSON 输出"),
) -> None:
    """查询网盘容量."""
    bind_json(json_out)
    settings = current_settings(ctx)
    with build_client(settings) as client:
        data = UserService(client).quota()

    if json_out:
        emit_json({**data.model_dump(), "used_percent": round(data.used_ratio * 100, 2)})
        return

    typer.echo(f"总容量  : {format_bytes(data.total)}")
    typer.echo(f"已使用  : {format_bytes(data.used)} ({data.used_ratio:.1%})")
    typer.echo(f"可用    : {format_bytes(data.free)}")
    if data.expire:
        typer.echo("注意    : 7 天内有容量到期")
