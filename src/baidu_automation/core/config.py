"""配置对象与加载.

优先级: 显式传参 > 环境变量 > .env > config/default.toml > 代码默认值.
凭据只从环境变量 / .env 读取, 不写入默认配置文件.
"""

from __future__ import annotations

import os
import re
import tomllib
from functools import lru_cache
from pathlib import Path
from typing import Any

from platformdirs import user_config_dir as _user_config_dir
from pydantic import Field, PrivateAttr, SecretStr, field_validator
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
    TomlConfigSettingsSource,
)

from baidu_automation.core.constants import (
    ACCOUNT_ALIAS_PATTERN,
    ACTIVE_PROFILE_FILE,
    APP_NAME,
    DEFAULT_ACCOUNT,
    DEFAULT_CONFIG_FILE,
    ENV_PREFIX,
    PROFILES_DIR_NAME,
)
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
    single_upload_limit: int = Field(default=4 * 1024 * 1024, ge=0)
    auto_refresh: bool = True
    # 与 config/default.toml 保持一致: 默认只允许应用目录;
    # 改为 True 需要真实权限, 见 services/path_permission.py 与 `bd config set`
    allow_arbitrary_path: bool = False
    user_config_dir: Path = Field(
        default_factory=lambda: Path(_user_config_dir(APP_NAME, appauthor=False))
    )
    # 账户别名, 对应环境变量 BD_ACCOUNT; 为空时由 resolve_account() 兜底
    account: str | None = None
    # 是否校验令牌归属与账户档绑定一致
    verify_account: bool = True
    # 下载根目录; 设置后自动追加账户子目录, 显式 --local 仍优先
    download_root: Path | None = None
    # 分享转存默认目录; 留空时默认 /apps/{app_name}(无应用名时为 /), 相对路径锚定应用目录
    share_save_dir: str | None = None

    # 本地批量压缩 (bd compress dir)
    sevenzip_path: Path | None = None
    compress_format: str = "7z"
    compress_level: int = Field(default=5, ge=0, le=9)
    compress_volume_size: str | None = None

    # 本地 HTTP 服务
    server_token: SecretStr | None = None
    server_host: str = "127.0.0.1"
    server_port: int = 8765

    _explicit_fields: set[str] = PrivateAttr(default_factory=set)
    _base_snapshot: dict[str, Any] = PrivateAttr(default_factory=dict)
    _profile_credentials_loaded: bool = PrivateAttr(default=False)

    def __init__(self, **values: Any) -> None:
        explicit = set(values.keys())
        super().__init__(**values)
        self._explicit_fields = explicit
        self._base_snapshot = {field: getattr(self, field) for field in _OVERLAY_FIELDS}
        if self.account:
            self._apply_profile_overlay_in_place()

    @field_validator("sevenzip_path", "compress_volume_size", "share_save_dir", mode="before")
    @classmethod
    def _blank_to_none(cls, value: object) -> object:
        """配置文件与 .env 中的空字符串表示未设置."""
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("compress_format", mode="before")
    @classmethod
    def _normalize_compress_format(cls, value: object) -> object:
        if isinstance(value, str):
            value = value.strip().lower()
            if value not in {"7z", "zip"}:
                raise ValueError("compress_format 只能是 7z 或 zip")
        return value

    @field_validator("compress_volume_size")
    @classmethod
    def _normalize_volume_size(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if not re.fullmatch(r"\d+[kKmMgGtT]?", value):
            raise ValueError("compress_volume_size 格式应为 <数字><k|m|g|t>, 例如 500m")
        return value.lower()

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
    def profile_name(self) -> str:
        """账户别名, 未指定时为 default; 非法别名会抛 ConfigError."""
        return normalize_account(self.account)

    @property
    def profile_dir(self) -> Path:
        """该账户的配置目录."""
        return self.user_config_dir / PROFILES_DIR_NAME / self.profile_name

    @property
    def log_dir(self) -> Path:
        """该账户的日志目录.

        放在 profiles/ 之外: 日志文件由当前进程长期持有句柄,
        放在账户目录内会导致 Windows 上无法重命名或删除该账户目录。
        """
        return self.user_config_dir / "logs" / self.profile_name

    def with_account(self, account: str | None) -> Settings:
        """返回指定账户的配置副本, 并按优先级叠加账户级配置与凭据."""
        normalized = DEFAULT_ACCOUNT if account is None else normalize_account(account)
        updates: dict[str, Any] = {
            field: self._base_snapshot.get(field, getattr(self, field)) for field in _OVERLAY_FIELDS
        }
        updates["account"] = normalized
        clone = self.model_copy(update=updates)
        clone._explicit_fields = set(self._explicit_fields)
        clone._base_snapshot = dict(self._base_snapshot)
        clone._profile_credentials_loaded = False
        clone._apply_profile_overlay_in_place()
        return clone

    def _is_locked_field(self, field: str) -> bool:
        """显式传参或 OS 环境变量锁定的字段, 不允许被账户级文件覆盖."""
        if field in self._explicit_fields:
            return True
        return f"{ENV_PREFIX}{field.upper()}" in os.environ

    def _apply_profile_overlay_in_place(self) -> None:
        """从 profile_dir 读取 config.toml 与 credentials.dat 并应用覆盖."""
        from baidu_automation.storage.credential_store import CredentialStore

        overlay: dict[str, Any] = {}
        config_path = self.profile_dir / "config.toml"
        if config_path.is_file():
            try:
                with config_path.open("rb") as handle:
                    raw = tomllib.load(handle)
            except (OSError, tomllib.TOMLDecodeError) as exc:
                raise ConfigError("读取账户配置文件失败", detail=f"{config_path}: {exc}") from exc
            for key, value in raw.items():
                if key in _PROFILE_CONFIG_FIELDS and not self._is_locked_field(key):
                    overlay[key] = value

        creds = CredentialStore.for_profile(self.profile_dir).load()
        loaded_profile_creds = False
        if creds is not None:
            if not self._is_locked_field("app_key"):
                overlay["app_key"] = SecretStr(creds.app_key)
                loaded_profile_creds = True
            if not self._is_locked_field("app_secret"):
                overlay["app_secret"] = SecretStr(creds.app_secret)
                loaded_profile_creds = True
            if creds.app_id is not None and not self._is_locked_field("app_id"):
                overlay["app_id"] = creds.app_id
            if creds.app_name is not None and not self._is_locked_field("app_name"):
                overlay["app_name"] = creds.app_name

        if overlay:
            validated = type(self).model_validate({**self.model_dump(), **overlay})
            for key in overlay:
                object.__setattr__(self, key, getattr(validated, key))
        self._profile_credentials_loaded = loaded_profile_creds

    @property
    def credential_source(self) -> str:
        """当前生效应用凭据的来源: explicit / env / profile / dotenv / none."""
        if not self.is_configured:
            return "none"
        if "app_key" in self._explicit_fields or "app_secret" in self._explicit_fields:
            return "explicit"
        if f"{ENV_PREFIX}APP_KEY" in os.environ or f"{ENV_PREFIX}APP_SECRET" in os.environ:
            return "env"
        if self._profile_credentials_loaded:
            return "profile"
        return "dotenv"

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

    def require_server_token(self) -> str:
        """返回 HTTP 服务访问令牌; 缺失或过短时抛 ConfigError."""
        if self.server_token is None:
            raise ConfigError(
                "未配置 HTTP 服务访问令牌",
                detail="请设置 BD_SERVER_TOKEN, 至少 16 个字符",
            )
        token = self.server_token.get_secret_value()
        if len(token) < 16:
            raise ConfigError("HTTP 服务访问令牌过短", detail="至少 16 个字符")
        return token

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
            detail=f"允许范围 {app_dir}; 如需访问其他目录请执行 bd config set allow_arbitrary_path true (需要真实权限)",
        )

    def resolve_share_save_dir(self, explicit_dest: str | None = None) -> str:
        """解析分享转存目标网盘目录并校验路径权限.

        `explicit_dest` 优先于 `share_save_dir` 配置; 两者皆空时默认落到 `/apps/{app_name}`
        (未配置应用名时为 `/`). 相对路径会自动锚定到应用目录下.
        """
        candidate = explicit_dest if explicit_dest is not None else self.share_save_dir
        raw = candidate.strip() if candidate else ""
        if not raw:
            resolved = self.app_dir or "/"
        elif raw.startswith("/"):
            resolved = "/" if raw == "/" else raw.rstrip("/")
        else:
            rel = raw.strip("/")
            base = self.app_dir or ""
            resolved = f"{base}/{rel}" if rel else (base or "/")
        self.assert_path_allowed(resolved)
        return resolved

    def to_public_dict(self) -> dict[str, Any]:
        """用于展示的配置快照, 敏感字段以 *** 代替."""
        return {
            "app_key": "***" if self.app_key else None,
            "app_secret": "***" if self.app_secret else None,
            "app_id": self.app_id,
            "app_name": self.app_name,
            "credential_source": self.credential_source,
            "log_level": self.log_level,
            "request_timeout": self.request_timeout,
            "retry_attempts": self.retry_attempts,
            "max_concurrency": self.max_concurrency,
            "auto_refresh": self.auto_refresh,
            "allow_arbitrary_path": self.allow_arbitrary_path,
            "user_config_dir": str(self.user_config_dir),
            "account": self.profile_name,
            "profile_dir": str(self.profile_dir),
            "verify_account": self.verify_account,
            "download_root": str(self.download_root) if self.download_root else None,
            "share_save_dir": self.share_save_dir,
            "sevenzip_path": str(self.sevenzip_path) if self.sevenzip_path else None,
            "compress_format": self.compress_format,
            "compress_level": self.compress_level,
            "compress_volume_size": self.compress_volume_size,
            "server_token": "***" if self.server_token else None,
            "server_host": self.server_host,
            "server_port": self.server_port,
        }


