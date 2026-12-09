"""HTTP 服务的请求与响应模型."""

from __future__ import annotations

from typing import Literal, Self

from pydantic import BaseModel, model_validator


class MkdirRequest(BaseModel):
    path: str


class RenameRequest(BaseModel):
    path: str
    newname: str


class MoveRequest(BaseModel):
    path: str
    dest: str
    newname: str | None = None


class CopyRequest(BaseModel):
    path: str
    dest: str
    newname: str | None = None


class DeleteRequest(BaseModel):
    paths: list[str]


class ShareCreateRequest(BaseModel):
    paths: list[str] | None = None
    fs_ids: list[int] | None = None
    period: int = 7
    pwd: str | None = None


class ShareCancelRequest(BaseModel):
    share_ids: list[int]


class ShareInspectRequest(BaseModel):
    link: str
    pwd: str | None = None
    dir_path: str | None = None
    page: int = 1
    limit: int = 100


class ShareSaveRequest(BaseModel):
    link: str
    dest: str | None = None
    pwd: str | None = None
    fs_ids: list[int] | None = None
    names: list[str] | None = None


class TransferRequest(BaseModel):
    """上传或下载任务.

    上传读取服务端本地路径, 下载写入本地目录; 服务默认只监听回环地址,
    因此调用方与服务应位于同一台机器.
    """

    type: Literal["upload", "download"]
    local_path: str | None = None
    remote_path: str | None = None
    remote_dir: str | None = None
    local_dir: str | None = None
    name: str | None = None
    overwrite: bool = False
    resume: bool = True

    @model_validator(mode="after")
    def validate_paths(self) -> Self:
        if self.type == "upload" and not self.local_path:
            raise ValueError("upload 需要 local_path")
        if self.type == "download" and not self.remote_path:
            raise ValueError("download 需要 remote_path")
        return self


class TransferCreated(BaseModel):
    task_id: int
    status: str = "PENDING"


class DownloadDirRequest(BaseModel):
    """目录批量下载请求."""

    remote_dir: str
    local_dir: str
    resume: bool = True
    concurrency: int | None = None


class DownloadDirCreated(BaseModel):
    total: int
    task_ids: list[int]


class ErrorDetail(BaseModel):
    code: str
    message: str
    detail: str | None = None
    errno: int | None = None
    request_id: str | None = None
    status_code: int | None = None


class ErrorResponse(BaseModel):
    ok: Literal[False] = False
    error: ErrorDetail
