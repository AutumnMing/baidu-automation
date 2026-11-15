"""核心基础模块: 配置、异常、日志、常量与枚举."""

from __future__ import annotations

from baidu_automation.core.config import Settings, get_settings, reset_settings
from baidu_automation.core.exceptions import (
    APIError,
    AuthenticationError,
    BaiduAutomationError,
    ConfigError,
    DownloadError,
    TaskError,
    UploadError,
)

__all__ = [
    "APIError",
    "AuthenticationError",
    "BaiduAutomationError",
    "ConfigError",
    "DownloadError",
    "Settings",
    "TaskError",
    "UploadError",
    "get_settings",
    "reset_settings",
]
