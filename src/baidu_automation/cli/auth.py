"""auth 命令组: 登录、状态与登出."""

from __future__ import annotations

import typer

from baidu_automation.adapters.baidu.models import DeviceCodeResponse
from baidu_automation.cli.deps import current_settings
from baidu_automation.core.constants import DEFAULT_SCOPE, OAUTH_BASE
from baidu_automation.services.auth_service import REFRESH_AHEAD_SECONDS, AuthService

auth_app = typer.Typer(help="登录、状态查询与退出登录", no_args_is_help=True)


def _show_device_code(device: DeviceCodeResponse) -> None:
    typer.echo("=" * 56)
    typer.echo("请在浏览器打开下面地址并登录百度账号完成授权:")
    typer.echo(f"  授权页: {device.verification_url}")
    typer.echo(f"  用户码: {device.user_code}")
    typer.echo(f"  二维码: {device.qrcode_url}")
    typer.echo(f"  有效期: {device.expires_in} 秒")
    typer.echo("=" * 56)


@auth_app.command("login")
def login(
    ctx: typer.Context,
    use_code: bool = typer.Option(False, "--code", help="改用授权码模式(redirect_uri=oob)"),
) -> None:
    """登录百度账号并保存令牌."""
    settings = current_settings(ctx)
    service = AuthService(settings)
    try:
        if use_code:
            client_id, _ = settings.require_credentials()
            typer.echo("请在浏览器打开下面地址完成授权(redirect_uri=oob):")
            typer.echo(
                f"  {OAUTH_BASE}/authorize?response_type=code&client_id={client_id}"
                f"&redirect_uri=oob&scope={DEFAULT_SCOPE}"
            )
            code = typer.prompt("粘贴回调地址中的 code")
            token = service.login_code(code)
        else:
            token = service.login_device(_show_device_code)
    finally:
        service.close()

    typer.echo(f"登录成功, scope={token.scope}")
    typer.echo(f"令牌已保存到 {service.store.path}")


@auth_app.command("status")
def status(ctx: typer.Context) -> None:
    """查看本地认证状态(不发起网络请求)."""
    settings = current_settings(ctx)
    service = AuthService(settings)
    try:
        state = service.status()
        path = service.store.path
    finally:
        service.close()

    if not state.configured:
        typer.echo("应用凭据未配置: 请在 .env 设置 BD_APP_KEY 与 BD_APP_SECRET")
        raise typer.Exit(code=2)
    if not state.logged_in:
        typer.echo("未登录: 请执行 bd auth login")
        raise typer.Exit(code=1)

    days = state.expires_in_seconds // 86400
    typer.echo("已登录")
    typer.echo(f"  scope     : {state.scope or '(未记录)'}")
    typer.echo(f"  剩余有效期: {days} 天")
    typer.echo(f"  令牌文件  : {path}")
    if state.expired:
        typer.echo("  注意      : 令牌已过期, 下次调用会自动尝试刷新")
    elif state.expires_in_seconds < REFRESH_AHEAD_SECONDS:
        typer.echo("  注意      : 令牌即将过期, 下次调用会自动刷新")


@auth_app.command("logout")
def logout(ctx: typer.Context) -> None:
    """删除本地令牌."""
    settings = current_settings(ctx)
    service = AuthService(settings)
    try:
        service.logout()
    finally:
        service.close()
    typer.echo("已退出登录, 本地令牌已删除")
