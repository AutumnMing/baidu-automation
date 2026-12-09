"""越界路径权限探测与缓存.

`allow_arbitrary_path=True` 只是用户的声明, 是否真有权限由服务端决定.
这里联网探测一次, 无权限(或结果不明)时把开关降级为 False;
明确结论按账户缓存到 `profile_dir/path_scope.json`, 24 小时后重新探测.

判定标准: `list` 根目录成功, 且根目录下第一个条目的 `filemetas` 也成功.
不使用 `listall`: 旧应用在应用目录外也会对它返回 20020, 会造成误判.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from pathlib import Path

from baidu_automation.adapters.baidu.client import BaiduClient
from baidu_automation.core.config import Settings
from baidu_automation.core.enums import ErrorCode
from baidu_automation.core.exceptions import APIError, BaiduAutomationError
from baidu_automation.core.logging import get_logger

logger = get_logger()

CACHE_FILE = "path_scope.json"
CACHE_TTL_SECONDS = 24 * 3600
_DENIED_ERRNOS = (ErrorCode.PATH_OUT_OF_SCOPE, ErrorCode.UPLOAD_PATH_ERROR)


@dataclass(frozen=True)
class PermissionResult:
    """探测结果.

    `definite` 为 False 表示结果不明(网络错误、未登录等), 不写缓存.
    """

    granted: bool
    definite: bool
    reason: str = ""


def probe_arbitrary_path(client: BaiduClient) -> PermissionResult:
    """联网探测是否有权限访问应用目录之外的路径."""
    try:
        entries = client.files.list_dir("/", limit=1)
        if entries:
            client.files.filemetas([entries[0].path])
    except APIError as exc:
        if exc.errno in _DENIED_ERRNOS:
            return PermissionResult(
                False, True, f"服务端拒绝访问应用目录之外的路径 (errno={exc.errno})"
            )
        return PermissionResult(False, False, f"探测失败: {exc}")
    except BaiduAutomationError as exc:
        return PermissionResult(False, False, f"探测失败: {exc}")
    return PermissionResult(True, True)


def _cache_path(profile_dir: Path) -> Path:
    return profile_dir / CACHE_FILE


def clear_cache(profile_dir: Path) -> None:
    """清空探测缓存; 文件不存在时静默."""
    try:
        _cache_path(profile_dir).unlink(missing_ok=True)
    except OSError as exc:
        logger.warning("清除路径权限缓存失败: %s", exc)


def write_cache(
    profile_dir: Path,
    app_name: str | None,
    result: PermissionResult,
    *,
    now: float | None = None,
) -> None:
    """写入明确的探测结论; 结果不明时不写."""
    if not result.definite:
        return
    payload = {
        "app_name": app_name or "",
        "granted": result.granted,
        "checked_at": time.time() if now is None else now,
    }
    try:
        profile_dir.mkdir(parents=True, exist_ok=True)
        _cache_path(profile_dir).write_text(json.dumps(payload), encoding="utf-8")
    except OSError as exc:
        logger.warning("写入路径权限缓存失败: %s", exc)


def read_cache(
    profile_dir: Path,
    app_name: str | None,
    *,
    now: float | None = None,
) -> PermissionResult | None:
    """读取未过期且应用名一致的缓存; 其余情况返回 None."""
    try:
        raw = json.loads(_cache_path(profile_dir).read_text(encoding="utf-8"))
        granted = bool(raw["granted"])
        cached_app = str(raw["app_name"])
        checked_at = float(raw["checked_at"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    current = time.time() if now is None else now
    if cached_app != (app_name or "") or not 0 <= current - checked_at < CACHE_TTL_SECONDS:
        return None
    reason = "" if granted else "缓存的探测结果: 无越界权限"
    return PermissionResult(granted, True, reason)


def enforce_path_permission(
    client: BaiduClient,
    settings: Settings,
    *,
    use_cache: bool = True,
) -> PermissionResult | None:
    """`allow_arbitrary_path=True` 时校验真实权限, 无权限则本进程内降级为 False.

    开关本来就是 False, 或没有应用目录可锚定时不做任何事, 返回 None.
    """
    if not settings.allow_arbitrary_path or not settings.app_dir:
        return None

    result = read_cache(settings.profile_dir, settings.app_name) if use_cache else None
    if result is None:
        result = probe_arbitrary_path(client)
        if use_cache:
            write_cache(settings.profile_dir, settings.app_name, result)

    if not result.granted:
        object.__setattr__(settings, "allow_arbitrary_path", False)
        logger.warning("allow_arbitrary_path 已降级为 False: %s", result.reason)
    return result
