"""统一异常体系.

约定:
- 所有项目异常都继承 BaiduAutomationError, 便于 CLI 顶层统一捕获.
- 异常消息可以携带诊断信息, 但不得包含 token 等敏感值.
- exit_code 用于 CLI 退出码, 便于脚本判断失败类型.
"""

from __future__ import annotations


class BaiduAutomationError(Exception):
    """项目异常基类."""

    exit_code = 1

    def __init__(self, message: str, *, detail: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.detail = detail

    def __str__(self) -> str:
        if self.detail:
            return f"{self.message} ({self.detail})"
        return self.message


class ConfigError(BaiduAutomationError):
    """配置缺失或非法."""

    exit_code = 2


class AuthenticationError(BaiduAutomationError):
    """未授权、token 失效或授权流程失败."""

    exit_code = 3


class APIError(BaiduAutomationError):
    """接口返回业务错误码."""

    exit_code = 4

    def __init__(
        self,
        message: str,
        *,
        errno: int | None = None,
        request_id: str | None = None,
        detail: str | None = None,
    ) -> None:
        super().__init__(message, detail=detail)
        self.errno = errno
        self.request_id = request_id


class UploadError(BaiduAutomationError):
    """上传流程失败."""

    exit_code = 5


class DownloadError(BaiduAutomationError):
    """下载流程失败."""

    exit_code = 6


class TaskError(BaiduAutomationError):
    """任务状态或任务操作非法."""

    exit_code = 7
