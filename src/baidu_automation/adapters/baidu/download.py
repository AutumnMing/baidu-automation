"""下载协议执行: 流式写入、断点续传与有条件重试."""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import AbstractContextManager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from baidu_automation.adapters.baidu.progress import (
    DownloadProgress,
    DownloadProgressCallback,
)
from baidu_automation.api.transfer import DownloadStream, TransferAPI
from baidu_automation.core.exceptions import (
    DownloadCancelledError,
    DownloadError,
    HTTPError,
    NetworkError,
)


@dataclass
class DownloadResult:
    """一次下载的结果."""

    path: str
    local_path: Path
    size: int
    resumed_from: int = 0
    attempts: int = 1
    skipped: bool = False


def _file_md5(path: Path, chunk_size: int = 1024 * 1024) -> str:
    """流式计算本地文件 MD5 小写十六进制摘要."""
    digest = hashlib.md5()
    with path.open("rb") as handle:
        while chunk := handle.read(chunk_size):
            digest.update(chunk)
    return digest.hexdigest()


def _read_meta(meta_path: Path) -> dict[str, Any] | None:
    if not meta_path.exists():
        return None
    try:
        data = json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _write_meta(meta_path: Path, payload: dict[str, Any]) -> None:
    tmp_path = meta_path.with_name(f"{meta_path.name}.tmp")
    tmp_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp_path, meta_path)


def _cleanup_staging(part: Path, meta_path: Path) -> None:
    for path in (part, meta_path, meta_path.with_name(f"{meta_path.name}.tmp")):
        path.unlink(missing_ok=True)


def _has_pending_chunks(meta: dict[str, Any] | None, expected_size: int) -> bool:
    if meta is None or "part_size" not in meta:
        return False
    part_size = meta.get("part_size")
    done = meta.get("done")
    if not isinstance(part_size, int) or part_size <= 0 or not isinstance(done, list):
        return False
    total_chunks = (expected_size + part_size - 1) // part_size
    return len(set(done)) < total_chunks


