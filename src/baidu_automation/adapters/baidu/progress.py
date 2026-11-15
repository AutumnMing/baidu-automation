"""上传进度事件与回调协议."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True)
class UploadProgress:
    """单次进度事件."""

    filename: str
    uploaded_bytes: int
    total_bytes: int
    part_index: int
    part_total: int

    @property
    def percent(self) -> float:
        if self.total_bytes <= 0:
            return 100.0
        return min(100.0, self.uploaded_bytes * 100.0 / self.total_bytes)


ProgressCallback = Callable[[UploadProgress], None]


@dataclass(frozen=True)
class DownloadProgress:
    """下载进度事件, `total_bytes` 未知时为 None."""

    filename: str
    downloaded_bytes: int
    total_bytes: int | None

    @property
    def percent(self) -> float:
        if not self.total_bytes:
            return 0.0
        return min(100.0, self.downloaded_bytes * 100.0 / self.total_bytes)


DownloadProgressCallback = Callable[[DownloadProgress], None]
