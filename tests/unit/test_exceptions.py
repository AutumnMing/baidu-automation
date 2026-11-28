"""统一异常体系测试."""

from __future__ import annotations

from baidu_automation.core.exceptions import (
    APIError,
    AuthenticationError,
    BaiduAutomationError,
    CompressError,
    ConfigError,
    DownloadError,
    TaskError,
    UploadError,
)


def test_all_errors_share_base():
    for cls in (
        ConfigError,
        AuthenticationError,
        APIError,
        UploadError,
        DownloadError,
        CompressError,
        TaskError,
    ):
        assert issubclass(cls, BaiduAutomationError)


def test_exit_codes_are_distinct():
    codes = [
        BaiduAutomationError.exit_code,
        ConfigError.exit_code,
        AuthenticationError.exit_code,
        APIError.exit_code,
        UploadError.exit_code,
        DownloadError.exit_code,
        CompressError.exit_code,
        TaskError.exit_code,
    ]
    assert len(set(codes)) == len(codes)


def test_message_includes_detail():
    err = DownloadError("下载失败", detail="HTTP 403")
    assert str(err) == "下载失败 (HTTP 403)"
    assert err.detail == "HTTP 403"


def test_api_error_carries_errno_and_request_id():
    err = APIError("路径越界", errno=20020, request_id="4745823")
    assert err.errno == 20020
    assert err.request_id == "4745823"
    assert isinstance(err, BaiduAutomationError)
