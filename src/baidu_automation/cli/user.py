"""user 命令组: 用户信息与容量."""

from __future__ import annotations

import typer

from baidu_automation.cli.deps import build_client, current_settings, format_bytes

user_app = typer.Typer(help="用户信息与网盘容量", no_args_is_help=True)


@user_app.command("info")
def info(ctx: typer.Context) -> None:
    """查询账号信息."""
    settings = current_settings(ctx)
    with build_client(settings) as client:
        user = client.user.uinfo()

    typer.echo(f"百度账号  : {user.baidu_name}")
    typer.echo(f"网盘账号  : {user.netdisk_name}")
    typer.echo(f"用户 ID   : {user.uk}")
    typer.echo(f"会员类型  : {'超级会员' if user.is_svip else user.vip_type}")


@user_app.command("quota")
def quota(ctx: typer.Context) -> None:
    """查询网盘容量."""
    settings = current_settings(ctx)
    with build_client(settings) as client:
        data = client.user.quota()

    typer.echo(f"总容量  : {format_bytes(data.total)}")
    typer.echo(f"已使用  : {format_bytes(data.used)} ({data.used_ratio:.1%})")
    typer.echo(f"可用    : {format_bytes(data.free)}")
    if data.expire:
        typer.echo("注意    : 7 天内有容量到期")