_PROFILE_CONFIG_FIELDS = frozenset(
    {
        "app_name",
        "app_id",
        "allow_arbitrary_path",
        "download_root",
        "share_save_dir",
        "auto_refresh",
        "verify_account",
        "request_timeout",
        "max_concurrency",
    }
)
_OVERLAY_FIELDS = _PROFILE_CONFIG_FIELDS | frozenset({"app_key", "app_secret"})

_ACCOUNT_RE = re.compile(ACCOUNT_ALIAS_PATTERN)


def normalize_account(account: str | None) -> str:
    """规范化账户别名; 空值回落为 default, 非法值抛 ConfigError."""
    if account is None:
        return DEFAULT_ACCOUNT
    alias = account.strip().lower()
    if not alias:
        return DEFAULT_ACCOUNT
    if not _ACCOUNT_RE.fullmatch(alias):
        raise ConfigError(
            "账户别名不合法",
            detail=f"{account!r}; 只允许小写字母、数字、下划线与连字符, 长度 1-32",
        )
    return alias


def read_active_profile(user_config_dir: Path) -> str | None:
    """读取 active_profile 文件; 不存在或内容非法时返回 None."""
    path = user_config_dir / ACTIVE_PROFILE_FILE
    try:
        content = path.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    if not content:
        return None
    try:
        return normalize_account(content)
    except ConfigError:
        return None


def resolve_account(account: str | None, settings: Settings) -> str:
    """按 命令行 > 环境变量 > active_profile > default 解析账户别名."""
    if account:
        return normalize_account(account)
    if settings.account:
        return normalize_account(settings.account)
    return read_active_profile(settings.user_config_dir) or DEFAULT_ACCOUNT


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """进程内缓存的配置实例."""
    return Settings()


def reset_settings() -> None:
    """清空配置缓存, 主要供测试使用."""
    get_settings.cache_clear()
