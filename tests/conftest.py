"""pytest 全局夹具."""

from __future__ import annotations

import os

import pytest

from baidu_automation.core.config import get_settings, reset_settings

BD_ENV_KEYS = (
    "APP_KEY",
    "APP_SECRET",
    "APP_ID",
    "APP_NAME",
    "LOG_LEVEL",
    "REQUEST_TIMEOUT",
    "RETRY_ATTEMPTS",
    "ALLOW_ARBITRARY_PATH",
    "USER_CONFIG_DIR",
    "ACCOUNT",
    "VERIFY_ACCOUNT",
    "DOWNLOAD_ROOT",
    "SERVER_TOKEN",
    "SERVER_HOST",
    "SERVER_PORT",
)


def should_use_real_env(request: pytest.FixtureRequest) -> bool:
    """显式开启 BD_RUN_INTEGRATION=1 且运行集成用例时保留真实凭据与配置目录."""
    return os.environ.get("BD_RUN_INTEGRATION") == "1" and "integration" in request.keywords


@pytest.fixture(autouse=True)
def isolate_environment(monkeypatch, tmp_path, request):
    """默认让每个用例在空目录、无 BD_ 环境变量下运行.

    切换工作目录可避免读到仓库根目录的 .env, 保证测试不依赖本机凭据;
    配置目录也指向临时路径, 避免迁移逻辑触碰本机真实令牌.
    当 BD_RUN_INTEGRATION=1 且用例带 integration 标记时放行真实环境。
    """
    if should_use_real_env(request):
        reset_settings()
        settings = get_settings()
        print(
            f"[integration] account={settings.profile_name} config_dir={settings.user_config_dir}"
        )
        yield
        reset_settings()
        return

    monkeypatch.chdir(tmp_path)
    for key in BD_ENV_KEYS:
        monkeypatch.delenv(f"BD_{key}", raising=False)
    monkeypatch.setenv("BD_USER_CONFIG_DIR", str(tmp_path / "user-config"))
    reset_settings()
    yield
    reset_settings()
