"""account 命令组: 账户枚举、默认账户切换、重命名与注销."""

from __future__ import annotations

import typer

from baidu_automation.cli.deps import bind_json, current_settings, emit_json
from baidu_automation.core.config import Settings, normalize_account
from baidu_automation.core.exceptions import ConfigError, StorageError
from baidu_automation.storage.profile_store import ProfileStore
from baidu_automation.storage.token_store import TokenStore

account_app = typer.Typer(help="账户管理", no_args_is_help=True)


def _token_state(settings: Settings) -> str:
    """描述某个账户的本地令牌状态."""
    store = TokenStore.default(settings)
    if not store.exists():
        return "未登录"
    try:
        data = store.load()
    except StorageError:
        return "令牌损坏"
    if data is None:
        return "未登录"
    if data.expires_at <= 0:
        return "已登录"
    if data.is_expired:
        return "已过期"
    return f"已登录(剩余 {data.expires_in_seconds() // 86400} 天)"


@account_app.command("list")
def list_accounts(
    ctx: typer.Context,
    json_out: bool = typer.Option(False, "--json", help="以 JSON 输出"),
) -> None:
    """列出所有账户及其令牌状态."""
    bind_json(json_out)
    settings = current_settings(ctx)
    store = ProfileStore(settings.user_config_dir)
    active = store.active()

    rows = []
    for meta in store.list():
        rows.append(
            {
                "alias": meta.alias,
                "uk": meta.uk,
                "baidu_name": meta.baidu_name,
                "app_name": meta.app_name,
                "active": meta.alias == active,
                "token": _token_state(settings.with_account(meta.alias)),
                "profile_dir": str(store.profile_dir(meta.alias)),
            }
        )

    if json_out:
        emit_json(rows)
        return
    if not rows:
        typer.echo("还没有账户, 请执行 bd auth login -a <别名>")
        return
    for row in rows:
        mark = "*" if row["active"] else " "
        name = row["baidu_name"] or "(未绑定)"
        typer.echo(f"{mark} {row['alias']:<12} uk={row['uk']:<12} {name}  {row['token']}")


@account_app.command("current")
def current(ctx: typer.Context) -> None:
    """显示当前命令生效的账户."""
    settings = current_settings(ctx)
    typer.echo(f"账户     : {settings.profile_name}")
    typer.echo(f"配置目录 : {settings.profile_dir}")


@account_app.command("use")
def use(
    ctx: typer.Context,
    alias: str = typer.Argument(..., help="账户别名"),
) -> None:
    """把指定账户设为默认账户."""
    settings = current_settings(ctx)
    store = ProfileStore(settings.user_config_dir)
    alias = normalize_account(alias)
    if not store.is_account(alias):
        raise ConfigError("账户不存在", detail=f"{alias}; 请先 bd auth login -a {alias}")
    store.set_active(alias)
    typer.echo(f"默认账户已切换为 {alias}")


@account_app.command("rename")
def rename(
    ctx: typer.Context,
    old: str = typer.Argument(..., help="原账户别名"),
    new: str = typer.Argument(..., help="新账户别名"),
) -> None:
    """重命名账户目录并同步元数据."""
    settings = current_settings(ctx)
    store = ProfileStore(settings.user_config_dir)
    old = normalize_account(old)
    store.rename(old, new)
    typer.echo(f"已重命名: {old} -> {normalize_account(new)}")


@account_app.command("remove")
def remove(
    ctx: typer.Context,
    alias: str = typer.Argument(..., help="账户别名"),
    purge: bool = typer.Option(False, "--purge", help="同时删除任务库与日志"),
    yes: bool = typer.Option(False, "--yes", "-y", help="跳过确认"),
) -> None:
    """注销账户(默认保留任务库与日志)."""
    settings = current_settings(ctx)
    store = ProfileStore(settings.user_config_dir)
    alias = normalize_account(alias)
    if not store.exists(alias):
        raise ConfigError("账户不存在", detail=alias)

    action = "删除整个账户数据目录" if purge else "注销该账户(保留任务库)"
    if not yes and not typer.confirm(f"确认{action}: {alias}?"):
        raise typer.Exit(code=1)
    store.remove(alias, purge=purge)
    typer.echo(f"已删除账户: {alias}")
