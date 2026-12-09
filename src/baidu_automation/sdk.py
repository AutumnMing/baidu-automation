"""公开 SDK 门面.

其他项目只应依赖这里暴露的 `Baidu`;
`adapters/` 与 `api/` 属于内部实现, 不承诺稳定.
"""

from __future__ import annotations

from baidu_automation.adapters.baidu.client import BaiduClient
from baidu_automation.core.config import Settings, get_settings, resolve_account
from baidu_automation.runtime import build_client, build_tasks
from baidu_automation.services.batch_service import BatchService
from baidu_automation.services.download_service import DownloadService
from baidu_automation.services.file_service import FileService
from baidu_automation.services.path_permission import enforce_path_permission
from baidu_automation.services.share_service import ShareService
from baidu_automation.services.upload_service import UploadService
from baidu_automation.services.user_service import UserService
from baidu_automation.tasks.manager import TaskManager


class Baidu:
    """百度网盘能力的公开入口.

    持有 HTTP 连接与任务管理器, 使用完应调用 `close()` 或作为上下文管理器:

        with Baidu.from_account("work") as bd:
            bd.files.list_dir("/apps/demo")
    """

    def __init__(
        self,
        settings: Settings,
        client: BaiduClient,
        tasks: TaskManager,
    ) -> None:
        self.settings = settings
        self.tasks = tasks
        self.files = FileService(client)
        self.share = ShareService(client)
        self.user = UserService(client)
        self.upload = UploadService(client)
        self.download = DownloadService(client)
        self.batches = BatchService(
            settings,
            tasks,
            upload=self.upload,
            download=self.download,
            files=self.files,
        )
        self._client = client

    @classmethod
    def from_account(
        cls,
        account: str | None = None,
        *,
        settings: Settings | None = None,
        verify: bool = True,
    ) -> Baidu:
        """复用本机已登录账户.

        `account` 为空时按 BD_ACCOUNT / active_profile / default 解析;
        `verify` 控制是否校验令牌与账户档绑定的百度账号一致.
        """
        base = settings or get_settings()
        resolved = base.with_account(resolve_account(account, base))
        return cls._open(resolved, verify=verify)

    @classmethod
    def from_settings(
        cls,
        settings: Settings,
        *,
        verify: bool = True,
    ) -> Baidu:
        """按 `settings.account` 从令牌存储取令牌并刷新."""
        return cls._open(settings, verify=verify)

    @classmethod
    def from_token(
        cls,
        access_token: str,
        *,
        settings: Settings | None = None,
        app_name: str | None = None,
        app_id: str | None = None,
        allow_arbitrary_path: bool = False,
    ) -> Baidu:
        """使用外部注入的令牌, 不读写本地令牌存储.

        用于 CI、容器与远程机器. 显式参数优先于宿主机环境变量;
        如果要求完全不受宿主机 `.env` 影响, 传入 `Settings(_env_file=None)`.
        """
        base = settings or Settings()
        updates: dict[str, object] = {"allow_arbitrary_path": allow_arbitrary_path}
        if app_name is not None:
            updates["app_name"] = app_name
        if app_id is not None:
            updates["app_id"] = app_id
        resolved = base.model_copy(update=updates)

        client = BaiduClient(resolved, access_token=access_token)
        try:
            # 外部注入令牌没有账户档可缓存, 每次都联网探测
            enforce_path_permission(client, resolved, use_cache=False)
            tasks = build_tasks(resolved)
        except Exception:
            client.close()
            raise
        return cls(resolved, client, tasks)

    def close(self) -> None:
        """关闭底层 HTTP 连接."""
        self._client.close()

    def __enter__(self) -> Baidu:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    def __repr__(self) -> str:
        state = "已认证" if self._client.is_authenticated else "未认证"
        return f"Baidu(账户={self.settings.profile_name}, {state})"

    # --- 内部

    @classmethod
    def _open(cls, settings: Settings, *, verify: bool) -> Baidu:
        client = build_client(settings, verify=verify)
        try:
            tasks = build_tasks(settings)
        except Exception:
            client.close()
            raise
        return cls(settings, client, tasks)
