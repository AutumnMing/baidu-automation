"""公开 API 契约测试.

导出面或签名变化时, 必须同步更新 docs/对外能力方案.md 与 README.
"""

from __future__ import annotations

import inspect
from types import SimpleNamespace

import baidu_automation as pkg

EXPECTED_EXPORTS = {
    "Baidu",
    "Settings",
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
    "__version__",
}


def test_all_matches_expected_exports():
    assert set(pkg.__all__) == EXPECTED_EXPORTS


def test_every_export_is_present():
    for name in EXPECTED_EXPORTS:
        assert getattr(pkg, name) is not None


def test_version():
    assert pkg.__version__ == "0.2.0"


def test_constructor_signatures_are_stable():
    account = inspect.signature(pkg.Baidu.from_account).parameters
    assert list(account) == ["account", "settings", "verify"]
    assert account["account"].default is None
    assert account["verify"].default is True

    settings = inspect.signature(pkg.Baidu.from_settings).parameters
    assert list(settings) == ["settings", "verify"]
    assert settings["verify"].default is True

    token = inspect.signature(pkg.Baidu.from_token).parameters
    assert list(token) == [
        "access_token",
        "settings",
        "app_name",
        "app_id",
        "allow_arbitrary_path",
    ]
    assert token["allow_arbitrary_path"].default is False


def test_instance_exposes_services():
    settings = pkg.Settings()
    client = SimpleNamespace(settings=settings)
    bd = pkg.Baidu(settings, client, object())  # type: ignore[arg-type]

    for name in ("settings", "tasks", "files", "user", "upload", "download", "batches"):
        assert hasattr(bd, name)
    assert callable(bd.close)
