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
from baidu_automation.cli.task import task_app
from baidu_automation.cli.upload import upload_app
from baidu_automation.cli.user import user_app
from baidu_automation.core.config import Settings, get_settings, resolve_account
from baidu_automation.core.constants import APP_NAME, DESCRIPTION
from baidu_automation.core.exceptions import BaiduAutomationError, ConfigError
from baidu_automation.core.logging import setup_logging
from baidu_automation.storage.migrator import StorageMigrator

app = typer.Typer(help=DESCRIPTION, no_args_is_help=True, add_completion=False)
config_app = typer.Typer(help="查看与检查本地配置", no_args_is_help=True)
app.add_typer(config_app, name="config")
app.add_typer(auth_app, name="auth")
app.add_typer(account_app, name="account")
app.add_typer(user_app, name="user")
app.add_typer(files_app, name="files")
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
