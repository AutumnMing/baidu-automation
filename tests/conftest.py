"""pytest 全局夹具."""

from __future__ import annotations

import pytest

from baidu_automation.core.config import reset_settings

BD_ENV_KEYS = (
    "APP_KEY",
    "APP_SECRET",
    "APP_ID",
    "APP_NAME",
    "LOG_LEVEL",
    "REQUEST_TIMEOUT",
    "RETRY_ATTEMPTS",
    "ALLOW_ARBITRARY_PATH",
)


@pytest.fixture(autouse=True)
def isolate_environment(monkeypatch, tmp_path):
    """让每个用例在空目录、无 BD_ 环境变量下运行.

    切换工作目录可避免读到仓库根目录的 .env, 保证测试不依赖本机凭据.
    """
    monkeypatch.chdir(tmp_path)
    for key in BD_ENV_KEYS:
        monkeypatch.delenv(f"BD_{key}", raising=False)
    reset_settings()
    yield
    reset_settings()
