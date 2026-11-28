"""批量压缩业务编排: 扫描第一层、命名、跳过、校验与删源判断."""

from __future__ import annotations

import contextlib
import re
import shutil
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from baidu_automation.adapters.sevenzip import (
    SevenZipCancelled,
    SevenZipResult,
    SevenZipRunner,
)
from baidu_automation.core.config import Settings
from baidu_automation.core.exceptions import BaiduAutomationError, CompressError
from baidu_automation.tasks.manager import TaskManager
from baidu_automation.tasks.models import Task
from baidu_automation.tasks.states import TaskStatus, TaskType

ProgressCallback = Callable[["CompressProgress"], None]
CancelCheck = Callable[[], bool]


class CompressRunner(Protocol):
    """压缩执行器接口, 便于测试替换 7z."""

    def compress(
        self,
        source: Path | str,
        target: Path | str,
        *,
        format: str = "7z",
        level: int = 5,
        volume_size: str | None = None,
        password: str | None = None,
        progress: Callable[[float], None] | None = None,
        should_cancel: Callable[[], bool] | None = None,
    ) -> SevenZipResult: ...


@dataclass(slots=True)
class CompressProgress:
    """单个子项的压缩进度."""

    index: int
    total: int
    source: Path
    percent: float

    @property
    def overall(self) -> float:
        """整体进度, 0-100."""
        if self.total <= 0:
            return 0.0
        finished = self.index - 1 + self.percent / 100.0
        return min(100.0, finished * 100.0 / self.total)


@dataclass(slots=True)
class CompressItemResult:
    """单个子项的压缩结果."""

    source: Path
    target: Path
    parts: list[Path] = field(default_factory=list)
    task: Task | None = None
    skipped: bool = False
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.error is None


@dataclass(slots=True)
class CompressResult:
    """批量压缩汇总, 保持输入顺序."""

    items: list[CompressItemResult] = field(default_factory=list)
    cancelled: bool = False

    @property
    def total(self) -> int:
        return len(self.items)

    @property
    def skipped(self) -> int:
        return sum(1 for item in self.items if item.skipped)

    @property
    def succeeded(self) -> int:
        return sum(1 for item in self.items if item.ok and not item.skipped)

    @property
    def failures(self) -> list[CompressItemResult]:
        return [item for item in self.items if not item.ok]


