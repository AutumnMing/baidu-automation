"""百度网盘自动化工具包.

公开 API 只包含本模块导出的符号; 其他模块属于内部实现, 不承诺稳定.
"""

from __future__ import annotations

from baidu_automation.adapters.baidu.download import DownloadResult
from baidu_automation.adapters.baidu.models import (
    FileEntry,
    ParsedShareLink,
    Quota,
    ShareBrowseResult,
    ShareCreateResult,
    ShareFileEntry,
    ShareRecord,
    ShareRecordPage,
    ShareTransferResult,
    UserInfo,
)
from baidu_automation.adapters.baidu.progress import DownloadProgress, UploadProgress
from baidu_automation.adapters.baidu.upload import UploadResult
from baidu_automation.core.config import Settings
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
from baidu_automation.sdk import Baidu
from baidu_automation.services.auth_service import AuthStatus
from baidu_automation.services.batch_service import BatchItemResult, BatchResult
from baidu_automation.services.file_service import ListResult
from baidu_automation.tasks.models import Task
from baidu_automation.tasks.states import TaskStatus, TaskType

__version__ = "0.2.0"

__all__ = [
    # 门面
    "Baidu",
    # 配置
    "Settings",
    # 数据模型
    "AuthStatus",
    "BatchItemResult",
    "BatchResult",
    "DownloadProgress",
    "DownloadResult",
    "FileEntry",
    "ListResult",
    "ParsedShareLink",
    "Quota",
    "ShareBrowseResult",
    "ShareCreateResult",
    "ShareFileEntry",
    "ShareRecord",
    "ShareRecordPage",
    "ShareTransferResult",
    "Task",
    "TaskStatus",
    "TaskType",
    "UploadProgress",
    "UploadResult",
    "UserInfo",
    # 异常
    "APIError",
    "AuthenticationError",
    "BaiduAutomationError",
    "ConfigError",
    "DownloadError",
    "HTTPError",
    "NetworkError",
    "StorageError",
    "TaskError",
    "UploadError",
    # 版本
    "__version__",
]
