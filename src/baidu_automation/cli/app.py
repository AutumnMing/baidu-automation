"""CLI 主程序: 命令组注册与全局选项.

本层只负责参数解析与输出, 不发起 HTTP 请求, 也不包含业务编排.
"""

from __future__ import annotations

import typer

from baidu_automation import __version__
from baidu_automation.cli import output
from baidu_automation.cli.account import account_app
from baidu_automation.cli.auth import auth_app
from baidu_automation.cli.compress import compress_app
from baidu_automation.cli.download import download_app
from baidu_automation.cli.files import files_app
from baidu_automation.cli.share import share_app
from baidu_automation.cli.task import task_app
from baidu_automation.cli.upload import upload_app
from baidu_automation.cli.user import user_app
from baidu_automation.core.config import Settings, get_settings, resolve_account
from baidu_automation.core.constants import APP_NAME, DESCRIPTION
from baidu_automation.core.exceptions import BaiduAutomationError, ConfigError
from baidu_automation.core.logging import setup_logging
from baidu_automation.storage.migrator import StorageMigrator
from baidu_automation.storage.profile_config import set_profile_config

app = typer.Typer(help=DESCRIPTION, no_args_is_help=True, add_completion=False)
config_app = typer.Typer(help="查看与检查本地配置", no_args_is_help=True)
app.add_typer(config_app, name="config")
app.add_typer(auth_app, name="auth")
app.add_typer(account_app, name="account")
app.add_typer(user_app, name="user")
app.add_typer(files_app, name="files")
app.add_typer(share_app, name="share")
app.add_typer(upload_app, name="upload")
app.add_typer(download_app, name="download")
app.add_typer(compress_app, name="compress")
app.add_typer(task_app, name="task")


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"{APP_NAME} {__version__}")
        raise typer.Exit()


def _json_version_callback(value: int) -> int:
    if value not in (1, 2):
        raise typer.BadParameter("只支持 1 或 2")
    return value


@app.callback()
def main(
    ctx: typer.Context,
    version: bool = typer.Option(
        False,
        "--version",
        "-V",
        callback=_version_callback,
        is_eager=True,
        help="显示版本号并退出",
    ),
    verbose: bool = typer.Option(False, "--verbose", "-v", help="输出 DEBUG 级别日志"),
    account: str | None = typer.Option(
        None,
        "--account",
        "-a",
        help="账户别名, 缺省依次取 BD_ACCOUNT / active_profile / default",
    ),
    json_version: int = typer.Option(
        1,
        "--json-version",
        callback=_json_version_callback,
        help="JSON 输出格式: 1=历史形状, 2=统一外壳",
    ),
) -> None:
    """百度网盘自动化 CLI."""
    output.configure(json_version)
    settings = get_settings()
    settings = settings.with_account(resolve_account(account, settings))
    setup_logging(
        "DEBUG" if verbose else settings.log_level,
        log_file=settings.log_dir / "bd.log",
        account=settings.profile_name,
    )
    StorageMigrator.migrate(settings)
    ctx.obj = settings


@app.command()
def version() -> None:
    """显示版本号."""
    typer.echo(f"{APP_NAME} {__version__}")


@app.command()
def serve(
    ctx: typer.Context,
    host: str = typer.Option("127.0.0.1", "--host", help="监听地址, 只允许回环地址"),
    port: int = typer.Option(8765, "--port", help="监听端口"),
) -> None:
    """启动本地 HTTP 服务(需要安装 server 依赖)."""
    settings: Settings = ctx.obj or get_settings()
    if host not in ("127.0.0.1", "localhost", "::1"):
        raise ConfigError("只允许监听回环地址", detail=host)
    settings.require_server_token()
    try:
        import uvicorn
    except ImportError as exc:
        raise ConfigError(
            "未安装 server 依赖",
            detail='pip install -e ".[server]"',
        ) from exc

    from baidu_automation.server import create_app

    typer.echo(f"服务地址: http://{host}:{port}  OpenAPI: http://{host}:{port}/docs")
    uvicorn.run(
        create_app(settings),
        host=host,
        port=port,
        log_level=settings.log_level.lower(),
    )


