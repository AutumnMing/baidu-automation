"""账户级 config.toml 的单键读写."""

from __future__ import annotations

import json
import tomllib
from pathlib import Path
from typing import Any

from baidu_automation.core.exceptions import ConfigError, StorageError

CONFIG_FILE = "config.toml"


def _dump_value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int | float):
        return repr(value)
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    raise ConfigError("不支持写入的配置值类型", detail=type(value).__name__)


def set_profile_config(profile_dir: Path, key: str, value: Any) -> Path:
    """更新账户档 config.toml 中的一个键, 保留其余顶层键; 返回文件路径."""
    path = profile_dir / CONFIG_FILE
    current: dict[str, Any] = {}
    if path.is_file():
        try:
            with path.open("rb") as handle:
                current = tomllib.load(handle)
        except (OSError, tomllib.TOMLDecodeError) as exc:
            raise ConfigError("读取账户配置文件失败", detail=f"{path}: {exc}") from exc
    current[key] = value
    lines = [f"{name} = {_dump_value(item)}" for name, item in current.items()]
    try:
        profile_dir.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    except OSError as exc:
        raise StorageError("写入账户配置文件失败", detail=str(exc)) from exc
    return path
