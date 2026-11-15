"""API 封装层公共基类: 统一注入认证参数."""

from __future__ import annotations

from typing import Any

from baidu_automation.adapters.baidu.auth import TokenAuth
from baidu_automation.adapters.baidu.transport import HttpTransport


class BaseAPI:
    """所有接口封装类的父类."""

    def __init__(self, transport: HttpTransport, auth: TokenAuth) -> None:
        self._transport = transport
        self._auth = auth

    def _params(self, **extra: Any) -> dict[str, Any]:
        """构造 query 参数, 自动附加 access_token."""
        params: dict[str, Any] = dict(extra)
        params["access_token"] = self._auth.require_token()
        return params
