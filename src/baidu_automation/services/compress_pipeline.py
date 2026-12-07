"""压缩与上传流水线: 压缩成功后逐包上传, 全部成功后再删源."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from baidu_automation.adapters.baidu.progress import ProgressCallback
from baidu_automation.core.exceptions import BaiduAutomationError, CompressError
from baidu_automation.services.batch_service import BatchItemResult
from baidu_automation.services.compress_service import (
    CompressItemResult,
    CompressProgress,
    CompressService,
)

CompressProgressCallback = Callable[[CompressProgress], None]
CancelCheck = Callable[[], bool]


class BatchUploader(Protocol):
    """上传执行器接口, 便于测试替换 BatchService."""

    def upload_file(
        self,
        local_path: str | Path,
        remote_dir: str | None = None,
        *,
        name: str | None = None,
        overwrite: bool = False,
        progress: ProgressCallback | None = None,
    ) -> BatchItemResult: ...


@dataclass(slots=True)
class CompressUploadItem:
    """一个压缩项的压缩 + 上传结果."""

    compress: CompressItemResult
    uploads: list[BatchItemResult] = field(default_factory=list)
    error: str | None = None
    deleted_source: bool = False

    @property
    def ok(self) -> bool:
        return self.compress.ok and self.error is None and all(upload.ok for upload in self.uploads)

    @property
    def source(self) -> Path:
        return self.compress.source


@dataclass(slots=True)
class CompressUploadResult:
    """批量压缩上传汇总."""

    items: list[CompressUploadItem] = field(default_factory=list)
    cancelled: bool = False

    @property
    def total(self) -> int:
        return len(self.items)

    @property
    def skipped(self) -> int:
        return sum(1 for item in self.items if item.compress.skipped)

    @property
    def succeeded(self) -> int:
        return sum(1 for item in self.items if item.ok and not item.compress.skipped)

    @property
    def failures(self) -> list[CompressUploadItem]:
        return [item for item in self.items if not item.ok]


class CompressPipelineService:
    """先压缩, 再逐个压缩包上传; 上传全部成功后才允许删源."""

    def __init__(self, compress: CompressService, batch: BatchUploader) -> None:
        self._compress = compress
        self._batch = batch

    def run(
        self,
        source_dir: Path | str,
        output_dir: Path | str | None = None,
        *,
        remote_dir: str | None = None,
        format: str | None = None,
        level: int | None = None,
        volume_size: str | None = None,
        password: str | None = None,
        overwrite: bool = False,
        upload_overwrite: bool = False,
        skip_existing: bool = False,
        resume: bool = True,
        delete_source: bool = False,
        compress_progress: CompressProgressCallback | None = None,
        upload_progress: ProgressCallback | None = None,
        should_cancel: CancelCheck | None = None,
    ) -> CompressUploadResult:
        compressed = self._compress.compress_dir(
            source_dir,
            output_dir,
            format=format,
            level=level,
            volume_size=volume_size,
            password=password,
            overwrite=overwrite,
            delete_source=False,
            progress=compress_progress,
            should_cancel=should_cancel,
        )
        outcome = CompressUploadResult(items=[], cancelled=compressed.cancelled)

        for compressed_item in compressed.items:
            item = CompressUploadItem(compress=compressed_item)
            outcome.items.append(item)
            if compressed.cancelled:
                continue
            if should_cancel is not None and should_cancel():
                outcome.cancelled = True
                break
            if compressed_item.error is not None:
                item.error = compressed_item.error
                continue
            if not compressed_item.parts:
                item.error = "没有可上传的压缩包"
                continue

            for part in compressed_item.parts:
                if should_cancel is not None and should_cancel():
                    outcome.cancelled = True
                    break
                try:
                    upload_kwargs: dict[str, object] = {
                        "overwrite": upload_overwrite,
                        "progress": upload_progress,
                    }
                    if skip_existing:
                        upload_kwargs["skip_existing"] = True
                    if not resume:
                        upload_kwargs["resume"] = False
                    uploaded = self._batch.upload_file(part, remote_dir, **upload_kwargs)  # type: ignore[arg-type]
                except BaiduAutomationError as exc:
                    item.error = str(exc)
                    break
                item.uploads.append(uploaded)
                if not uploaded.ok:
                    item.error = uploaded.error or "上传失败"
                    break

            if outcome.cancelled:
                break
            if item.error is None and delete_source and not compressed_item.skipped:
                try:
                    self._compress.delete_source(compressed_item)
                except CompressError as exc:
                    item.error = str(exc)
                else:
                    item.deleted_source = True

        return outcome
