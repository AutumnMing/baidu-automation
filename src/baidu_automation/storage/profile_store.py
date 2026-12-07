"""账户元数据存储: profile.toml 的读写、身份绑定与账户枚举."""

from __future__ import annotations

import builtins
import json
import shutil
import tomllib
from datetime import datetime
from pathlib import Path

from pydantic import BaseModel, ConfigDict, ValidationError

from baidu_automation.core.config import normalize_account, read_active_profile
from baidu_automation.core.constants import ACTIVE_PROFILE_FILE, PROFILES_DIR_NAME
from baidu_automation.core.exceptions import ConfigError, StorageError
from baidu_automation.core.logging import get_logger

logger = get_logger()

# 账户目录内的固定文件名
TOKEN_FILE = "token.dat"
PROFILE_FILE = "profile.toml"
TASK_DB_FILE = "tasks.db"
CREDENTIALS_FILE = "credentials.dat"
CONFIG_FILE = "config.toml"

# 判定目录是否为账户: 至少存在其中一种文件; 只有日志目录不算账户
ACCOUNT_FILES = (TOKEN_FILE, PROFILE_FILE, TASK_DB_FILE, CREDENTIALS_FILE, CONFIG_FILE)


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _quote(value: str) -> str:
    """把字符串写成 TOML 基本字符串; JSON 转义规则与之兼容."""
    return json.dumps(value, ensure_ascii=False)


class ProfileMeta(BaseModel):
    """账户档元数据, 权威来源为 profile.toml."""

    model_config = ConfigDict(extra="ignore")

    alias: str
    uk: int = 0
    baidu_name: str = ""
    app_name: str = ""
    created_at: str = ""
    updated_at: str = ""

    @property
    def is_bound(self) -> bool:
        """是否已绑定百度账号."""
        return self.uk > 0