@app.command()
def mcp(ctx: typer.Context) -> None:
    """以 MCP stdio 服务运行(需要安装 mcp 依赖)."""
    settings: Settings = ctx.obj or get_settings()
    try:
        from baidu_automation.mcp_server import run
    except ImportError as exc:
        raise ConfigError("未安装 mcp 依赖", detail='pip install -e ".[mcp]"') from exc
    run(settings.profile_name)


@config_app.command("show")
def config_show(ctx: typer.Context) -> None:
    """显示当前生效的配置, 敏感值已遮蔽."""
    settings: Settings = ctx.obj or get_settings()
    for key, value in settings.to_public_dict().items():
        typer.echo(f"{key:22s} = {value}")


@config_app.command("check")
def config_check(ctx: typer.Context) -> None:
    """检查应用凭据是否齐备."""
    settings: Settings = ctx.obj or get_settings()
    if not settings.is_configured:
        typer.echo("凭据缺失: 请在 .env 中设置 BD_APP_KEY 与 BD_APP_SECRET")
        raise typer.Exit(code=2)
    typer.echo("凭据已配置")
    if settings.app_name:
        typer.echo(f"应用目录: {settings.app_dir}")


def _parse_bool(value: str) -> bool:
    lowered = value.strip().lower()
    if lowered in {"true", "1", "yes", "on"}:
        return True
    if lowered in {"false", "0", "no", "off"}:
        return False
    raise ConfigError("布尔值只能是 true 或 false", detail=value)


@config_app.command("set")
def config_set(
    ctx: typer.Context,
    key: str = typer.Argument(..., help="配置项, 目前只支持 allow_arbitrary_path"),
    value: str = typer.Argument(..., help="true 或 false"),
) -> None:
    """修改账户级配置.

    allow_arbitrary_path 设为 true 前会联网探测真实权限:
    有权限才写入 true, 否则(含探测失败)写入 false 并提示原因.
    """
    if key != "allow_arbitrary_path":
        raise ConfigError("不支持的配置项", detail=f"{key}; 目前只支持 allow_arbitrary_path")
    settings: Settings = ctx.obj or get_settings()
    wanted = _parse_bool(value)

    final = wanted
    reason = ""
    if wanted:
        from baidu_automation.runtime import build_client
        from baidu_automation.services.path_permission import (
            PermissionResult,
            probe_arbitrary_path,
            write_cache,
        )

        # 复制一份并关掉开关, 避免 build_client 里再探测一次
        probe_settings = settings.model_copy(update={"allow_arbitrary_path": False})
        try:
            with build_client(probe_settings) as client:
                result = probe_arbitrary_path(client)
        except BaiduAutomationError as exc:
            result = PermissionResult(False, False, f"探测失败: {exc}")
        write_cache(settings.profile_dir, settings.app_name, result)
        final, reason = result.granted, result.reason
    else:
        from baidu_automation.services.path_permission import clear_cache

        clear_cache(settings.profile_dir)

    path = set_profile_config(settings.profile_dir, key, final)
    if settings._is_locked_field(key):
        typer.echo("注意: 环境变量或显式参数优先于账户配置, 本次写入暂不生效")
    if wanted and not final:
        typer.secho(
            f"无权限, allow_arbitrary_path 已写入 false: {reason} ({path})",
            fg=typer.colors.YELLOW,
            err=True,
        )
        raise typer.Exit(code=1)
    typer.echo(
        f"allow_arbitrary_path = {str(final).lower()} (账户: {settings.profile_name}, {path})"
    )


def run() -> None:
    """控制台脚本入口, 统一把项目异常转成退出码."""
    try:
        app()
    except BaiduAutomationError as exc:
        if output.json_active():
            output.emit_error(exc)
        else:
            typer.secho(f"错误: {exc}", fg=typer.colors.RED, err=True)
        raise SystemExit(exc.exit_code) from exc
