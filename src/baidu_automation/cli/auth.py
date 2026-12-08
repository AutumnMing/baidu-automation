"""auth 命令组: 登录、状态与登出."""

from __future__ import annotations

import typer

from baidu_automation.adapters.baidu.client import BaiduClient
from baidu_automation.adapters.baidu.models import DeviceCodeResponse, UserInfo
from baidu_automation.cli.deps import build_client, current_settings
from baidu_automation.core.config import Settings
from baidu_automation.core.constants import DEFAULT_ACCOUNT, DEFAULT_SCOPE, OAUTH_BASE
from baidu_automation.core.exceptions import BaiduAutomationError, ConfigError
from baidu_automation.services.auth_service import REFRESH_AHEAD_SECONDS, AuthService
from baidu_automation.services.file_service import FileService, PathScope, ScopeProbe
from baidu_automation.services.user_service import UserService
from baidu_automation.storage.profile_store import ProfileStore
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


def _report_account(settings: Settings, token: TokenData) -> UserInfo | None:
    """登录后回显账号并返回账号信息, 便于确认授权的是目标账号."""
    try:
        with BaiduClient(settings, access_token=token.access_token) as client:
            user = UserService(client).info()
    except BaiduAutomationError:
        typer.echo("登录成功(未能查询账号信息)")
        return None
    typer.echo(f"登录成功: {user.baidu_name}(uk={user.uk})")
    return user


def _resolve_settings(ctx: typer.Context, account: str | None) -> Settings:
    """优先取子命令传入的 --account, 否则沿用根回调上下文."""
    settings = current_settings(ctx)
    return settings.with_account(account) if account else settings


@auth_app.command("login")
def login(
    ctx: typer.Context,
    account: str | None = typer.Option(None, "--account", "-a", help="账户别名"),
    use_code: bool = typer.Option(
        False, "--code", help="授权码模式(强制输入账号密码, 便于指定账号)"
    ),
    force: bool = typer.Option(
        False, "--force", help="账户档已绑定其他百度账号或重复绑定时强制覆盖"
    ),
) -> None:
    """登录百度账号并保存令牌.

    多账号场景建议使用 --code: 授权页会强制输入账号密码, 不使用浏览器已有登录态。
    """
    settings = _resolve_settings(ctx, account)
    typer.echo(f"账户: {settings.profile_name}")
    if settings.profile_name != DEFAULT_ACCOUNT and not use_code:
        typer.echo("提示: 多账户场景建议加 --code, 避免沿用浏览器当前登录账号导致串号")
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

        user = _report_account(settings, token)
        if user is not None:
            service.bind_identity(
                uk=user.uk,
                baidu_name=user.baidu_name,
                force=force,
                clear_on_conflict=True,
            )
    finally:
        service.close()
    typer.echo(f"scope={token.scope}")
    typer.echo(f"令牌已保存到 {service.store.path}")


_SCOPE_LABELS = {
    PathScope.FULL: "全盘",
    PathScope.APP_ONLY: "仅应用目录",
    PathScope.UNKNOWN: "无法判定",
}


def _scope_text(settings: Settings, probe: ScopeProbe) -> str:
    """把目录范围探测结果格式化为一行说明."""
    text = (
        f"列表 {_SCOPE_LABELS[probe.list_scope]}; 受限接口 {_SCOPE_LABELS[probe.restricted_scope]}"
    )
    if probe.list_scope is PathScope.APP_ONLY:
        text += f"({settings.app_dir or '应用目录'})"
    return text


@auth_app.command("status")
def status(
    ctx: typer.Context,
    account: str | None = typer.Option(None, "--account", "-a", help="账户别名"),
    remote: bool = typer.Option(
        False, "--remote", help="联网查询当前登录的账号名与应用可访问的目录范围"
    ),
) -> None:
    """查看本地认证状态(默认不发起网络请求)."""
    settings = _resolve_settings(ctx, account)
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
    typer.echo(f"已登录 (账户: {settings.profile_name})")
    typer.echo(f"  scope     : {state.scope or '(未记录)'}")
    typer.echo(f"  剩余有效期: {days} 天")
    typer.echo(f"  配置目录  : {settings.profile_dir}")
    typer.echo(f"  令牌文件  : {path}")
    if state.expired:
        typer.echo("  注意      : 令牌已过期, 下次调用会自动尝试刷新")
    elif state.expires_in_seconds < REFRESH_AHEAD_SECONDS:
        typer.echo("  注意      : 令牌即将过期, 下次调用会自动刷新")

    if remote:
        with build_client(settings) as client:
            user = UserService(client).info()
            try:
                probe = FileService(client).probe_scope()
            except BaiduAutomationError:
                probe = ScopeProbe(PathScope.UNKNOWN, PathScope.UNKNOWN)
        typer.echo(f"  当前账号  : {user.baidu_name}(uk={user.uk})")
        typer.echo(f"  目录范围  : {_scope_text(settings, probe)}")
        meta = ProfileStore(settings.user_config_dir).load(settings.profile_name)
        if meta is None or not meta.is_bound:
            bind_service = AuthService(settings)
            try:
                bind_service.bind_identity(uk=user.uk, baidu_name=user.baidu_name)
            except ConfigError as exc:
                typer.echo(f"  注意      : 身份回填失败 - {exc.message} ({exc.detail})")
            finally:
                bind_service.close()
        if probe.list_scope is PathScope.APP_ONLY and settings.allow_arbitrary_path:
            typer.echo(
                "  建议      : 设置 BD_ALLOW_ARBITRARY_PATH=false, 让 CLI 在本地拦截越界路径"
            )
        elif probe.restricted_scope is PathScope.APP_ONLY:
            typer.echo("  说明      : 可浏览全盘, 但下载/元信息等受限接口仅应用目录")


@auth_app.command("refresh")
def refresh(
    ctx: typer.Context,
    account: str | None = typer.Option(None, "--account", "-a", help="账户别名"),
) -> None:
    """手动刷新访问令牌."""
    settings = _resolve_settings(ctx, account)
    service = AuthService(settings)
    try:
        token = service.refresh()
    finally:
        service.close()
    days = token.expires_in_seconds() // 86400
    typer.echo(f"令牌已刷新 (账户: {settings.profile_name}, 剩余有效期: {days} 天)")


@auth_app.command("logout")
def logout(
    ctx: typer.Context,
    account: str | None = typer.Option(None, "--account", "-a", help="账户别名"),
) -> None:
    """删除本地令牌."""
    settings = _resolve_settings(ctx, account)
    service = AuthService(settings)
    try:
        service.logout()
    finally:
        service.close()
    typer.echo(f"已退出登录 (账户: {settings.profile_name}), 本地令牌已删除")