class CompressService:
    """压缩流程的业务入口; 只负责压缩, 上传编排由 pipeline 负责."""

    def __init__(
        self,
        settings: Settings,
        tasks: TaskManager,
        *,
        runner: CompressRunner | None = None,
    ) -> None:
        self._settings = settings
        self._tasks = tasks
        self._runner = runner or SevenZipRunner(settings.sevenzip_path)

    def scan(self, source_dir: Path | str) -> list[Path]:
        """返回源目录第一层的子项, 跳过符号链接."""
        root = Path(source_dir).expanduser()
        if not root.is_dir():
            raise CompressError("源目录不存在", detail=str(root))
        return sorted(
            (child for child in root.iterdir() if not child.is_symlink()),
            key=lambda child: child.name.lower(),
        )

    def compress_dir(
        self,
        source_dir: Path | str,
        output_dir: Path | str | None = None,
        *,
        format: str | None = None,
        level: int | None = None,
        volume_size: str | None = None,
        password: str | None = None,
        overwrite: bool = False,
        delete_source: bool = False,
        progress: ProgressCallback | None = None,
        should_cancel: CancelCheck | None = None,
    ) -> CompressResult:
        """压缩源目录第一层的每个子项.

        `delete_source=True` 时只在本服务内完成压缩后删除; 若还要上传,
        调用方应传 False, 上传成功后再调用 `delete_source()`.
        """
        root = Path(source_dir).expanduser()
        output = Path(output_dir).expanduser() if output_dir is not None else root
        output.mkdir(parents=True, exist_ok=True)

        fmt = (format or self._settings.compress_format).strip().lower()
        lvl = self._settings.compress_level if level is None else level
        volume = volume_size if volume_size is not None else self._settings.compress_volume_size
        if fmt not in {"7z", "zip"}:
            raise CompressError("不支持的压缩格式", detail=fmt)
        if not 0 <= lvl <= 9:
            raise CompressError("压缩级别必须在 0-9 之间", detail=str(lvl))
        if volume and fmt != "7z":
            raise CompressError("只有 7z 格式支持分卷", detail=fmt)

        children = self.scan(root)
        output_resolved = output.resolve()
        if output_resolved == root.resolve():
            # 输出目录就是源目录时, 不能把上一次生成的压缩包再压一遍
            children = self._exclude_generated_archives(children)
        else:
            # 输出目录位于某个子项内部时, 跳过该子项, 避免把输出目录自身压进去
            children = [
                child for child in children if not output_resolved.is_relative_to(child.resolve())
            ]
        result = CompressResult(items=[])
        total = len(children)

        for index, source in enumerate(children, start=1):
            if should_cancel is not None and should_cancel():
                result.cancelled = True
                break
            target = output / f"{source.name}.{fmt}"
            existing = self._existing_parts(target)
            if existing and not overwrite:
                result.items.append(
                    CompressItemResult(
                        source=source,
                        target=target,
                        parts=existing,
                        skipped=True,
                    )
                )
                continue

            size = self._source_size(source)
            task = self._tasks.create(TaskType.COMPRESS, str(source), str(target), size=size)
            self._tasks.start(task)
            item = CompressItemResult(source=source, target=target, task=task)

            def cancel_check(task: Task = task) -> bool:
                if self._tasks.is_cancelled(task):
                    return True
                return should_cancel is not None and should_cancel()

            on_progress = self._progress_handler(
                task,
                size,
                index,
                total,
                source,
                progress,
                [0.0],
            )

            try:
                compressed = self._runner.compress(
                    source,
                    target,
                    format=fmt,
                    level=lvl,
                    volume_size=volume,
                    password=password,
                    progress=on_progress,
                    should_cancel=cancel_check,
                )
            except SevenZipCancelled:
                self._tasks.transition(task, TaskStatus.CANCELLED, error="用户取消")
                item.error = "用户取消"
                result.items.append(item)
                result.cancelled = True
                break
            except BaiduAutomationError as exc:
                self._tasks.fail(task, str(exc))
                item.error = str(exc)
                result.items.append(item)
                continue

            item.parts = compressed.parts
            self._tasks.complete(task)
            if overwrite:
                keep = set(compressed.parts)
                for stale in existing:
                    if stale not in keep:
                        with contextlib.suppress(OSError):
                            stale.unlink()
            if delete_source:
                try:
                    self.delete_source(item)
                except CompressError as exc:
                    item.error = str(exc)
            result.items.append(item)

        return result

    def _progress_handler(
        self,
        task: Task,
        size: int,
        index: int,
        total: int,
        source: Path,
        progress: ProgressCallback | None,
        next_update: list[float],
    ) -> Callable[[float], None]:
        def on_progress(percent: float) -> None:
            if size > 0:
                task.transferred = min(size, int(size * percent / 100.0))
            if percent >= next_update[0] or percent >= 100.0:
                self._tasks.update(task)
                next_update[0] = percent + 5.0
            if progress is not None:
                progress(
                    CompressProgress(
                        index=index,
                        total=total,
                        source=source,
                        percent=percent,
                    )
                )

        return on_progress

    def delete_source(self, item: CompressItemResult) -> None:
        """删除已成功压缩的源; 跳过项与失败项必须保留."""
        if item.skipped:
            raise CompressError("跳过的项不删除源", detail=str(item.source))
        if item.error:
            raise CompressError("失败的项不删除源", detail=str(item.source))
        try:
            if item.source.is_dir():
                shutil.rmtree(item.source)
            else:
                item.source.unlink(missing_ok=True)
        except OSError as exc:
            raise CompressError("删除源失败", detail=str(exc)) from exc

    @staticmethod
    def _exclude_generated_archives(children: list[Path]) -> list[Path]:
        """剔除形如 `<已有子项>.7z`、`<已有子项>.zip` 或带分卷后缀的产物."""
        names = {child.name for child in children}
        pattern = re.compile(
            r"^(?P<stem>.+)\.(?:7z|zip)(?:\.\d{3})?$",
            re.IGNORECASE,
        )
        kept: list[Path] = []
        for child in children:
            match = pattern.match(child.name)
            if match is not None and match.group("stem") in names:
                continue
            kept.append(child)
        return kept

    @staticmethod
    def _existing_parts(target: Path) -> list[Path]:
        if not target.parent.is_dir():
            return []
        prefix = f"{target.name}."
        return sorted(
            path
            for path in target.parent.iterdir()
            if path.is_file() and (path.name == target.name or path.name.startswith(prefix))
        )

    @staticmethod
    def _source_size(source: Path) -> int:
        try:
            if source.is_file():
                return source.stat().st_size
            total = 0
            for child in source.rglob("*"):
                if child.is_file() and not child.is_symlink():
                    total += child.stat().st_size
            return total
        except OSError:
            return 0
