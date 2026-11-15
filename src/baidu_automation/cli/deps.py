"""CLI 内部依赖装配.

CLI 命令只调用这里暴露的构造函数, 不直接拼接 service 与 transport.
"""

from __future__ import annotations

import typer

from baidu_automation.adapters.baidu.client import BaiduClient
from baidu_automation.core.config import Settings, get_settings
from baidu_automation.services.auth_service import AuthService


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


def build_client(settings: Settings) -> BaiduClient:
    """用本地已保存的令牌构建客户端, 临近过期会先刷新."""
    service = AuthService(settings)
    try:
        token = service.ensure_valid()
        return BaiduClient(settings, access_token=token.access_token)
    finally:
        service.close()
