"""上传协议执行: 分片切分、MD5 计算、分片上传与合并提交.

协议要点(见 docs/Baidu-api-reference.md 第 6 节):
- 先按分片大小计算每片 MD5, 用 block_list 预上传拿到 uploadid;
- 上传域名必须由 locateupload 下发;
- 只上传预上传响应 block_list 指定的分片;
- 最后用同一份 block_list 创建文件。
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path

from baidu_automation.adapters.baidu.progress import ProgressCallback, UploadProgress
from baidu_automation.api.transfer import TransferAPI
from baidu_automation.core.exceptions import APIError, UploadError

DEFAULT_CHUNK_SIZE = 4 * 1024 * 1024
MAX_PARTS = 1024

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

    def __init__(self, transfer: TransferAPI) -> None:
        self._transfer = transfer

    def upload_file(
        self,
        local_path: Path,
        remote_path: str,
        *,
        chunk_size: int = DEFAULT_CHUNK_SIZE,
        rtype: int = 1,
        progress: ProgressCallback | None = None,
    ) -> UploadResult:
        """上传单个文件.

        `rtype`: 1 冲突时重命名, 3 覆盖同名文件.
        """
        if chunk_size <= 0:
            raise UploadError("分片大小非法", detail=str(chunk_size))

        try:
            size = local_path.stat().st_size
        except OSError as exc:
            raise UploadError("读取本地文件失败", detail=str(exc)) from exc
        if size <= 0:
            raise UploadError("不支持上传空文件", detail=str(local_path))

        block_list = compute_block_md5(local_path, chunk_size)
        part_count = len(block_list)
        if part_count > MAX_PARTS:
            raise UploadError(
                f"分片数 {part_count} 超过上限 {MAX_PARTS}",
                detail="请增大分片大小或改用更小的文件",
            )

        try:
            pre = self._transfer.precreate(remote_path, size, block_list, rtype=rtype)
        except APIError as exc:
            raise self._translate(exc) from exc

        uploadid = pre.get("uploadid")
        if not uploadid:
            raise UploadError("预上传未返回 uploadid", detail=str(pre)[:200])
        uploadid = str(uploadid)

        needed = pre.get("block_list")
        if not isinstance(needed, list) or not needed:
            needed = list(range(part_count))

        host = self._transfer.locate_upload(remote_path, uploadid)

        uploaded = 0
        with local_path.open("rb") as handle:
            for index, partseq in enumerate(needed):
                seq = int(partseq)
                data = self._read_part(handle, seq, chunk_size, size)
                try:
                    self._transfer.upload_part(host, remote_path, uploadid, seq, data)
                except APIError as exc:
                    raise self._translate(exc, partseq=seq) from exc
                uploaded += len(data)
                if progress is not None:
                    progress(
                        UploadProgress(
                            filename=local_path.name,
                            uploaded_bytes=uploaded,
                            total_bytes=size,
                            part_index=index + 1,
                            part_total=len(needed),
                        )
                    )

        try:
            created = self._transfer.create_file(
                remote_path, size, block_list, uploadid, rtype=rtype
            )
        except APIError as exc:
            raise self._translate(exc) from exc

        return UploadResult(
            path=str(created.get("path") or remote_path),
            size=int(created.get("size") or size),
            fs_id=created.get("fs_id"),
            md5=created.get("md5"),
            part_count=part_count,
            block_list=block_list,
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
