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


class UploadCancelledError(UploadError):
    """上传任务被取消."""


class DownloadError(BaiduAutomationError):
    """下载流程失败."""

    exit_code = 6


class DownloadCancelledError(DownloadError):
    """下载任务被取消."""


class TaskError(BaiduAutomationError):
    """任务状态或任务操作非法."""

    exit_code = 7


class StorageError(BaiduAutomationError):
    """本地持久化失败: 令牌文件损坏、加密不可用等."""

    exit_code = 10


class CompressError(BaiduAutomationError):
    """本地压缩流程失败: 7z 缺失、压缩失败、校验不通过等."""

    exit_code = 11


class NetworkError(BaiduAutomationError):
    """网络层失败: 连接失败、超时、DNS 解析错误等."""

    exit_code = 8

    def __init__(self, message: str, *, detail: str | None = None) -> None:
        super().__init__(message, detail=detail)
        self.retryable = True


class HTTPError(BaiduAutomationError):
    """HTTP 状态码异常(4xx/5xx)."""

    exit_code = 9

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        body: str | None = None,
        detail: str | None = None,
    ) -> None:
        super().__init__(message, detail=detail)
        self.status_code = status_code
        self.body = body

    @property
    def retryable(self) -> bool:
        """5xx 与 429 可重试, 其余 4xx 视为客户端错误."""
        return self.status_code is not None and (self.status_code >= 500 or self.status_code == 429)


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
    (CompressError, "COMPRESS"),
)


def error_code(exc: BaiduAutomationError) -> str:
    """把异常映射为稳定的类别字符串, 供 CLI 与 HTTP 输出共用."""
    for exc_type, code in _ERROR_CODES:
        if isinstance(exc, exc_type):
            return code
    return "ERROR"
