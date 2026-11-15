"""配置对象与加载.

优先级: 显式传参 > 环境变量 > .env > config/default.toml > 代码默认值.
凭据只从环境变量 / .env 读取, 不写入默认配置文件.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

from platformdirs import user_config_dir as _user_config_dir
from pydantic import Field, SecretStr
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
    TomlConfigSettingsSource,
)

from baidu_automation.core.constants import APP_NAME, DEFAULT_CONFIG_FILE, ENV_PREFIX
from baidu_automation.core.exceptions import ConfigError

# 仓库内没有默认配置时跳过 TOML 源(例如安装后的非源码运行环境)
_TOML_FILE = str(DEFAULT_CONFIG_FILE) if DEFAULT_CONFIG_FILE.exists() else None


class Settings(BaseSettings):
    """运行配置."""

    model_config = SettingsConfigDict(
        env_prefix=ENV_PREFIX,
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        toml_file=_TOML_FILE,
    )

    # 应用凭据, 对应控制台的 AppKey / SecretKey
    app_key: SecretStr | None = None
    app_secret: SecretStr | None = None
    app_id: str | None = None
    app_name: str | None = None

    # 运行参数
    log_level: str = "INFO"
    request_timeout: float = 30.0
    retry_attempts: int = 3
    max_concurrency: int = 4
    auto_refresh: bool = True
    allow_arbitrary_path: bool = False
    user_config_dir: Path = Field(
        default_factory=lambda: Path(_user_config_dir(APP_NAME, appauthor=False))
    )

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        return (
            init_settings,
            env_settings,
            dotenv_settings,
            TomlConfigSettingsSource(settings_cls),
            file_secret_settings,
        )

    @property
    def app_dir(self) -> str | None:
        """应用在网盘中的目录, 未配置应用名时为 None."""
        return f"/apps/{self.app_name}" if self.app_name else None

    @property
    def is_configured(self) -> bool:
        """凭据是否齐备."""
        return bool(self.app_key and self.app_secret)

    def require_credentials(self) -> tuple[str, str]:
        """返回明文凭据, 缺失时抛 ConfigError."""
        if not self.is_configured:
            raise ConfigError(
                "缺少应用凭据, 请在 .env 中配置 BD_APP_KEY 与 BD_APP_SECRET",
                detail="参考 .env.example",
            )
        assert self.app_key is not None and self.app_secret is not None
        return self.app_key.get_secret_value(), self.app_secret.get_secret_value()

    def assert_path_allowed(self, remote_path: str) -> None:
        """校验远端路径是否在允许范围内.

        `allow_arbitrary_path` 为 False 且配置了应用名时, 只允许应用目录及其子目录;
        未配置应用名(没有可锚定的目录)时不做限制。
        """
        if not remote_path.startswith("/"):
            raise ConfigError("远端路径必须是绝对路径", detail=remote_path)
        if self.allow_arbitrary_path or not self.app_dir:
            return
        app_dir = self.app_dir
        if remote_path == app_dir or remote_path.startswith(f"{app_dir}/"):
            return
        raise ConfigError(
            "远端路径超出应用目录范围",
            detail=f"允许范围 {app_dir}; 如需访问其他目录请设置 BD_ALLOW_ARBITRARY_PATH=true",
        )

    def to_public_dict(self) -> dict[str, Any]:
        """用于展示的配置快照, 敏感字段以 *** 代替."""
        return {
            "app_key": "***" if self.app_key else None,
            "app_secret": "***" if self.app_secret else None,
            "app_id": self.app_id,
            "app_name": self.app_name,
            "log_level": self.log_level,
            "request_timeout": self.request_timeout,
            "retry_attempts": self.retry_attempts,
            "max_concurrency": self.max_concurrency,
            "auto_refresh": self.auto_refresh,
            "allow_arbitrary_path": self.allow_arbitrary_path,
            "user_config_dir": str(self.user_config_dir),
        }


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """进程内缓存的配置实例."""
    return Settings()


def reset_settings() -> None:
    """清空配置缓存, 主要供测试使用."""
    get_settings.cache_clear()
