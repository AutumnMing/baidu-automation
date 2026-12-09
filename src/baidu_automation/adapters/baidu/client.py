"""百度网盘客户端入口.

负责组装传输层、认证状态与各接口封装; 不承载业务流程(那是 services/ 的职责).
"""

from __future__ import annotations

from baidu_automation.adapters.baidu.auth import TokenAuth
from baidu_automation.adapters.baidu.download import DownloadAdapter, TransferDownloadSource
from baidu_automation.adapters.baidu.transport import HttpTransport
from baidu_automation.adapters.baidu.upload import UploadAdapter
from baidu_automation.api.files import FilesAPI
from baidu_automation.api.share import ShareAPI
from baidu_automation.api.transfer import TransferAPI
from baidu_automation.api.user import UserAPI
from baidu_automation.core.config import Settings, get_settings


class BaiduClient:
    """对外统一入口."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        access_token: str | None = None,
        transport: HttpTransport | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.auth = TokenAuth(access_token)
        self.transport = transport or HttpTransport(
            timeout=self.settings.request_timeout,
            max_attempts=self.settings.retry_attempts,
        )
        self.user = UserAPI(self.transport, self.auth)
        self.files = FilesAPI(self.transport, self.auth)
        self.share = ShareAPI(self.transport, self.auth)
        self.transfer = TransferAPI(self.transport, self.auth)
        self.upload = UploadAdapter(
            self.transfer,
            state_dir=self.settings.profile_dir / "upload_state",
        )
        self.download = DownloadAdapter(
            TransferDownloadSource(self.transfer),
            max_attempts=self.settings.retry_attempts,
        )

    @property
    def is_authenticated(self) -> bool:
        return self.auth.is_authenticated

    def set_token(self, access_token: str) -> None:
        self.auth.set_token(access_token)

    def close(self) -> None:
        self.transport.close()

    def __enter__(self) -> BaiduClient:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    def __repr__(self) -> str:
        state = "已认证" if self.is_authenticated else "未认证"
        return f"BaiduClient({state})"