class DownloadSource(Protocol):
    """可打开下载流的来源, 便于测试替换."""

    def open(
        self,
        remote_path: str,
        *,
        start: int | None,
        end: int | None = None,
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
        end: int | None = None,
        app_id: str | None,
        user_id: int | None,
    ) -> AbstractContextManager[DownloadStream]:
        return self._transfer.open_download(
            remote_path, app_id=app_id, user_id=user_id, start=start, end=end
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
        multipart_threshold: int = 64 * 1024 * 1024,
        part_size: int = 8 * 1024 * 1024,
        part_concurrency: int = 3,
    ) -> None:
        self._source = source
        self._max_attempts = max(1, max_attempts)
        self._backoff = backoff
        self._sleep = sleep
        self._multipart_threshold = max(1, multipart_threshold)
        self._part_size = max(1, part_size)
        self._part_concurrency = max(1, part_concurrency)

    def download(
        self,
        remote_path: str,
        local_path: str | Path,
        *,
        app_id: str | None = None,
        user_id: int | None = None,
        resume: bool = True,
        overwrite: bool = False,
        expected_size: int | None = None,
        expected_md5: str | None = None,
        progress: DownloadProgressCallback | None = None,
        is_cancelled: Callable[[], bool] | None = None,
        multipart: bool = True,
        concurrency: int | None = None,
    ) -> DownloadResult:
        """下载远端文件到本地, 写入 .part 临时文件并支持安全断点续传与分片并发."""
        if is_cancelled is not None and is_cancelled():
            raise DownloadCancelledError("下载已取消")

        local = Path(local_path)
        try:
            local.parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise DownloadError("创建本地目录失败", detail=str(exc)) from exc

        normalized_md5 = expected_md5.lower() if expected_md5 else None
        if not overwrite and self._is_target_complete(local, expected_size, normalized_md5):
            return DownloadResult(
                path=remote_path,
                local_path=local,
                size=local.stat().st_size,
                resumed_from=0,
                attempts=0,
                skipped=True,
            )

        part = local.with_name(f"{local.name}.part")
        meta_path = local.with_name(f"{local.name}.part.meta")
        self._prepare_staging(
            part,
            meta_path,
            remote_path=remote_path,
            resume=resume,
            expected_size=expected_size,
            expected_md5=normalized_md5,
        )

        existing_meta = _read_meta(meta_path) if resume else None
        if (
            resume
            and part.exists()
            and expected_size is not None
            and part.stat().st_size == expected_size
            and not _has_pending_chunks(existing_meta, expected_size)
        ):
            try:
                self._commit_part(
                    part,
                    meta_path,
                    local,
                    total=expected_size,
                    expected_size=expected_size,
                    expected_md5=normalized_md5,
                )
                return DownloadResult(
                    path=remote_path,
                    local_path=local,
                    size=expected_size,
                    resumed_from=expected_size,
                    attempts=0,
                )
            except DownloadError:
                _cleanup_staging(part, meta_path)

        workers = max(1, concurrency or self._part_concurrency)
        if (
            multipart
            and expected_size is not None
            and expected_size >= self._multipart_threshold
            and workers > 1
        ):
            mp_result = self._download_multipart(
                remote_path,
                local,
                part,
                meta_path,
                total=expected_size,
                app_id=app_id,
                user_id=user_id,
                resume=resume,
                expected_md5=normalized_md5,
                workers=workers,
                progress=progress,
                is_cancelled=is_cancelled,
            )
            if mp_result is not None:
                return mp_result

        return self._download_single(
            remote_path,
            local,
            part,
            meta_path,
            app_id=app_id,
            user_id=user_id,
            resume=resume,
            expected_size=expected_size,
            expected_md5=normalized_md5,
            progress=progress,
            is_cancelled=is_cancelled,
        )

    def _download_single(
        self,
        remote_path: str,
        local: Path,
        part: Path,
        meta_path: Path,
        *,
        app_id: str | None,
        user_id: int | None,
        resume: bool,
        expected_size: int | None,
        expected_md5: str | None,
        progress: DownloadProgressCallback | None,
        is_cancelled: Callable[[], bool] | None,
    ) -> DownloadResult:
        resumed_from = 0
        last_error: Exception | None = None

        for attempt in range(1, self._max_attempts + 1):
            if is_cancelled is not None and is_cancelled():
                raise DownloadCancelledError("下载已取消")

            start = part.stat().st_size if (resume and part.exists()) else 0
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

                    # 仅在服务端明确返回 206 且起始偏移匹配时追加, 否则从头写
                    can_append = (
                        stream.status_code == 206
                        and start > 0
                        and (stream.range_start is None or stream.range_start == start)
                    )
                    mode = "ab" if can_append else "wb"
                    written = start if can_append else 0
                    total = stream.total_size if stream.total_size is not None else expected_size

                    _write_meta(
                        meta_path,
                        {
                            "remote_path": remote_path,
                            "size": total,
                            "md5": expected_md5,
                        },
                    )

                    with part.open(mode) as handle:
                        for chunk in stream.chunks:
                            if is_cancelled is not None and is_cancelled():
                                raise DownloadCancelledError("下载已取消")
                            if not chunk:
                                continue
                            handle.write(chunk)
                            written += len(chunk)
                            if progress is not None:
                                progress(DownloadProgress(local.name, written, total))

                final_size = self._commit_part(
                    part,
                    meta_path,
                    local,
                    total=total,
                    expected_size=expected_size,
                    expected_md5=expected_md5,
                )
                return DownloadResult(
                    path=remote_path,
                    local_path=local,
                    size=final_size,
                    resumed_from=resumed_from if can_append else 0,
                    attempts=attempt,
                )

            except DownloadError:
                raise
            except HTTPError as exc:
                last_error = exc
                if exc.status_code == 416 and attempt < self._max_attempts:
                    # Range 越界通常是本地 .part 长度过期, 清理后从头重试
                    _cleanup_staging(part, meta_path)
                    resumed_from = 0
                    continue
                if not exc.retryable or attempt >= self._max_attempts:
                    raise DownloadError("下载失败", detail=str(exc)) from exc
                self._sleep(self._backoff * (2 ** (attempt - 1)))
            except NetworkError as exc:
                last_error = exc
                if not exc.retryable or attempt >= self._max_attempts:
                    raise DownloadError("下载失败", detail=str(exc)) from exc
                self._sleep(self._backoff * (2 ** (attempt - 1)))

        raise DownloadError("下载失败", detail=str(last_error) if last_error else None)

    def _download_multipart(
        self,
        remote_path: str,
        local: Path,
        part: Path,
        meta_path: Path,
        *,
        total: int,
        app_id: str | None,
        user_id: int | None,
        resume: bool,
        expected_md5: str | None,
        workers: int,
        progress: DownloadProgressCallback | None,
        is_cancelled: Callable[[], bool] | None,
    ) -> DownloadResult | None:
        """大文件保守多 Range 分片并发下载; 遇到不支持 206 或风控时返回 None 降级单连接."""
        part_size = self._part_size
        ranges = [
            (idx, idx * part_size, min((idx + 1) * part_size - 1, total - 1))
            for idx in range((total + part_size - 1) // part_size)
        ]

        done_set: set[int] = set()
        if resume and part.exists():
            meta = _read_meta(meta_path)
            if (
                meta is not None
                and meta.get("part_size") == part_size
                and isinstance(meta.get("done"), list)
            ):
                done_set = {
                    int(i)
                    for i in meta["done"]
                    if isinstance(i, int) and 0 <= i < len(ranges)
                }

        resumed_bytes = sum(ranges[i][2] - ranges[i][1] + 1 for i in done_set)
        if not part.exists() or not done_set:
            part.write_bytes(b"")

        _write_meta(
            meta_path,
            {
                "remote_path": remote_path,
                "size": total,
                "md5": expected_md5,
                "part_size": part_size,
                "done": sorted(done_set),
            },
        )

        pending = [item for item in ranges if item[0] not in done_set]
        if not pending:
            final_size = self._commit_part(
                part,
                meta_path,
                local,
                total=total,
                expected_size=total,
                expected_md5=expected_md5,
            )
            return DownloadResult(
                path=remote_path,
                local_path=local,
                size=final_size,
                resumed_from=resumed_bytes,
                attempts=0,
            )

        file_lock = threading.Lock()
        meta_lock = threading.Lock()
        fallback_event = threading.Event()
        written_bytes = resumed_bytes

        def fetch_chunk(idx: int, start: int, end: int) -> None:
            expected_len = end - start + 1
            last_err: Exception | None = None
            for attempt in range(1, self._max_attempts + 1):
                if fallback_event.is_set():
                    return
                if is_cancelled is not None and is_cancelled():
                    raise DownloadCancelledError("下载已取消")

                try:
                    with self._source.open(
                        remote_path,
                        start=start,
                        end=end,
                        app_id=app_id,
                        user_id=user_id,
                    ) as stream:
                        if "json" in stream.content_type.lower():
                            body = b"".join(stream.chunks)[:300]
                            raise DownloadError(
                                "接口返回错误而非文件内容",
                                detail=body.decode("utf-8", "replace"),
                            )
                        if stream.status_code != 206 or (
                            stream.range_start is not None and stream.range_start != start
                        ):
                            fallback_event.set()
                            return

                        offset = start
                        received = 0
                        for chunk in stream.chunks:
                            if is_cancelled is not None and is_cancelled():
                                raise DownloadCancelledError("下载已取消")
                            if fallback_event.is_set():
                                return
                            if not chunk:
                                continue
                            with file_lock:
                                with part.open("r+b") as handle:
                                    handle.seek(offset)
                                    handle.write(chunk)
                                offset += len(chunk)
                                received += len(chunk)

                        if received != expected_len:
                            raise NetworkError(
                                f"分片大小不一致: 期望 {expected_len}, 实际 {received}"
                            )

                    with meta_lock:
                        done_set.add(idx)
                        _write_meta(
                            meta_path,
                            {
                                "remote_path": remote_path,
                                "size": total,
                                "md5": expected_md5,
                                "part_size": part_size,
                                "done": sorted(done_set),
                            },
                        )
                        nonlocal written_bytes
                        written_bytes += received
                        current_written = written_bytes
                    if progress is not None:
                        progress(DownloadProgress(local.name, current_written, total))
                    return
                except DownloadError:
                    raise
                except HTTPError as exc:
                    last_err = exc
                    if exc.status_code in (403, 429):
                        # 触发风控或限流时降级回单连接流式下载
                        fallback_event.set()
                        return
                    if not exc.retryable or attempt >= self._max_attempts:
                        raise DownloadError("分片下载失败", detail=str(exc)) from exc
                    self._sleep(self._backoff * (2 ** (attempt - 1)))
                except NetworkError as exc:
                    last_err = exc
                    if attempt >= self._max_attempts:
                        raise DownloadError("分片下载失败", detail=str(exc)) from exc
                    self._sleep(self._backoff * (2 ** (attempt - 1)))

            raise DownloadError("分片下载失败", detail=str(last_err) if last_err else None)

        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(fetch_chunk, idx, s, e) for idx, s, e in pending]
            for fut in futures:
                fut.result()

        if fallback_event.is_set():
            # 截断到连续已完成前缀, 交给单连接从断点继续
            prefix_chunks = 0
            while prefix_chunks in done_set:
                prefix_chunks += 1
            contiguous_bytes = min(prefix_chunks * part_size, total)
            if part.exists():
                with part.open("r+b") as handle:
                    handle.truncate(contiguous_bytes)
            _write_meta(
                meta_path,
                {
                    "remote_path": remote_path,
                    "size": total,
                    "md5": expected_md5,
                },
            )
            return None

        final_size = self._commit_part(
            part,
            meta_path,
            local,
            total=total,
            expected_size=total,
            expected_md5=expected_md5,
        )
        return DownloadResult(
            path=remote_path,
            local_path=local,
            size=final_size,
            resumed_from=resumed_bytes,
            attempts=1,
        )

    @staticmethod
    def _is_target_complete(
        local: Path, expected_size: int | None, expected_md5: str | None
    ) -> bool:
        if not local.is_file() or expected_size is None:
            return False
        if local.stat().st_size != expected_size:
            return False
        return expected_md5 is None or _file_md5(local) == expected_md5

    @staticmethod
    def _prepare_staging(
        part: Path,
        meta_path: Path,
        *,
        remote_path: str,
        resume: bool,
        expected_size: int | None,
        expected_md5: str | None,
    ) -> None:
        if not resume:
            _cleanup_staging(part, meta_path)
            return
        if not part.exists():
            meta_path.unlink(missing_ok=True)
            return

        meta = _read_meta(meta_path)
        if meta is not None:
            meta_size = meta.get("size")
            meta_md5 = meta.get("md5")
            if meta.get("remote_path") != remote_path:
                _cleanup_staging(part, meta_path)
                return
            if expected_size is not None and meta_size is not None and meta_size != expected_size:
                _cleanup_staging(part, meta_path)
                return
            if expected_md5 is not None and meta_md5 is not None and meta_md5 != expected_md5:
                _cleanup_staging(part, meta_path)
                return

        if expected_size is not None and part.stat().st_size > expected_size:
            _cleanup_staging(part, meta_path)

    @staticmethod
    def _commit_part(
        part: Path,
        meta_path: Path,
        local: Path,
        *,
        total: int | None,
        expected_size: int | None,
        expected_md5: str | None,
    ) -> int:
        final_size = part.stat().st_size
        target_size = expected_size if expected_size is not None else total
        if target_size is not None and final_size != target_size:
            raise DownloadError(
                "下载大小与服务器声明不一致",
                detail=f"本地 {final_size} 字节, 远端 {target_size} 字节",
            )
        if expected_md5 is not None:
            actual_md5 = _file_md5(part)
            if actual_md5 != expected_md5:
                _cleanup_staging(part, meta_path)
                raise DownloadError(
                    "下载文件 MD5 校验失败",
                    detail=f"期望 {expected_md5}, 实际 {actual_md5}",
                )
        os.replace(part, local)
        meta_path.unlink(missing_ok=True)
        return final_size
