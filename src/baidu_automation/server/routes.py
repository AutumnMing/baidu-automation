"""HTTP 端点定义."""

from __future__ import annotations

from dataclasses import asdict

from fastapi import APIRouter, Depends, Header, Query, Request, status

from baidu_automation.adapters.baidu.models import (
    FileEntry,
    ShareBrowseResult,
    ShareCreateResult,
    ShareRecordPage,
    ShareTransferResult,
    UserInfo,
)
from baidu_automation.core.exceptions import StorageError, TaskError
from baidu_automation.sdk import Baidu
from baidu_automation.server.auth import verify_token
from baidu_automation.server.deps import get_baidu, get_tasks, resolved_settings
from baidu_automation.server.executor import TransferRunner
from baidu_automation.server.models import (
    CopyRequest,
    DeleteRequest,
    DownloadDirCreated,
    DownloadDirRequest,
    MkdirRequest,
    MoveRequest,
    RenameRequest,
    ShareCancelRequest,
    ShareCreateRequest,
    ShareInspectRequest,
    ShareSaveRequest,
    TransferCreated,
    TransferRequest,
)
from baidu_automation.services.auth_service import AuthService
from baidu_automation.storage.profile_store import ProfileStore
from baidu_automation.tasks.manager import TaskManager
from baidu_automation.tasks.states import TaskStatus

router = APIRouter(dependencies=[Depends(verify_token)])


# --- 认证与用户


@router.get("/auth/status")
def auth_status(
    request: Request,
    account: str | None = Header(default=None, alias="X-BD-Account"),
) -> dict:
    settings = resolved_settings(request.app.state.settings, account)
    service = AuthService(settings)
    try:
        snapshot = service.status()
    finally:
        service.close()
    return {"account": settings.profile_name, **asdict(snapshot)}


@router.get("/accounts")
def list_accounts(request: Request) -> list[dict]:
    base = request.app.state.settings
    store = ProfileStore(base.user_config_dir)
    active = store.active()
    rows: list[dict] = []
    for meta in store.list():
        acc_settings = base.with_account(meta.alias)
        service = AuthService(acc_settings)
        token_info: dict[str, object]
        try:
            try:
                snapshot = service.status()
                token_info = {
                    "logged_in": snapshot.logged_in,
                    "expired": snapshot.expired,
                    "expires_in_seconds": snapshot.expires_in_seconds,
                }
            except StorageError as exc:
                token_info = {
                    "logged_in": False,
                    "expired": False,
                    "expires_in_seconds": 0,
                    "token_error": exc.message,
                }
        finally:
            service.close()
        rows.append(
            {
                "alias": meta.alias,
                "uk": meta.uk,
                "baidu_name": meta.baidu_name,
                "app_name": acc_settings.app_name or meta.app_name,
                "credential_source": acc_settings.credential_source,
                "active": meta.alias == active,
                **token_info,
            }
        )
    return rows


@router.get("/user/info", response_model=UserInfo)
def user_info(bd: Baidu = Depends(get_baidu)) -> UserInfo:
    return bd.user.info()


@router.get("/user/quota")
def user_quota(bd: Baidu = Depends(get_baidu)) -> dict:
    quota = bd.user.quota()
    return {**quota.model_dump(), "used_percent": round(quota.used_ratio * 100, 2)}


# --- 文件


@router.get("/files", response_model=list[FileEntry])
def list_files(
    path: str | None = None,
    recursive: bool = False,
    dirs_only: bool = False,
    depth: int | None = None,
    order: str = "time",
    desc: bool = True,
    limit: int = Query(100, ge=1, le=5000),
    bd: Baidu = Depends(get_baidu),
) -> list[FileEntry]:
    if recursive or depth is not None:
        result = bd.files.list_tree(
            path, dirs_only=dirs_only, max_depth=depth, order=order, desc=desc
        )
        return result.entries[:limit]
    return bd.files.list_dir(path, order=order, desc=desc, limit=limit).entries


@router.get("/files/search", response_model=list[FileEntry])
def search_files(
    q: str = Query(..., min_length=1, max_length=30),
    dir_path: str | None = None,
    recursion: bool = True,
    bd: Baidu = Depends(get_baidu),
) -> list[FileEntry]:
    return bd.files.search(q, dir_path=dir_path, recursion=recursion)


@router.get("/files/info", response_model=FileEntry)
def file_info(path: str, bd: Baidu = Depends(get_baidu)) -> FileEntry:
    return bd.files.info(path)


