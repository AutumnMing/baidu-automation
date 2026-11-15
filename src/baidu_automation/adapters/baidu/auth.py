"""认证适配: 持有访问令牌并注入请求.

Phase 2 只负责令牌的持有与注入; 完整的授权码 / 设备码流程在 Phase 3 实现.
"""

from __future__ import annotations

from baidu_automation.core.exceptions import AuthenticationError


class TokenAuth:
    """访问令牌容器."""

    def __init__(self, access_token: str | None = None) -> None:
        self._access_token = access_token

    @property
    def access_token(self) -> str | None:
        return self._access_token

    @property
    def is_authenticated(self) -> bool:
        return bool(self._access_token)

    def set_token(self, access_token: str) -> None:
        self._access_token = access_token

    def clear(self) -> None:
        self._access_token = None

    def require_token(self) -> str:
        """返回令牌, 未登录时抛 AuthenticationError."""
        if not self._access_token:
            raise AuthenticationError(
                "尚未登录或令牌缺失, 请先执行授权",
                detail="bd auth login(Phase 3 提供)",
            )
        return self._access_token

    def __repr__(self) -> str:
        # 不暴露令牌本身
        state = "已认证" if self.is_authenticated else "未认证"
        return f"TokenAuth({state})"
