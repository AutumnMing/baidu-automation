"""下载协议执行: 流式写入、断点续传与有条件重试."""

from __future__ import annotations

import time
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from baidu_automation.adapters.baidu.progress import (
    DownloadProgress,
    DownloadProgressCallback,
)
from baidu_automation.api.transfer import DownloadStream, TransferAPI
from baidu_automation.core.exceptions import DownloadError, HTTPError, NetworkError


@dataclass
class DownloadResult:
    """一次下载的结果."""

    path: str
    local_path: Path
    size: int
    resumed_from: int = 0
    attempts: int = 1


class DownloadSource(Protocol):
    """可打开下载流的来源, 便于测试替换."""

    def open(
        self,
        remote_path: str,
        *,
        start: int | None,
        app_id: str | None,
        user_id: int | None,
    ) -> AbstractContextManager[DownloadStream]: ...


class TransferDownloadSource:
    """基于 TransferAPI 的下载来源."""

    def __init__(self, transfer: TransferAPI) -> None:
        self._transfer = transfer

    def open(
        self,
        remote_path: str,
        *,
        start: int | None,
        app_id: str | None,
        user_id: int | None,
    ) -> AbstractContextManager[DownloadStream]:
        return self._transfer.open_download(
            remote_path, app_id=app_id, user_id=user_id, start=start
        )


class DownloadAdapter:
    """流式下载执行者."""

    def __init__(
        self,
        source: DownloadSource,
        *,
        max_attempts: int = 3,
        backoff: float = 0.5,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._source = source
        self._max_attempts = max(1, max_attempts)
        self._backoff = backoff
        self._sleep = sleep

    def download(
        self,
        remote_path: str,
        local_path: str | Path,
        *,
        app_id: str | None = None,
        user_id: int | None = None,
        resume: bool = True,
        progress: DownloadProgressCallback | None = None,
    ) -> DownloadResult:
        """下载远端文件到本地, 失败时用 Range 从断点续传."""
        local = Path(local_path)
        try:
            local.parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise DownloadError("创建本地目录失败", detail=str(exc)) from exc

        resumed_from = 0
        last_error: Exception | None = None

        for attempt in range(1, self._max_attempts + 1):
            start = local.stat().st_size if (resume and local.exists()) else 0
            if start and resumed_from == 0:
                resumed_from = start

            try:
                with self._source.open(
                    remote_path,
                    start=start or None,
                    app_id=app_id,
                    user_id=user_id,
                ) as stream:
                    if "json" in stream.content_type.lower():
                        body = b"".join(stream.chunks)[:300]
                        raise DownloadError(
                            "接口返回错误而非文件内容",
                            detail=body.decode("utf-8", "replace"),
                        )

                    # 服务器可能忽略 Range, 此时必须从头写, 不能追加
                    mode = "ab" if (stream.status_code == 206 and start) else "wb"
                    written = start if mode == "ab" else 0

                    total = stream.total_size
                    with local.open(mode) as handle:
                        for chunk in stream.chunks:
                            if not chunk:
                                continue
                            handle.write(chunk)
                            written += len(chunk)
                            if progress is not None:
                                progress(DownloadProgress(local.name, written, total))

                final_size = local.stat().st_size
                if total is not None and final_size != total:
                    raise DownloadError(
                        "下载大小与服务器声明不一致",
                        detail=f"本地 {final_size} 字节, 远端 {total} 字节",
                    )
                return DownloadResult(
                    path=remote_path,
                    local_path=local,
                    size=final_size,
                    resumed_from=resumed_from if mode == "ab" else 0,
                    attempts=attempt,
                )

            except DownloadError:
                raise
            except (NetworkError, HTTPError) as exc:
                last_error = exc
                if not getattr(exc, "retryable", False) or attempt >= self._max_attempts:
                    raise DownloadError("下载失败", detail=str(exc)) from exc
                self._sleep(self._backoff * (2 ** (attempt - 1)))

        raise DownloadError("下载失败", detail=str(last_error) if last_error else None)
