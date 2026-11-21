"""CLI 内部依赖装配.

CLI 命令只调用这里暴露的构造函数, 不直接拼接 service 与 transport.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

import typer

from baidu_automation.adapters.baidu.client import BaiduClient
from baidu_automation.core.config import Settings, get_settings
from baidu_automation.core.exceptions import AuthenticationError, BaiduAutomationError
from baidu_automation.services.auth_service import AuthService
from baidu_automation.services.user_service import UserService
from baidu_automation.storage.profile_store import ProfileStore
from baidu_automation.storage.task_store import TaskStore
from baidu_automation.tasks.manager import TaskManager

# 本进程内已通过身份校验的 (配置目录, uk), 避免每条命令重复查询
_VERIFIED_ACCOUNTS: set[tuple[str, int]] = set()


def current_settings(ctx: typer.Context) -> Settings:
    """从 Typer 上下文取配置, 兜底回落到全局单例."""
    settings = ctx.obj
    return settings if isinstance(settings, Settings) else get_settings()


def format_bytes(size: int) -> str:
    """把字节数格式化为可读单位."""
    units = ("B", "KB", "MB", "GB", "TB", "PB")
    value = float(size)
    index = 0
    while value >= 1024 and index < len(units) - 1:
        value /= 1024
        index += 1
    return f"{int(value)}B" if index == 0 else f"{value:.1f}{units[index]}"


def build_tasks(settings: Settings, *, recover: bool = False) -> TaskManager:
    """构建任务管理器.

    `recover=True` 会把上次进程中断的 RUNNING 任务标为 PAUSED;
    只读命令不要开启, 否则会把别的进程正在跑的任务误判为中断。
    """
    manager = TaskManager(TaskStore.default(settings))
    if recover:
        manager.recover()
    return manager


def emit_json(data: Any) -> None:
    typer.echo(json.dumps(data, ensure_ascii=False, indent=2, default=str))


def run_batch[T, R](
    items: Iterable[T],
    worker: Callable[[T], R],
    *,
    max_workers: int,
) -> list[tuple[T, Exception | None]]:
    """并发执行, 返回 (item, 异常或 None); 单个失败不影响其他项."""
    results: list[tuple[T, Exception | None]] = []
    with ThreadPoolExecutor(max_workers=max(1, max_workers)) as pool:
        futures = {pool.submit(worker, item): item for item in items}
        for future in as_completed(futures):
            item = futures[future]
            try:
                future.result()
            except Exception as exc:  # noqa: BLE001 - 需要收集每个任务的失败原因
                results.append((item, exc))
            else:
                results.append((item, None))
    return results


def build_client(settings: Settings) -> BaiduClient:
    """用本地已保存的令牌构建客户端, 临近过期会先刷新."""
    service = AuthService(settings)
    try:
        token = service.ensure_valid()
    finally:
        service.close()

    client = BaiduClient(settings, access_token=token.access_token)
    if settings.verify_account:
        try:
            _verify_account(client, settings)
        except BaiduAutomationError:
            client.close()
            raise
    return client


def _verify_account(client: BaiduClient, settings: Settings) -> None:
    """校验当前令牌与账户档绑定的百度账号是否一致."""
    meta = ProfileStore(settings.user_config_dir).load(settings.profile_name)
    if meta is None or not meta.is_bound:
        return
    cache_key = (str(settings.profile_dir), meta.uk)
    if cache_key in _VERIFIED_ACCOUNTS:
        return
    uk = UserService(client).info().uk
    if uk != meta.uk:
        raise AuthenticationError(
            "令牌与账户档绑定的账号不一致",
            detail=(
                f"账户 {settings.profile_name} 绑定 uk={meta.uk}, 当前令牌 uk={uk}; "
                "请重新登录该账户, 或改用正确的 --account"
            ),
        )
    _VERIFIED_ACCOUNTS.add(cache_key)
