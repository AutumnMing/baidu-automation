"""上传协议执行: 分片切分、MD5 计算、分片上传与合并提交.

协议要点(见 docs/Baidu-api-reference.md 第 6 节):
- 先按分片大小计算每片 MD5, 用 block_list 预上传拿到 uploadid;
- 上传域名必须由 locateupload 下发;
- 只上传预上传响应 block_list 指定的分片;
- 最后用同一份 block_list 创建文件。
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
from collections.abc import Callable
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from baidu_automation.adapters.baidu.progress import ProgressCallback, UploadProgress
from baidu_automation.api.transfer import TransferAPI
from baidu_automation.core.constants import PCS_BASE
from baidu_automation.core.enums import ErrorCode
from baidu_automation.core.exceptions import (
    APIError,
    HTTPError,
    NetworkError,
    UploadCancelledError,
    UploadError,
)

DEFAULT_CHUNK_SIZE = 4 * 1024 * 1024
MAX_PARTS = 1024

# rtype(precreate/create) -> ondup(pcs/file 单步上传) 语义映射:
# ondup 官方取值: fail(冲突失败) / newcopy(冲突重命名) / overwrite(冲突覆盖)
_RTYPE_TO_ONDUP: dict[int, str] = {
    0: "fail",
    1: "newcopy",
    2: "newcopy",
    3: "overwrite",
}
_SINGLE_UPLOAD_UNSUPPORTED_ERRNOS = frozenset({ErrorCode.NO_PERMISSION, 31024})


def _ondup_for_rtype(rtype: int) -> str:
    return _RTYPE_TO_ONDUP.get(rtype, "newcopy")


# 官方错误码 -> 可读提示
_ERROR_HINTS = {
    -10: "网盘容量不足",
    31024: "应用未开通上传权限",
    31064: "上传路径错误, 通常需要位于 /apps/{appname}",
    31190: "分片或 block_list 不一致",
    31363: "分片缺失, 请重试",
    31364: "超出分片大小限制",
    31365: "文件总大小超出当前账号上限",
}


@dataclass
class UploadResult:
    """一次上传的结果."""

    path: str
    size: int
    fs_id: int | None = None
    md5: str | None = None
    part_count: int = 0
    block_list: list[str] = field(default_factory=list)
    rapid_uploaded: bool = False
    resumed_parts: int = 0
    skipped: bool = False


_STALE_STATE_ERRNOS = frozenset({31190, 31363})


def _state_file_path(state_dir: Path, local_path: Path, remote_path: str) -> Path:
    key = hashlib.sha256(f"{local_path.resolve()}->{remote_path}".encode()).hexdigest()[:24]
    return state_dir / f"{key}.json"


def _read_state(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _write_state(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(f"{path.name}.tmp")
    tmp_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp_path, path)


def _cleanup_state(path: Path | None) -> None:
    if path is None:
        return
    for candidate in (path, path.with_name(f"{path.name}.tmp")):
        candidate.unlink(missing_ok=True)


def compute_block_md5(path: Path, chunk_size: int) -> list[str]:
    """按分片顺序计算 MD5, 采用流式读取, 不会整体载入内存."""
    digests: list[str] = []
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(chunk_size)
            if not chunk:
                break
            digests.append(hashlib.md5(chunk).hexdigest())
    return digests


class UploadAdapter:
    """三阶段上传执行者."""

    def __init__(self, transfer: TransferAPI, *, state_dir: Path | None = None) -> None:
        self._transfer = transfer
        self._state_dir = state_dir

    def upload_file(
        self,
        local_path: Path,
        remote_path: str,
        *,
        chunk_size: int = DEFAULT_CHUNK_SIZE,
        single_upload_limit: int = 0,
        rtype: int = 1,
        progress: ProgressCallback | None = None,
        is_cancelled: Callable[[], bool] | None = None,
        resume: bool = True,
        state_dir: Path | None = None,
        chunk_concurrency: int = 1,
    ) -> UploadResult:
        """上传单个文件.

        `rtype`: 1 冲突时重命名, 3 覆盖同名文件.
        """
        if chunk_size <= 0:
            raise UploadError("分片大小非法", detail=str(chunk_size))
        if chunk_concurrency <= 0:
            raise UploadError("分片并发数非法", detail=str(chunk_concurrency))

        self._check_cancelled(is_cancelled)

        try:
            stat = local_path.stat()
        except OSError as exc:
            raise UploadError("读取本地文件失败", detail=str(exc)) from exc
        size = stat.st_size
        mtime_ns = stat.st_mtime_ns
        if size <= 0:
            raise UploadError("不支持上传空文件", detail=str(local_path))

        if single_upload_limit > 0 and size <= single_upload_limit:
            single_result = self._try_single_upload(
                local_path,
                remote_path,
                size=size,
                rtype=rtype,
                progress=progress,
            )
            if single_result is not None:
                return single_result

        effective_state_dir = state_dir if state_dir is not None else self._state_dir
        state_path = (
            _state_file_path(effective_state_dir, local_path, remote_path)
            if effective_state_dir is not None
            else None
        )

        resumed = (
            self._try_load_state(
                state_path,
                local_path=local_path,
                remote_path=remote_path,
                size=size,
                mtime_ns=mtime_ns,
                chunk_size=chunk_size,
                rtype=rtype,
            )
            if resume and state_path is not None
            else None
        )

        if resumed is not None:
            block_list, uploadid, orig_needed, done_set = resumed
            part_count = len(block_list)
            rapid = False
            pending = [seq for seq in orig_needed if seq not in done_set]
            resumed_parts = len(orig_needed) - len(pending)
        else:
            block_list = compute_block_md5(local_path, chunk_size)
            part_count = len(block_list)
            if part_count > MAX_PARTS:
                raise UploadError(
                    f"分片数 {part_count} 超过上限 {MAX_PARTS}",
                    detail="请增大分片大小或改用更小的文件",
                )

            self._check_cancelled(is_cancelled)
            try:
                pre = self._transfer.precreate(remote_path, size, block_list, rtype=rtype)
            except APIError as exc:
                raise self._translate(exc) from exc

            rapid = pre.get("return_type") == 2
            raw_uploadid = pre.get("uploadid")
            if not rapid and not raw_uploadid:
                raise UploadError("预上传未返回 uploadid", detail=str(pre)[:200])
            uploadid = str(raw_uploadid or "")

            if rapid:
                orig_needed = []
            else:
                raw_needed = pre.get("block_list")
                if not isinstance(raw_needed, list) or not raw_needed:
                    orig_needed = list(range(part_count))
                else:
                    orig_needed = [int(seq) for seq in raw_needed]

            done_set = set()
            pending = list(orig_needed)
            resumed_parts = 0

            if not rapid and state_path is not None and pending:
                _write_state(
                    state_path,
                    self._build_state_payload(
                        local_path=local_path,
                        remote_path=remote_path,
                        size=size,
                        mtime_ns=mtime_ns,
                        chunk_size=chunk_size,
                        rtype=rtype,
                        uploadid=uploadid,
                        block_list=block_list,
                        needed=orig_needed,
                        done=done_set,
                    ),
                )

        if pending:
            self._check_cancelled(is_cancelled)
            hosts = self._resolve_hosts(remote_path, uploadid)
            state_payload = (
                self._build_state_payload(
                    local_path=local_path,
                    remote_path=remote_path,
                    size=size,
                    mtime_ns=mtime_ns,
                    chunk_size=chunk_size,
                    rtype=rtype,
                    uploadid=uploadid,
                    block_list=block_list,
                    needed=orig_needed,
                    done=done_set,
                )
                if state_path is not None
                else None
            )
            self._upload_pending_parts(
                local_path=local_path,
                remote_path=remote_path,
                uploadid=uploadid,
                size=size,
                chunk_size=chunk_size,
                hosts=hosts,
                orig_needed=orig_needed,
                pending=pending,
                done_set=done_set,
                chunk_concurrency=chunk_concurrency,
                state_path=state_path,
                state_payload=state_payload,
                progress=progress,
                is_cancelled=is_cancelled,
            )
        elif rapid and progress is not None:
            progress(
                UploadProgress(
                    filename=local_path.name,
                    uploaded_bytes=size,
                    total_bytes=size,
                    part_index=part_count,
                    part_total=part_count,
                )
            )
        elif resumed_parts > 0 and progress is not None:
            progress(
                UploadProgress(
                    filename=local_path.name,
                    uploaded_bytes=size,
                    total_bytes=size,
                    part_index=len(orig_needed),
                    part_total=len(orig_needed),
                )
            )

        self._check_cancelled(is_cancelled)
        try:
            created = self._transfer.create_file(
                remote_path, size, block_list, uploadid, rtype=rtype
            )
        except APIError as exc:
            if exc.errno in _STALE_STATE_ERRNOS:
                _cleanup_state(state_path)
            raise self._translate(exc) from exc

        _cleanup_state(state_path)
        return UploadResult(
            path=str(created.get("path") or remote_path),
            size=int(created.get("size") or size),
            fs_id=created.get("fs_id"),
            md5=created.get("md5"),
            part_count=part_count,
            block_list=block_list,
            rapid_uploaded=rapid,
            resumed_parts=resumed_parts,
        )

    @staticmethod
    def _build_state_payload(
        *,
        local_path: Path,
        remote_path: str,
        size: int,
        mtime_ns: int,
        chunk_size: int,
        rtype: int,
        uploadid: str,
        block_list: list[str],
        needed: list[int],
        done: set[int],
    ) -> dict[str, Any]:
        return {
            "local_path": str(local_path),
            "remote_path": remote_path,
            "size": size,
            "mtime_ns": mtime_ns,
            "chunk_size": chunk_size,
            "rtype": rtype,
            "uploadid": uploadid,
            "block_list": block_list,
            "needed": needed,
            "done": sorted(done),
        }

    @staticmethod
    def _try_load_state(
        state_path: Path,
        *,
        local_path: Path,
        remote_path: str,
        size: int,
        mtime_ns: int,
        chunk_size: int,
        rtype: int,
    ) -> tuple[list[str], str, list[int], set[int]] | None:
        state = _read_state(state_path)
        if state is None:
            return None
        if (
            state.get("size") != size
            or state.get("mtime_ns") != mtime_ns
            or state.get("chunk_size") != chunk_size
            or state.get("rtype") != rtype
            or state.get("remote_path") != remote_path
        ):
            return None
        uploadid = state.get("uploadid")
        block_list = state.get("block_list")
        needed = state.get("needed")
        done = state.get("done")
        if (
            not isinstance(uploadid, str)
            or not uploadid
            or not isinstance(block_list, list)
            or not block_list
            or not isinstance(needed, list)
            or not isinstance(done, list)
        ):
            return None
        return (
            [str(x) for x in block_list],
            uploadid,
            [int(x) for x in needed],
            {int(x) for x in done},
        )

    def _upload_pending_parts(
        self,
        *,
        local_path: Path,
        remote_path: str,
        uploadid: str,
        size: int,
        chunk_size: int,
        hosts: list[str],
        orig_needed: list[int],
        pending: list[int],
        done_set: set[int],
        chunk_concurrency: int,
        state_path: Path | None,
        state_payload: dict[str, Any] | None,
        progress: ProgressCallback | None,
        is_cancelled: Callable[[], bool] | None,
    ) -> None:
        total_parts = len(orig_needed)
        # 续传时从已传分片字节数起算进度
        uploaded = sum(
            min(chunk_size, size - seq * chunk_size) for seq in orig_needed if seq in done_set
        )
        completed_parts = len(done_set)
        host_index = 0
        workers = min(chunk_concurrency, len(pending))

        read_lock = threading.Lock()
        state_lock = threading.Lock()

        def upload_one(handle: Any, seq: int) -> None:
            nonlocal uploaded, completed_parts, host_index
            self._check_cancelled(is_cancelled)
            with read_lock:
                data = self._read_part(handle, seq, chunk_size, size)
            with state_lock:
                start_host = host_index
            try:
                used_host = self._upload_part_with_failover(
                    hosts, start_host, remote_path, uploadid, seq, data
                )
            except UploadError as exc:
                if any(f"errno={code}" in (exc.detail or "") for code in _STALE_STATE_ERRNOS):
                    _cleanup_state(state_path)
                raise

            with state_lock:
                if used_host > host_index:
                    host_index = used_host
                done_set.add(seq)
                uploaded += len(data)
                completed_parts += 1
                if state_path is not None and state_payload is not None:
                    state_payload["done"] = sorted(done_set)
                    _write_state(state_path, state_payload)
                if progress is not None:
                    progress(
                        UploadProgress(
                            filename=local_path.name,
                            uploaded_bytes=min(uploaded, size),
                            total_bytes=size,
                            part_index=completed_parts,
                            part_total=total_parts,
                        )
                    )

        with local_path.open("rb") as handle:
            if workers <= 1:
                for seq in pending:
                    upload_one(handle, seq)
                return

            with ThreadPoolExecutor(max_workers=workers) as pool:
                futures: dict[Future[None], int] = {
                    pool.submit(upload_one, handle, seq): seq for seq in pending
                }
                pending_futures = set(futures.keys())
                first_error: BaseException | None = None
                while pending_futures:
                    done_futures, pending_futures = wait(
                        pending_futures, return_when=FIRST_COMPLETED
                    )
                    for fut in done_futures:
                        exc = fut.exception()
                        if exc is not None and first_error is None:
                            first_error = exc
                    if first_error is not None:
                        for rem in pending_futures:
                            rem.cancel()
                        break
                if first_error is not None:
                    raise first_error

    def _resolve_hosts(self, remote_path: str, uploadid: str) -> list[str]:
        locate_many = getattr(self._transfer, "locate_uploads", None)
        if callable(locate_many):
            hosts = list(locate_many(remote_path, uploadid))
            if hosts:
                return hosts
        return [self._transfer.locate_upload(remote_path, uploadid)]

    def _upload_part_with_failover(
        self,
        hosts: list[str],
        host_index: int,
        remote_path: str,
        uploadid: str,
        seq: int,
        data: bytes,
    ) -> int:
        last_exc: Exception | None = None
        for idx in range(host_index, len(hosts)):
            try:
                self._transfer.upload_part(hosts[idx], remote_path, uploadid, seq, data)
                return idx
            except APIError as exc:
                raise self._translate(exc, partseq=seq) from exc
            except (NetworkError, HTTPError) as exc:
                if isinstance(exc, HTTPError) and not exc.retryable:
                    raise
                last_exc = exc
        assert last_exc is not None
        raise last_exc

    @staticmethod
    def _check_cancelled(is_cancelled: Callable[[], bool] | None) -> None:
        if is_cancelled is not None and is_cancelled():
            raise UploadCancelledError("上传任务已取消")

    def _try_single_upload(
        self,
        local_path: Path,
        remote_path: str,
        *,
        size: int,
        rtype: int,
        progress: ProgressCallback | None,
    ) -> UploadResult | None:
        """小文件单步上传; 仅在接口不支持/无权限时返回 None 以便回退分片路径."""
        ondup = _ondup_for_rtype(rtype)
        try:
            data = local_path.read_bytes()
        except OSError as exc:
            raise UploadError("读取本地文件失败", detail=str(exc)) from exc
        try:
            created = self._transfer.rapid_upload(PCS_BASE, remote_path, data, ondup=ondup)
        except APIError as exc:
            if exc.errno in _SINGLE_UPLOAD_UNSUPPORTED_ERRNOS:
                return None
            raise self._translate(exc) from exc
        except HTTPError as exc:
            if exc.status_code in (403, 404):
                return None
            raise

        if progress is not None:
            progress(
                UploadProgress(
                    filename=local_path.name,
                    uploaded_bytes=size,
                    total_bytes=size,
                    part_index=1,
                    part_total=1,
                )
            )
        return UploadResult(
            path=str(created.get("path") or remote_path),
            size=int(created.get("size") or size),
            fs_id=created.get("fs_id"),
            md5=created.get("md5"),
            part_count=1,
        )

    @staticmethod
    def _read_part(handle, seq: int, chunk_size: int, size: int) -> bytes:
        offset = seq * chunk_size
        handle.seek(offset)
        return handle.read(min(chunk_size, size - offset))

    @staticmethod
    def _translate(exc: APIError, *, partseq: int | None = None) -> UploadError:
        hint = _ERROR_HINTS.get(exc.errno or 0, "上传失败")
        detail = f"errno={exc.errno}"
        if partseq is not None:
            detail += f", partseq={partseq}"
        if exc.detail:
            detail += f", {exc.detail}"
        return UploadError(hint, detail=detail)
