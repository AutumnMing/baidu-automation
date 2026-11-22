"""CLI 内部依赖装配.

实际装配逻辑已下沉到 `runtime`; 这里保留转发, 让命令模块
不必直接依赖内部路径, 也避免测试导入大范围改动.
"""

from __future__ import annotations

import json
from typing import Any

import typer

from baidu_automation.core.config import Settings, get_settings
from baidu_automation.runtime import build_client, build_tasks, run_batch

__all__ = [
    "build_client",
    "build_tasks",
    "current_settings",
    "emit_json",
    "format_bytes",
    "run_batch",
]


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


def emit_json(data: Any) -> None:
    typer.echo(json.dumps(data, ensure_ascii=False, indent=2, default=str))
