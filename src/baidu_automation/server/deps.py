"""FastAPI 依赖: 账户解析与对象构建."""

from __future__ import annotations

from collections.abc import Callable, Iterator

from fastapi import Header, Request

from baidu_automation.core.config import Settings, resolve_account
from baidu_automation.runtime import build_tasks
from baidu_automation.sdk import Baidu
from baidu_automation.tasks.manager import TaskManager

BaiduFactory = Callable[[str | None], Baidu]


def resolved_settings(base: Settings, account: str | None) -> Settings:
    """按请求头账户解析出生效配置."""
    return base.with_account(resolve_account(account, base))


def get_baidu(
    request: Request,
    account: str | None = Header(default=None, alias="X-BD-Account"),
) -> Iterator[Baidu]:
    """构建请求级客户端, 请求结束后关闭连接."""
    factory: BaiduFactory = request.app.state.baidu_factory
    bd = factory(account)
    try:
        yield bd
    finally:
        bd.close()


def get_tasks(
    request: Request,
    account: str | None = Header(default=None, alias="X-BD-Account"),
) -> TaskManager:
    """只访问任务库时使用, 不构建 HTTP 客户端."""
    settings = resolved_settings(request.app.state.settings, account)
    return build_tasks(settings)
