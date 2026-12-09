"""认证服务: 登录、令牌刷新、状态查询与登出."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass

from baidu_automation.adapters.baidu.models import DeviceCodeResponse, TokenResponse
from baidu_automation.adapters.baidu.transport import HttpTransport
from baidu_automation.api.auth import OAuthAPI
from baidu_automation.core.config import Settings, get_settings
from baidu_automation.core.constants import DEVICE_POLL_MIN_INTERVAL
from baidu_automation.core.exceptions import APIError, AuthenticationError, ConfigError
from baidu_automation.core.lock import FileLock
from baidu_automation.core.logging import get_logger
from baidu_automation.services.path_permission import clear_cache
from baidu_automation.storage.profile_store import ProfileMeta, ProfileStore
from baidu_automation.storage.token_store import TokenData, TokenStore

logger = get_logger()

# 剩余有效期不足一天时提前刷新
REFRESH_AHEAD_SECONDS = 24 * 3600


@dataclass
class AuthStatus:
    """本地认证状态快照."""

    configured: bool
    logged_in: bool
    scope: str = ""
    expires_in_seconds: int = 0
    expired: bool = False


class AuthService:
    """编排 OAuth 流程与本地令牌存储."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        store: TokenStore | None = None,
        transport: HttpTransport | None = None,
        oauth: OAuthAPI | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.settings = settings or get_settings()
        self.store = store or TokenStore.default(self.settings)
        self.transport = transport or HttpTransport(
            timeout=self.settings.request_timeout,
            max_attempts=self.settings.retry_attempts,
        )
        self.oauth = oauth or OAuthAPI(self.transport)
        self._sleep = sleep
        self._clock = clock

    # --- 登录

    def login_device(
        self,
        on_device_code: Callable[[DeviceCodeResponse], None] | None = None,
    ) -> TokenData:
        """设备码模式登录: 展示用户码后轮询换取令牌."""
        client_id, client_secret = self.settings.require_credentials()
        device = self.oauth.request_device_code(client_id)
        if on_device_code is not None:
            on_device_code(device)

        interval = max(DEVICE_POLL_MIN_INTERVAL, device.interval)
        max_attempts = max(1, device.expires_in // interval)
        for _ in range(max_attempts):
            self._sleep(interval)
            token = self.oauth.poll_device_token(
                client_id=client_id,
                client_secret=client_secret,
                device_code=device.device_code,
            )
            if token is not None:
                return self._persist_login(token)

        raise AuthenticationError("设备码已过期, 请重新执行 bd auth login")

    def login_code(self, code: str, *, redirect_uri: str = "oob") -> TokenData:
        """授权码模式登录: 用户粘贴回调中的 code."""
        client_id, client_secret = self.settings.require_credentials()
        token = self.oauth.exchange_code(
            client_id=client_id,
            client_secret=client_secret,
            code=code,
            redirect_uri=redirect_uri,
        )
        return self._persist_login(token)

    # --- 令牌

    def load_token(self) -> TokenData | None:
        return self.store.load()

    def ensure_valid(self, *, refresh_before: int = REFRESH_AHEAD_SECONDS) -> TokenData:
        """返回可用令牌, 临近过期时自动刷新."""
        data = self.store.load()
        if data is None:
            raise AuthenticationError("尚未登录, 请执行 bd auth login")

        if data.expires_at and data.expires_at - int(self._clock()) <= refresh_before:
            if not self.settings.auto_refresh:
                # 无人值守环境: 不在后台刷新, 避免用掉一次性 refresh_token
                if data.expires_at <= int(self._clock()):
                    raise AuthenticationError("访问令牌已过期, 且配置为不自动刷新, 请重新授权")
                logger.warning("令牌即将过期, 但已关闭自动刷新")
                return data
            return self.refresh(previous=data)
        return data

    def refresh(self, *, previous: TokenData | None = None) -> TokenData:
        """刷新访问令牌.

        在账户级文件锁内执行: 多个进程同时刷新时, 后拿到锁的进程会复用
        前一个进程写入的新令牌, 避免争抢一次性 refresh_token。
        """
        with FileLock(self.store.path.with_name("token.lock")):
            data = self.store.load()
            if data is None:
                raise AuthenticationError("尚未登录, 请执行 bd auth login")
            if (
                previous is not None
                and previous.access_token
                and data.access_token != previous.access_token
                and (not data.expires_at or data.expires_at > int(self._clock()))
            ):
                # 其他进程已经完成刷新, 直接复用
                return data
            return self._refresh_locked(data)

    def _refresh_locked(self, data: TokenData) -> TokenData:
        """已持有文件锁时的实际刷新流程."""
        if not data.refresh_token:
            self.store.clear()
            raise AuthenticationError("本地没有 refresh_token, 请重新执行 bd auth login")

        client_id, client_secret = self.settings.require_credentials()
        snapshot = data.refresh_token
        try:
            token = self.oauth.refresh(
                client_id=client_id,
                client_secret=client_secret,
                refresh_token=snapshot,
            )
        except (AuthenticationError, APIError) as exc:
            # 官方约定: 刷新失败后旧 refresh_token 立即失效, 只能重新授权。
            # 只有磁盘上的值仍是本次尝试的值时才清除, 避免误删其他进程的新令牌。
            current = self.store.load()
            if current is not None and current.refresh_token == snapshot:
                self.store.clear()
            raise AuthenticationError("刷新令牌失败, 需要重新授权", detail=str(exc)) from exc
        return self._persist(token)

    # --- 状态与登出

    def status(self) -> AuthStatus:
        configured = self.settings.is_configured
        data = self.store.load()
        if data is None:
            return AuthStatus(configured=configured, logged_in=False)

        now = int(self._clock())
        expires_in = max(0, data.expires_at - now) if data.expires_at else 0
        return AuthStatus(
            configured=configured,
            logged_in=True,
            scope=data.scope,
            expires_in_seconds=expires_in,
            expired=bool(data.expires_at) and data.expires_at <= now,
        )

    def _persist_login(self, token: TokenResponse) -> TokenData:
        """登录成功落盘; 账号可能变了, 同时清空路径权限缓存."""
        data = self._persist(token)
        clear_cache(self.settings.profile_dir)
        return data

    def logout(self) -> None:
        self.store.clear()
        clear_cache(self.settings.profile_dir)

    def bind_identity(
        self,
        *,
        uk: int,
        baidu_name: str = "",
        force: bool = False,
        clear_on_conflict: bool = False,
    ) -> ProfileMeta:
        """将当前账户档与百度账号绑定; 冲突时按需清理刚写入的令牌."""
        profile_store = ProfileStore(self.settings.user_config_dir)
        try:
            return profile_store.bind(
                self.settings.profile_name,
                uk=uk,
                baidu_name=baidu_name,
                app_name=self.settings.app_name or "",
                force=force,
            )
        except ConfigError:
            if clear_on_conflict:
                self.store.clear()
            raise

    def close(self) -> None:
        self.transport.close()

    # --- 内部

    def _persist(self, token: TokenResponse) -> TokenData:
        now = int(self._clock())
        data = TokenData(
            access_token=token.access_token,
            refresh_token=token.refresh_token,
            scope=token.scope,
            expires_at=now + token.expires_in if token.expires_in else 0,
            obtained_at=now,
        )
        self.store.save(data)
        logger.info("令牌已保存, scope={}", token.scope)
        return data