@router.post("/files/mkdir")
def mkdir(body: MkdirRequest, bd: Baidu = Depends(get_baidu)) -> dict:
    return bd.files.mkdir(body.path)


@router.post("/files/rename")
def rename(body: RenameRequest, bd: Baidu = Depends(get_baidu)) -> dict:
    return bd.files.rename(body.path, body.newname)


@router.post("/files/move")
def move(body: MoveRequest, bd: Baidu = Depends(get_baidu)) -> dict:
    return bd.files.move(body.path, body.dest, newname=body.newname)


@router.post("/files/copy")
def copy(body: CopyRequest, bd: Baidu = Depends(get_baidu)) -> dict:
    return bd.files.copy(body.path, body.dest, newname=body.newname)


@router.delete("/files")
def delete(body: DeleteRequest, bd: Baidu = Depends(get_baidu)) -> dict:
    return bd.files.delete(body.paths)


# --- 分享


@router.post("/shares", response_model=ShareCreateResult, response_model_by_alias=False)
def create_share(body: ShareCreateRequest, bd: Baidu = Depends(get_baidu)) -> ShareCreateResult:
    return bd.share.create(
        body.paths,
        fs_ids=body.fs_ids,
        period=body.period,
        pwd=body.pwd,
    )


@router.get("/shares", response_model=ShareRecordPage, response_model_by_alias=False)
def list_shares(
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=200),
    fetch_all: bool = False,
    bd: Baidu = Depends(get_baidu),
) -> ShareRecordPage:
    return bd.share.list_shares(page=page, limit=limit, fetch_all=fetch_all)


@router.delete("/shares")
def cancel_shares(body: ShareCancelRequest, bd: Baidu = Depends(get_baidu)) -> dict:
    return bd.share.cancel(body.share_ids)


@router.post("/shares/inspect", response_model=ShareBrowseResult, response_model_by_alias=False)
def inspect_share(
    body: ShareInspectRequest, bd: Baidu = Depends(get_baidu)
) -> ShareBrowseResult:
    return bd.share.inspect(
        body.link,
        pwd=body.pwd,
        dir_path=body.dir_path,
        page=body.page,
        limit=body.limit,
    )


@router.post("/shares/save", response_model=ShareTransferResult, response_model_by_alias=False)
def save_share(body: ShareSaveRequest, bd: Baidu = Depends(get_baidu)) -> ShareTransferResult:
    return bd.share.save(
        body.link,
        dest=body.dest,
        pwd=body.pwd,
        fs_ids=body.fs_ids,
        names=body.names,
    )


# --- 传输与任务


@router.post(
    "/transfers",
    response_model=TransferCreated,
    status_code=status.HTTP_202_ACCEPTED,
)
def create_transfer(
    request: Request,
    body: TransferRequest,
    account: str | None = Header(default=None, alias="X-BD-Account"),
) -> TransferCreated:
    runner: TransferRunner = request.app.state.runner
    task_id = runner.submit(request.app.state.settings, account, body)
    return TransferCreated(task_id=task_id)


@router.post(
    "/transfers/download-dir",
    response_model=DownloadDirCreated,
    status_code=status.HTTP_202_ACCEPTED,
)
def create_download_dir(
    request: Request,
    body: DownloadDirRequest,
    account: str | None = Header(default=None, alias="X-BD-Account"),
) -> DownloadDirCreated:
    runner: TransferRunner = request.app.state.runner
    return runner.submit_download_dir(request.app.state.settings, account, body)


@router.get("/tasks")
def list_tasks(
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(50, ge=1, le=1000),
    manager: TaskManager = Depends(get_tasks),
) -> list[dict]:
    wanted: TaskStatus | None = None
    if status_filter:
        try:
            wanted = TaskStatus(status_filter.upper())
        except ValueError as exc:
            raise TaskError("未知的任务状态", detail=status_filter) from exc
    return [task.to_dict() for task in manager.list_tasks(status=wanted, limit=limit)]


@router.get("/tasks/{task_id}")
def get_task(task_id: int, manager: TaskManager = Depends(get_tasks)) -> dict:
    return manager.get(task_id).to_dict()


@router.post("/tasks/{task_id}/cancel")
def cancel_task(task_id: int, manager: TaskManager = Depends(get_tasks)) -> dict:
    return manager.cancel(task_id).to_dict()
