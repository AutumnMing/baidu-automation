"""account 命令组: 账户枚举、默认账户切换、重命名与注销."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from typing import Any

import typer

from baidu_automation.cli.deps import (
    bind_json,
    build_client,
    current_settings,
    emit_json,
    format_bytes,
)
from baidu_automation.core.config import Settings, normalize_account
from baidu_automation.core.exceptions import BaiduAutomationError, ConfigError, StorageError
from baidu_automation.services.user_service import UserService
from baidu_automation.storage.credential_store import AppCredentials, CredentialStore
from baidu_automation.storage.profile_store import ProfileMeta, ProfileStore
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
        acc_settings = settings.with_account(meta.alias)
        app_name = acc_settings.app_name or meta.app_name
        rows.append(
            {
                "alias": meta.alias,
                "uk": meta.uk,
                "baidu_name": meta.baidu_name,
                "app_name": app_name,
                "credential_source": acc_settings.credential_source,
                "active": meta.alias == active,
                "token": _token_state(acc_settings),
                "profile_dir": str(store.profile_dir(meta.alias)),
            }
        )

    if json_out:
        emit_json(rows)
        return
    if not rows:
        typer.echo("还没有账户, 请执行 bd -a <别名> auth login")
        return
    for row in rows:
        mark = "*" if row["active"] else " "
        name = row["baidu_name"] or "(未绑定)"
        app_label = f"{row['app_name'] or '-'}({row['credential_source']})"
        typer.echo(
            f"{mark} {row['alias']:<12} uk={row['uk']:<12} {name}  app={app_label}  {row['token']}"
        )


@account_app.command("current")
def current(ctx: typer.Context) -> None:
    """显示当前命令生效的账户."""
    settings = current_settings(ctx)
    typer.echo(f"账户     : {settings.profile_name}")
    typer.echo(f"配置目录 : {settings.profile_dir}")


@account_app.command("use")
def use(
    ctx: typer.Context,
    alias: str | None = typer.Argument(None, help="账户别名"),
    interactive: bool = typer.Option(False, "--interactive", "-i", help="交互式选择默认账户"),
) -> None:
    """把指定账户设为默认账户."""
    settings = current_settings(ctx)
    store = ProfileStore(settings.user_config_dir)

    if interactive:
        metas = store.list()
        if not metas:
            raise ConfigError("还没有账户", detail="请先 bd -a <别名> auth login")
        active = store.active()
        for idx, meta in enumerate(metas, start=1):
            mark = "*" if meta.alias == active else " "
            name = meta.baidu_name or "(未绑定)"
            typer.echo(f"{idx}. {mark} {meta.alias:<12} {name}")
        raw = typer.prompt("请选择账户编号或别名").strip()
        if raw.isdigit():
            pos = int(raw)
            if not 1 <= pos <= len(metas):
                raise ConfigError("编号超出范围", detail=raw)
            selected = metas[pos - 1].alias
        else:
            selected = normalize_account(raw)
    elif alias is not None:
        selected = normalize_account(alias)
    else:
        raise ConfigError("请指定账户别名或使用 --interactive")

    if not store.is_account(selected):
        raise ConfigError("账户不存在", detail=f"{selected}; 请先 bd -a {selected} auth login")
    store.set_active(selected)
    typer.echo(f"默认账户已切换为 {selected}")


def _query_account_usage(settings: Settings, meta: ProfileMeta) -> dict[str, Any]:
    """只读查询单个账户的网盘容量, 失败时返回带 error 的占位结果."""
    acc_settings = settings.with_account(meta.alias)
    try:
        with build_client(acc_settings, verify=False) as client:
            quota = UserService(client).quota()
    except BaiduAutomationError as exc:
        return {
            "alias": meta.alias,
            "uk": meta.uk,
            "baidu_name": meta.baidu_name,
            "total": None,
            "used": None,
            "free": None,
            "used_ratio": None,
            "expire": None,
            "error": str(exc),
        }
    return {
        "alias": meta.alias,
        "uk": meta.uk,
        "baidu_name": meta.baidu_name,
        "total": quota.total,
        "used": quota.used,
        "free": quota.free,
        "used_ratio": round(quota.used_ratio, 4),
        "expire": quota.expire,
        "error": None,
    }


@account_app.command("usage")
def usage(
    ctx: typer.Context,
    json_out: bool = typer.Option(False, "--json", help="以 JSON 输出"),
) -> None:
    """只读汇总所有账户的网盘容量使用情况."""
    bind_json(json_out)
    settings = current_settings(ctx)
    store = ProfileStore(settings.user_config_dir)
    metas = store.list()

    if not metas:
        if json_out:
            emit_json([])
        else:
            typer.echo("还没有账户, 请执行 bd -a <别名> auth login")
        return

    with ThreadPoolExecutor(max_workers=min(4, len(metas))) as pool:
        rows = list(pool.map(lambda m: _query_account_usage(settings, m), metas))

    if json_out:
        emit_json(rows)
    else:
        for row in rows:
            if row["error"]:
                typer.echo(f"{row['alias']:<12} 查询失败: {row['error']}")
            else:
                typer.echo(
                    f"{row['alias']:<12} 已用 {format_bytes(row['used'])} / "
                    f"总计 {format_bytes(row['total'])} "
                    f"(剩余 {format_bytes(row['free'])}, {row['used_ratio'] * 100:.1f}%)"
                )

    if any(row["error"] for row in rows):
        raise typer.Exit(code=1)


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


@account_app.command("set-app")
def set_app(
    ctx: typer.Context,
    alias: str = typer.Argument(..., help="账户别名"),
    app_key: str = typer.Option(..., "--app-key", help="开放平台 AppKey"),
    app_secret: str | None = typer.Option(
        None, "--app-secret", help="开放平台 SecretKey(缺省时交互式隐式输入)"
    ),
    app_name: str | None = typer.Option(
        None, "--app-name", help="应用名称(对应网盘 /apps/<app_name>)"
    ),
    app_id: str | None = typer.Option(None, "--app-id", help="开放平台 AppID"),
) -> None:
    """为指定账户配置专属的开放平台应用凭据."""
    settings = current_settings(ctx)
    alias = normalize_account(alias)
    clean_key = app_key.strip()
    if not clean_key:
        raise ConfigError("AppKey 不能为空")

    raw_secret = (
        app_secret if app_secret is not None else typer.prompt("AppSecret", hide_input=True)
    )
    clean_secret = raw_secret.strip()
    if not clean_secret:
        raise ConfigError("AppSecret 不能为空")

    store = ProfileStore(settings.user_config_dir)
    profile_dir = store.profile_dir(alias)
    cred_store = CredentialStore.for_profile(profile_dir)
    existing = cred_store.load()
    prev_settings = settings.with_account(alias)
    old_key = (
        existing.app_key
        if existing is not None
        else (prev_settings.app_key.get_secret_value() if prev_settings.app_key else None)
    )

    cred_store.save(
        AppCredentials(
            app_key=clean_key,
            app_secret=clean_secret,
            app_id=app_id.strip() if app_id else None,
            app_name=app_name.strip() if app_name else None,
        )
    )
    meta = store.load(alias)
    if meta is not None and app_name and app_name.strip():
        store.save(meta.model_copy(update={"app_name": app_name.strip()}))

    token_store = TokenStore(profile_dir / "token.dat")
    if token_store.exists() and old_key != clean_key:
        token_store.clear()
        typer.echo(
            f"检测到 AppKey 变更, 已清除 {alias} 的旧令牌, 请执行 bd -a {alias} auth login 重新登录"
        )

    typer.echo(f"已保存账户 {alias} 的应用凭据 (app_name={app_name or '(未指定)'})")


@account_app.command("clear-app")
def clear_app(
    ctx: typer.Context,
    alias: str = typer.Argument(..., help="账户别名"),
) -> None:
    """清除指定账户的专属应用凭据, 恢复使用全局配置."""
    settings = current_settings(ctx)
    alias = normalize_account(alias)
    store = ProfileStore(settings.user_config_dir)
    profile_dir = store.profile_dir(alias)
    cred_store = CredentialStore.for_profile(profile_dir)
    if not cred_store.exists():
        typer.echo(f"账户 {alias} 未配置专属应用凭据")
        return

    cred_store.clear()
    token_store = TokenStore(profile_dir / "token.dat")
    if token_store.exists():
        token_store.clear()
        typer.echo(f"已清除账户 {alias} 的专属应用凭据及旧令牌, 将回落全局配置; 如需使用请重新登录")
        return
    typer.echo(f"已清除账户 {alias} 的专属应用凭据, 将回落全局配置")
