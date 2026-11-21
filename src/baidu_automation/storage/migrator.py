"""旧版本数据目录迁移.

旧版本把令牌与任务库直接放在 user_config_dir 根目录; 引入账户后统一归入
profiles/default/。迁移幂等, 失败时保留源文件, 不覆盖已有目标文件。
"""

from __future__ import annotations

import shutil
from pathlib import Path

from baidu_automation.core.config import Settings
from baidu_automation.core.constants import DEFAULT_ACCOUNT, PROFILES_DIR_NAME
from baidu_automation.core.exceptions import StorageError
from baidu_automation.core.logging import get_logger

logger = get_logger()

# 迁移完成标记, 避免每次启动重复检查
MIGRATION_MARKER = ".migrated-v2"

# 需要迁移的旧版文件; SQLite 的 WAL 附属文件必须一起迁移
LEGACY_FILES = ("token.dat", "tasks.db", "tasks.db-wal", "tasks.db-shm")


class StorageMigrator:
    """把旧版根目录数据迁移到默认账户目录."""

    @classmethod
    def migrate(cls, settings: Settings) -> list[Path]:
        """执行迁移, 返回已迁移的目标路径; 无需迁移时返回空列表."""
        root = settings.user_config_dir
        marker = root / MIGRATION_MARKER
        # 旧数据按定义属于 default 账户, 与当前命令指定的账户无关
        target_dir = root / PROFILES_DIR_NAME / DEFAULT_ACCOUNT

        if marker.exists():
            return []

        moved: list[Path] = []
        conflicts: list[Path] = []
        for name in LEGACY_FILES:
            source = root / name
            if not source.exists():
                continue
            target = target_dir / name
            if target.exists():
                conflicts.append(source)
                continue
            try:
                target_dir.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, target)
                source.unlink()
            except OSError as exc:
                raise StorageError("迁移旧数据失败", detail=f"{source} -> {target}: {exc}") from exc
            moved.append(target)

        if conflicts:
            # 不覆盖已有目标, 也不写标记, 便于用户手工处理后再迁移
            logger.warning(
                "旧数据未迁移, 目标文件已存在: {}",
                ", ".join(str(path) for path in conflicts),
            )
            return moved

        if moved:
            try:
                marker.write_text("migrated\n", encoding="utf-8")
            except OSError as exc:
                raise StorageError("写入迁移标记失败", detail=str(exc)) from exc
            logger.info("已迁移旧数据到 {}", target_dir)
        return moved
