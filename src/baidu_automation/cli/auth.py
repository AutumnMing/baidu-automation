"""auth 命令组: 登录、状态与登出."""

from __future__ import annotations

import typer

from baidu_automation.adapters.baidu.client import BaiduClient
from baidu_automation.adapters.baidu.models import DeviceCodeResponse
from baidu_automation.cli.deps import build_client, current_settings
from baidu_automation.core.config import Settings
from baidu_automation.core.constants import DEFAULT_SCOPE, OAUTH_BASE
from baidu_automation.core.exceptions import BaiduAutomationError
from baidu_automation.services.auth_service import REFRESH_AHEAD_SECONDS, AuthService
from baidu_automation.services.user_service import UserService
from baidu_automation.storage.token_store import TokenData

auth_app = typer.Typer(help="登录、状态查询与退出登录", no_args_is_help=True)


def build_authorize_url(client_id: str, *, force_login: bool = True) -> str:
    """授权码模式的授权页地址.

    force_login=1 会强制在授权页输入账号密码, 不读取浏览器已有的登录态,
    多账号场景下用来明确指定授权哪个账号.
    """
    url = (
        f"{OAUTH_BASE}/authorize?response_type=code&client_id={client_id}"
        f"&redirect_uri=oob&scope={DEFAULT_SCOPE}&display=page"
    )
    if force_login:
        url += "&force_login=1"
    return url


def _show_device_code(device: DeviceCodeResponse) -> None:
    typer.echo("=" * 56)
    typer.echo("请在浏览器打开下面地址并登录百度账号完成授权:")
    typer.echo(f"  授权页: {device.verification_url}")
    typer.echo(f"  用户码: {device.user_code}")
    typer.echo(f"  二维码: {device.qrcode_url}")
    typer.echo(f"  有效期: {device.expires_in} 秒")
    typer.echo("-" * 56)
    typer.echo("注意: 该页面沿用浏览器当前登录的百度账号。")
    typer.echo("      如需指定账号, 请先在页面切换账号,")
    typer.echo("      或改用 bd auth login --code(会强制输入账号密码)。")
    typer.echo("=" * 56)


def _report_account(settings: Settings, token: TokenData) -> None:
    """登录后回显账号, 便于确认授权的是目标账号."""
    try:
        with BaiduClient(settings, access_token=token.access_token) as client:
            user = UserService(client).info()
    except BaiduAutomationError:
        typer.echo("登录成功(未能查询账号信息)")
        return
    typer.echo(f"登录成功: {user.baidu_name}(uk={user.uk})")


@auth_app.command("login")
def login(
    ctx: typer.Context,
    use_code: bool = typer.Option(
        False, "--code", help="授权码模式(强制输入账号密码, 便于指定账号)"
    ),
) -> None:
    """登录百度账号并保存令牌.

    多账号场景建议使用 --code: 授权页会强制输入账号密码, 不使用浏览器已有登录态。
    """
    settings = current_settings(ctx)
    service = AuthService(settings)
    try:
        if use_code:
            client_id, _ = settings.require_credentials()
            typer.echo("请在浏览器打开下面地址, 用目标账号登录并授权(redirect_uri=oob):")
            typer.echo(f"  {build_authorize_url(client_id)}")
            typer.echo("授权后浏览器会跳到 login_success 页面, 请从地址栏复制 code 参数。")
            code = typer.prompt("粘贴 code")
            token = service.login_code(code)
        else:
            token = service.login_device(_show_device_code)
    finally:
        service.close()

    _report_account(settings, token)
    typer.echo(f"scope={token.scope}")
    typer.echo(f"令牌已保存到 {service.store.path}")


@auth_app.command("status")
def status(
    ctx: typer.Context,
    remote: bool = typer.Option(False, "--remote", help="联网查询当前登录的账号名"),
) -> None:
    """查看本地认证状态(默认不发起网络请求)."""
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

    if remote:
        with build_client(settings) as client:
            user = UserService(client).info()
        typer.echo(f"  当前账号  : {user.baidu_name}(uk={user.uk})")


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
