"""HTTP 传输层: 会话管理、重试与统一响应解析.

设计要点:
- 所有请求都带 User-Agent 与 Accept-Encoding: identity(实测必需, 见 Phase 0 结论).
- 网络错误抛 NetworkError, HTTP 状态异常抛 HTTPError, 业务错误码抛 APIError,
  上层据此区分处理.
- 日志只输出脱敏后的参数, access_token 不会进入日志.
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import httpx

from baidu_automation.core.constants import API_TIMEOUT, SENSITIVE_KEYS, USER_AGENT
from baidu_automation.core.enums import ErrorCode, describe_error
from baidu_automation.core.exceptions import (
    APIError,
    AuthenticationError,
    HTTPError,
    NetworkError,
)
from baidu_automation.core.logging import get_logger

logger = get_logger()

DEFAULT_HEADERS = {
    "User-Agent": USER_AGENT,
    # 实测: 部分 pcs 节点返回的 gzip 头与实际内容不符, 必须禁用压缩
    "Accept-Encoding": "identity",
}

RETRY_STATUS = frozenset({429, 500, 502, 503, 504})
RETRY_ERRNOS = frozenset({ErrorCode.RATE_LIMITED, ErrorCode.FREQUENCY_LIMITED})

_MASK = "***"


def _as_int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _request_id(payload: dict[str, Any]) -> str | None:
    raw = payload.get("request_id")
    return str(raw) if raw is not None else None


def parse_payload(payload: Any) -> dict[str, Any]:
    """按三种响应外壳解析业务结果, 失败时抛出对应异常.

    - `errno`(多数接口)
    - `error_code`(设备类接口)
    - `error`(OAuth 接口)
    - 以上都没有: 视为成功(实测 meta 与单步上传成功时不返回 errno)
    """
    if not isinstance(payload, dict):
        raise APIError("接口响应不是 JSON 对象", detail=type(payload).__name__)

    if "errno" in payload:
        errno = _as_int(payload["errno"])
        if errno is None:
            raise APIError("接口返回了无法解析的 errno", detail=str(payload["errno"]))
        if errno != 0:
            raise APIError(
                f"接口返回错误码 {errno}: {describe_error(errno)}",
                errno=errno,
                request_id=_request_id(payload),
            )
        return payload

    if "error_code" in payload:
        code = _as_int(payload["error_code"])
        if code is None:
            raise APIError("接口返回了无法解析的 error_code", detail=str(payload["error_code"]))
        if code != 0:
            raise APIError(
                f"接口返回错误码 {code}: {describe_error(code)}",
                errno=code,
                request_id=_request_id(payload),
            )
        return payload

    if "error" in payload:
        description = payload.get("error_description") or payload["error"]
        raise AuthenticationError(str(description), detail=str(payload["error"]))

    return payload


class HttpTransport:
    """httpx 会话封装, 负责重试与响应解析."""

    def __init__(
        self,
        *,
        timeout: float = API_TIMEOUT,
        max_attempts: int = 3,
        backoff: float = 0.5,
        client: httpx.Client | None = None,
    ) -> None:
        self._owns_client = client is None
        self._client = client or httpx.Client(
            headers=DEFAULT_HEADERS,
            timeout=timeout,
            follow_redirects=True,
        )
        self._max_attempts = max(1, max_attempts)
        self._backoff = max(0.0, backoff)

    # --- 生命周期

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def __enter__(self) -> HttpTransport:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    # --- 请求

    def request(
        self,
        method: str,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        data: dict[str, Any] | None = None,
        files: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        raise_for_status: bool = True,
    ) -> httpx.Response:
        """发送请求, 对网络异常与 5xx/429 做有限次重试.

        `raise_for_status=False` 时 4xx 也会原样返回, 供 OAuth 轮询这类
        用 HTTP 400 表达"还没授权"的接口自行解析响应体.
        """
        last_error: Exception | None = None
        for attempt in range(1, self._max_attempts + 1):
            logger.debug("HTTP {} {} params={}", method, url, _safe_params(params))
            try:
                response = self._client.request(
                    method, url, params=params, data=data, files=files, headers=headers
                )
            except httpx.TimeoutException as exc:
                last_error = NetworkError(f"请求超时: {method} {url}", detail=str(exc))
            except httpx.TransportError as exc:
                last_error = NetworkError(f"网络请求失败: {method} {url}", detail=str(exc))
            else:
                if response.status_code in RETRY_STATUS and attempt < self._max_attempts:
                    last_error = HTTPError(
                        f"服务端返回 {response.status_code}",
                        status_code=response.status_code,
                        body=response.text[:200],
                    )
                elif response.status_code >= 400 and raise_for_status:
                    raise HTTPError(
                        f"HTTP 请求失败: {response.status_code}",
                        status_code=response.status_code,
                        body=response.text[:200],
                        detail=f"{method} {url}",
                    )
                elif response.status_code >= 500:
                    # 5xx 即使不抛给上层, 也不当作正常响应
                    raise HTTPError(
                        f"HTTP 请求失败: {response.status_code}",
                        status_code=response.status_code,
                        body=response.text[:200],
                        detail=f"{method} {url}",
                    )
                else:
                    return response

            if attempt < self._max_attempts:
                self._sleep(attempt)

        assert last_error is not None
        raise last_error

    @contextmanager
    def stream(
        self,
        method: str,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        timeout: float | httpx.Timeout | None = None,
    ) -> Iterator[httpx.Response]:
        """流式请求: 响应体不整体载入内存, 由调用方逐块读取.

        流式场景不做自动重试, 由上层用 Range 从断点续传。
        """
        logger.debug("HTTP STREAM {} {} params={}", method, url, _safe_params(params))
        kwargs: dict[str, Any] = {"params": params, "headers": headers}
        if timeout is not None:
            kwargs["timeout"] = timeout
        try:
            with self._client.stream(method, url, **kwargs) as response:
                if response.status_code >= 400:
                    response.read()
                    raise HTTPError(
                        f"HTTP 请求失败: {response.status_code}",
                        status_code=response.status_code,
                        body=response.text[:200],
                        detail=f"{method} {url}",
                    )
                yield response
        except httpx.TimeoutException as exc:
            raise NetworkError(f"请求超时: {method} {url}", detail=str(exc)) from exc
        except httpx.TransportError as exc:
            raise NetworkError(f"网络请求失败: {method} {url}", detail=str(exc)) from exc

    def get_json(
        self,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        return self._request_json("GET", url, params=params, headers=headers)

    def post_json(
        self,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        data: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        return self._request_json("POST", url, params=params, data=data, headers=headers)

    # --- 内部

    def _request_json(
        self,
        method: str,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        data: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """发送 JSON 请求, 对限流业务码 (20012/31034) 做有限次退避重试."""
        for attempt in range(1, self._max_attempts + 1):
            response = self.request(method, url, params=params, data=data, headers=headers)
            try:
                return self._parse_json(response)
            except APIError as exc:
                if exc.errno in RETRY_ERRNOS and attempt < self._max_attempts:
                    self._sleep(attempt)
                    continue
                raise
        raise AssertionError("unreachable")  # pragma: no cover

    def _parse_json(self, response: httpx.Response) -> dict[str, Any]:
        try:
            payload = response.json()
        except ValueError as exc:
            raise APIError(
                "接口响应不是合法 JSON",
                detail=response.text[:200],
            ) from exc
        return parse_payload(payload)

    def _sleep(self, attempt: int) -> None:
        delay = self._backoff * (2 ** (attempt - 1))
        if delay > 0:
            time.sleep(delay)


def _safe_params(params: dict[str, Any] | None) -> dict[str, Any]:
    """打印前遮蔽敏感参数."""
    if not params:
        return {}
    return {key: (_MASK if key in SENSITIVE_KEYS else value) for key, value in params.items()}
