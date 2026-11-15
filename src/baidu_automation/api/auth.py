"""OAuth 认证接口封装.

这些接口不注入 access_token, 因此不继承 BaseAPI.
设备码轮询在"用户尚未授权"时返回 error 字段, 这里转成 None 由调用方继续轮询.
"""

from __future__ import annotations

from typing import Any

from baidu_automation.adapters.baidu.models import DeviceCodeResponse, TokenResponse
from baidu_automation.adapters.baidu.transport import HttpTransport
from baidu_automation.core.constants import (
    DEFAULT_SCOPE,
    DEVICE_CODE_PATH,
    OAUTH_BASE,
    TOKEN_GRANT_CODE,
    TOKEN_GRANT_DEVICE,
    TOKEN_GRANT_REFRESH,
    TOKEN_PATH,
)
from baidu_automation.core.exceptions import AuthenticationError

# 设备码轮询期间可以忽略、需要继续等待的错误
_PENDING_ERRORS = frozenset({"authorization_pending", "slow_down"})


class OAuthAPI:
    """授权码 / 设备码 / 刷新."""

    def __init__(self, transport: HttpTransport) -> None:
        self._transport = transport

    def request_device_code(self, client_id: str, scope: str = DEFAULT_SCOPE) -> DeviceCodeResponse:
        """申请设备码与用户码."""
        payload = self._json(
            OAUTH_BASE + DEVICE_CODE_PATH,
            {
                "response_type": "device_code",
                "client_id": client_id,
                "scope": scope,
            },
        )
        if "device_code" not in payload:
            raise AuthenticationError(
                "获取设备码失败",
                detail=str(payload.get("error_description") or payload),
            )
        return DeviceCodeResponse.model_validate(payload)

    def poll_device_token(
        self,
        *,
        client_id: str,
        client_secret: str,
        device_code: str,
    ) -> TokenResponse | None:
        """用设备码换令牌; 用户尚未授权时返回 None."""
        payload = self._json(
            OAUTH_BASE + TOKEN_PATH,
            {
                "grant_type": TOKEN_GRANT_DEVICE,
                "code": device_code,
                "client_id": client_id,
                "client_secret": client_secret,
            },
        )
        if payload.get("access_token"):
            return TokenResponse.model_validate(payload)
        error = str(payload.get("error", ""))
        if error in _PENDING_ERRORS or not error:
            return None
        raise AuthenticationError(
            "设备码换取令牌失败",
            detail=str(payload.get("error_description") or error),
        )

    def exchange_code(
        self,
        *,
        client_id: str,
        client_secret: str,
        code: str,
        redirect_uri: str = "oob",
    ) -> TokenResponse:
        """授权码模式: code 换令牌."""
        payload = self._json(
            OAUTH_BASE + TOKEN_PATH,
            {
                "grant_type": TOKEN_GRANT_CODE,
                "code": code,
                "client_id": client_id,
                "client_secret": client_secret,
                "redirect_uri": redirect_uri,
            },
        )
        if not payload.get("access_token"):
            raise AuthenticationError(
                "授权码换取令牌失败",
                detail=str(payload.get("error_description") or payload.get("error") or ""),
            )
        return TokenResponse.model_validate(payload)

    def refresh(
        self,
        *,
        client_id: str,
        client_secret: str,
        refresh_token: str,
    ) -> TokenResponse:
        """刷新访问令牌.

        官方约定: refresh_token 一次性有效, 刷新成功后必须覆盖保存新值.
        """
        payload = self._json(
            OAUTH_BASE + TOKEN_PATH,
            {
                "grant_type": TOKEN_GRANT_REFRESH,
                "refresh_token": refresh_token,
                "client_id": client_id,
                "client_secret": client_secret,
            },
        )
        if not payload.get("access_token"):
            raise AuthenticationError(
                "刷新令牌失败",
                detail=str(payload.get("error_description") or payload.get("error") or ""),
            )
        return TokenResponse.model_validate(payload)

    def _json(self, url: str, params: dict[str, Any]) -> dict[str, Any]:
        """OAuth 接口自行处理错误字段, 不走统一解析.

        设备码轮询在用户未授权时返回 HTTP 400 + error 字段, 因此这里要求
        传输层不要因 4xx 抛异常.
        """
        response = self._transport.request("GET", url, params=params, raise_for_status=False)
        try:
            payload = response.json()
        except ValueError as exc:
            raise AuthenticationError("OAuth 接口返回了非 JSON 响应") from exc
        if not isinstance(payload, dict):
            raise AuthenticationError("OAuth 接口响应格式异常")
        return payload
