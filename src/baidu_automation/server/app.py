"""FastAPI 应用工厂与异常处理."""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from baidu_automation import __version__
from baidu_automation.core.config import Settings, get_settings
from baidu_automation.core.exceptions import (
    APIError,
    AuthenticationError,
    BaiduAutomationError,
    ConfigError,
    HTTPError,
    TaskError,
    error_code,
)
from baidu_automation.sdk import Baidu
from baidu_automation.server.deps import BaiduFactory
from baidu_automation.server.executor import TransferRunner
from baidu_automation.server.routes import router

_HTTP_STATUS: tuple[tuple[type[BaiduAutomationError], int], ...] = (
    (ConfigError, 400),
    (AuthenticationError, 401),
    (TaskError, 404),
    (APIError, 502),
    (HTTPError, 502),
    (BaiduAutomationError, 500),
)


def create_app(
    settings: Settings | None = None,
    *,
    baidu_factory: BaiduFactory | None = None,
    runner: TransferRunner | None = None,
) -> FastAPI:
    """构建服务实例.

    `baidu_factory` 与 `runner` 可注入, 便于测试替换联网与后台执行.
    """
    resolved = settings or get_settings()
    app = FastAPI(
        title="Baidu Automation API",
        version=__version__,
        description="本地百度网盘自动化服务, 仅监听回环地址.",
    )

    if baidu_factory is None:

        def default_factory(account: str | None) -> Baidu:
            return Baidu.from_account(account, settings=resolved)

        baidu_factory = default_factory

    app.state.settings = resolved
    app.state.baidu_factory = baidu_factory
    app.state.runner = runner or TransferRunner()

    app.add_exception_handler(BaiduAutomationError, _handle_domain_error)
    app.add_exception_handler(StarletteHTTPException, _handle_http_error)
    app.add_exception_handler(RequestValidationError, _handle_validation_error)
    app.include_router(router)

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok", "version": __version__}

    return app


async def _handle_domain_error(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, BaiduAutomationError):
        return JSONResponse(
            status_code=500,
            content={"ok": False, "error": {"code": "ERROR", "message": "内部错误"}},
        )

    status_code = 500
    for exc_type, code in _HTTP_STATUS:
        if isinstance(exc, exc_type):
            status_code = code
            break

    error: dict = {
        "code": error_code(exc),
        "message": exc.message,
        "detail": exc.detail,
    }
    if isinstance(exc, APIError):
        error["errno"] = exc.errno
        error["request_id"] = exc.request_id
    if isinstance(exc, HTTPError):
        error["status_code"] = exc.status_code
    return JSONResponse(status_code=status_code, content={"ok": False, "error": error})


async def _handle_validation_error(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, RequestValidationError):
        return JSONResponse(
            status_code=500,
            content={"ok": False, "error": {"code": "ERROR", "message": "内部错误"}},
        )
    return JSONResponse(
        status_code=422,
        content={
            "ok": False,
            "error": {
                "code": "VALIDATION",
                "message": "请求参数不合法",
                "detail": str(exc.errors()),
            },
        },
    )


async def _handle_http_error(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, StarletteHTTPException):
        return JSONResponse(
            status_code=500,
            content={"ok": False, "error": {"code": "ERROR", "message": "内部错误"}},
        )
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "ok": False,
            "error": {"code": "HTTP", "message": str(exc.detail), "detail": None},
        },
        headers=exc.headers,
    )
