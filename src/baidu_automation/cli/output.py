"""CLI 结构化输出.

schema 1 保持历史形状; schema 2 使用统一外壳:
成功输出 {"ok": true, "schema": 2, "data": ...} 到 stdout,
失败输出 {"ok": false, "schema": 2, "error": {...}} 到 stderr.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

import typer

from baidu_automation.core.exceptions import (
    APIError,
    AuthenticationError,
    BaiduAutomationError,
    ConfigError,
    DownloadError,
    HTTPError,
    NetworkError,
    StorageError,
    TaskError,
    UploadError,
)

SCHEMA_VERSION = 2

_ERROR_CODES: tuple[tuple[type[BaiduAutomationError], str], ...] = (
    (ConfigError, "CONFIG"),
    (AuthenticationError, "AUTHENTICATION"),
    (APIError, "API"),
    (UploadError, "UPLOAD"),
    (DownloadError, "DOWNLOAD"),
    (TaskError, "TASK"),
    (NetworkError, "NETWORK"),
    (HTTPError, "HTTP"),
    (StorageError, "STORAGE"),
)


@dataclass
class _OutputState:
    json_enabled: bool = False
    json_version: int = 1


_STATE = _OutputState()


def configure(json_version: int) -> None:
    """每次 CLI 启动时重置输出状态."""
    if json_version not in (1, SCHEMA_VERSION):
        raise typer.BadParameter("--json-version 只支持 1 或 2")
    _STATE.json_version = json_version
    _STATE.json_enabled = False


def bind_json(enabled: bool) -> None:
    """绑定命令级 --json 开关, 每个带该选项的命令开头调用."""
    _STATE.json_enabled = enabled


def json_active() -> bool:
    """当前是否按 schema 2 输出结构体."""
    return _STATE.json_enabled and _STATE.json_version >= SCHEMA_VERSION


def emit_json(data: Any) -> None:
    """输出成功数据; schema 1 保持原形状."""
    if json_active():
        _dump({"ok": True, "schema": SCHEMA_VERSION, "data": data})
        return
    _dump(data)


def emit_error(exc: BaiduAutomationError) -> None:
    """输出 schema 2 结构化错误到 stderr."""
    error: dict[str, Any] = {
        "code": _error_code(exc),
        "exit_code": exc.exit_code,
        "message": exc.message,
        "detail": exc.detail,
    }
    if isinstance(exc, APIError):
        error["errno"] = exc.errno
        error["request_id"] = exc.request_id
    if isinstance(exc, HTTPError):
        error["status_code"] = exc.status_code
    _dump({"ok": False, "schema": SCHEMA_VERSION, "error": error}, err=True)


def _error_code(exc: BaiduAutomationError) -> str:
    for exc_type, code in _ERROR_CODES:
        if isinstance(exc, exc_type):
            return code
    return "ERROR"


def _dump(data: Any, *, err: bool = False) -> None:
    typer.echo(json.dumps(data, ensure_ascii=False, indent=2, default=str), err=err)