class ProfileStore:
    """账户目录的枚举与元数据读写."""

    def __init__(self, root: Path) -> None:
        self._root = root

    @property
    def root(self) -> Path:
        return self._root

    @property
    def profiles_dir(self) -> Path:
        return self._root / PROFILES_DIR_NAME

    def profile_dir(self, alias: str) -> Path:
        return self.profiles_dir / normalize_account(alias)

    def exists(self, alias: str) -> bool:
        return self.profile_dir(alias).is_dir()

    def is_account(self, alias: str) -> bool:
        """目录存在且含令牌、元数据或任务库."""
        directory = self.profile_dir(alias)
        return directory.is_dir() and any((directory / name).exists() for name in ACCOUNT_FILES)

    # --- 元数据

    def load(self, alias: str) -> ProfileMeta | None:
        """读取账户档; 文件缺失或损坏时返回 None."""
        alias = normalize_account(alias)
        path = self.profile_dir(alias) / PROFILE_FILE
        if not path.exists():
            return None
        try:
            with path.open("rb") as handle:
                payload = tomllib.load(handle)
        except (OSError, tomllib.TOMLDecodeError):
            logger.warning("账户档读取失败, 视为未绑定: {}", path)
            return None
        # 目录名是账户身份的权威来源, 防止文件内 alias 被改乱
        payload["alias"] = alias
        try:
            return ProfileMeta.model_validate(payload)
        except ValidationError:
            logger.warning("账户档字段非法, 视为未绑定: {}", path)
            return None

    def save(self, meta: ProfileMeta) -> None:
        alias = normalize_account(meta.alias)
        meta = meta.model_copy(update={"alias": alias})
        path = self.profile_dir(alias) / PROFILE_FILE
        content = "\n".join(
            (
                f"alias = {_quote(meta.alias)}",
                f"uk = {meta.uk}",
                f"baidu_name = {_quote(meta.baidu_name)}",
                f"app_name = {_quote(meta.app_name)}",
                f"created_at = {_quote(meta.created_at)}",
                f"updated_at = {_quote(meta.updated_at)}",
                "",
            )
        )
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        except OSError as exc:
            raise StorageError("保存账户档失败", detail=str(exc)) from exc

    def bind(
        self,
        alias: str,
        *,
        uk: int,
        baidu_name: str = "",
        app_name: str = "",
        force: bool = False,
    ) -> ProfileMeta:
        """绑定账户档与百度账号; 已绑定其他账号时默认拒绝."""
        alias = normalize_account(alias)
        now = _now()
        current = self.load(alias)
        if current is None:
            meta = ProfileMeta(alias=alias, created_at=now)
        else:
            if current.uk and uk and current.uk != uk and not force:
                raise ConfigError(
                    "账户档已绑定其他百度账号",
                    detail=f"{alias} 已绑定 uk={current.uk}; 如需改绑请加 --force",
                )
            meta = current
        if uk > 0 and not force:
            conflicts = [other.alias for other in self.find_by_uk(uk) if other.alias != alias]
            if conflicts:
                raise ConfigError(
                    "该百度账号已绑定到其他账户档",
                    detail=f"uk={uk} 已绑定到 {', '.join(conflicts)}; 如需重复绑定请加 --force",
                )
        updates = {
            "uk": uk or meta.uk,
            "baidu_name": baidu_name or meta.baidu_name,
            "updated_at": now,
        }
        if app_name:
            updates["app_name"] = app_name
        meta = meta.model_copy(update=updates)
        self.save(meta)
        return meta

    # --- 枚举与生命周期

    def list(self) -> list[ProfileMeta]:
        """列出所有账户目录; 没有元数据的账户以别名占位."""
        if not self.profiles_dir.is_dir():
            return []
        metas: list[ProfileMeta] = []
        for child in sorted(self.profiles_dir.iterdir()):
            if not child.is_dir():
                continue
            try:
                alias = normalize_account(child.name)
            except ConfigError:
                continue
            # 日志目录会先于账户创建, 不能算作账户
            if not any((child / name).exists() for name in ACCOUNT_FILES):
                continue
            metas.append(self.load(alias) or ProfileMeta(alias=alias))
        return metas

    def find_by_uk(self, uk: int) -> builtins.list[ProfileMeta]:
        """查找已绑定指定百度 uk 的账户档."""
        if uk <= 0:
            return []
        return [meta for meta in self.list() if meta.uk == uk]

    def rename(self, old: str, new: str) -> ProfileMeta:
        old = normalize_account(old)
        new = normalize_account(new)
        if old == new:
            return self.load(old) or ProfileMeta(alias=new)
        source = self.profile_dir(old)
        target = self.profile_dir(new)
        if not source.is_dir():
            raise ConfigError("账户不存在", detail=old)
        if target.exists():
            raise ConfigError("目标账户已存在", detail=new)
        try:
            source.rename(target)
        except OSError as exc:
            raise StorageError("重命名账户目录失败", detail=str(exc)) from exc
        meta = self.load(new) or ProfileMeta(alias=new, created_at=_now())
        meta = meta.model_copy(update={"alias": new, "updated_at": _now()})
        self.save(meta)
        if self.active() == old:
            self.set_active(new)
        return meta

    def remove(self, alias: str, *, purge: bool = False) -> None:
        """注销账户; 默认保留任务库、应用凭据与配置覆盖, purge 时删除整个目录."""
        alias = normalize_account(alias)
        directory = self.profile_dir(alias)
        if not directory.is_dir():
            raise ConfigError("账户不存在", detail=alias)
        if purge:
            try:
                shutil.rmtree(directory)
            except OSError as exc:
                raise StorageError("删除账户目录失败", detail=str(exc)) from exc
        else:
            for name in (TOKEN_FILE, PROFILE_FILE):
                try:
                    (directory / name).unlink(missing_ok=True)
                except OSError as exc:
                    raise StorageError("删除账户文件失败", detail=str(exc)) from exc
        if self.active() == alias:
            self.set_active(None)

    # --- 默认账户

    def active(self) -> str | None:
        return read_active_profile(self._root)

    def set_active(self, alias: str | None) -> None:
        path = self._root / ACTIVE_PROFILE_FILE
        if alias is None:
            try:
                path.unlink(missing_ok=True)
            except OSError as exc:
                raise StorageError("清除默认账户失败", detail=str(exc)) from exc
            return
        alias = normalize_account(alias)
        try:
            self._root.mkdir(parents=True, exist_ok=True)
            path.write_text(f"{alias}\n", encoding="utf-8")
        except OSError as exc:
            raise StorageError("写入默认账户失败", detail=str(exc)) from exc
