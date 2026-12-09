"""MCP Server: 把常用能力暴露给 AI Agent.

需要安装 `[mcp]` extra, 主包不依赖 MCP SDK.
工具只是 `Baidu` 门面的薄封装, 不重复业务逻辑.
"""

from __future__ import annotations

from dataclasses import asdict

from mcp.server.mcpserver import MCPServer

from baidu_automation import __version__
from baidu_automation.core.config import Settings, get_settings, resolve_account
from baidu_automation.core.exceptions import TaskError
from baidu_automation.sdk import Baidu
from baidu_automation.services.auth_service import AuthService
from baidu_automation.tasks.states import TaskStatus

_DEFAULT_ACCOUNT: str | None = None

server = MCPServer(
    name="baidu-automation",
    version=__version__,
    instructions=(
        "百度网盘自动化工具. 路径使用网盘绝对路径, 默认锚定应用目录 /apps/{app_name}. "
        "删除等破坏性操作必须显式传 confirm=true; 覆盖上传需要显式传 overwrite=true."
    ),
)


def _settings(account: str | None) -> Settings:
    base = get_settings()
    return base.with_account(resolve_account(account or _DEFAULT_ACCOUNT, base))


def _open(account: str | None) -> Baidu:
    return Baidu.from_settings(_settings(account))


def run(account: str | None = None) -> None:
    """以 stdio 传输启动 MCP 服务."""
    global _DEFAULT_ACCOUNT
    _DEFAULT_ACCOUNT = account
    server.run(transport="stdio")


# --- 文件查询


@server.tool()
def list_files(
    path: str = "",
    recursive: bool = False,
    dirs_only: bool = False,
    depth: int = 0,
    limit: int = 100,
    account: str = "",
) -> list[dict]:
    """列出网盘目录.

    path 为空时使用应用目录; recursive 为 true 时递归展开.
    depth 为 0 表示不限层级, 直接子项为 1.
    """
    with _open(account or None) as bd:
        if recursive or depth > 0:
            result = bd.files.list_tree(
                path or None,
                dirs_only=dirs_only,
                max_depth=depth or None,
            )
        else:
            result = bd.files.list_dir(path or None, limit=limit)
    return [entry.model_dump() for entry in result.entries[:limit]]


@server.tool()
def search_files(
    query: str,
    dir_path: str = "",
    recursion: bool = True,
    account: str = "",
) -> list[dict]:
    """按关键词搜索文件, 关键词最长 30 个字符."""
    with _open(account or None) as bd:
        entries = bd.files.search(
            query,
            dir_path=dir_path or None,
            recursion=recursion,
        )
    return [entry.model_dump() for entry in entries]


@server.tool()
def file_info(path: str, account: str = "") -> dict:
    """查看文件或目录的详情(大小、云端 MD5、分片 MD5)."""
    with _open(account or None) as bd:
        return bd.files.info(path).model_dump()


# --- 文件管理


@server.tool()
def mkdir(path: str, account: str = "") -> dict:
    """创建目录."""
    with _open(account or None) as bd:
        return bd.files.mkdir(path)


@server.tool()
def rename(path: str, newname: str, account: str = "") -> dict:
    """重命名文件或目录, newname 不含目录."""
    with _open(account or None) as bd:
        return bd.files.rename(path, newname)


@server.tool()
def move(path: str, dest: str, newname: str = "", account: str = "") -> dict:
    """移动文件或目录到 dest, 可选同时重命名."""
    with _open(account or None) as bd:
        return bd.files.move(path, dest, newname=newname or None)


@server.tool()
def copy(path: str, dest: str, newname: str = "", account: str = "") -> dict:
    """复制文件或目录到 dest, 可选同时重命名."""
    with _open(account or None) as bd:
        return bd.files.copy(path, dest, newname=newname or None)


@server.tool()
def delete_files(paths: list[str], confirm: bool = False, account: str = "") -> dict:
    """删除文件或目录(进入回收站).

    破坏性操作: 必须显式传 confirm=true, 否则拒绝执行.
    """
    if not confirm:
        raise ValueError("删除操作需要显式传 confirm=true")
    with _open(account or None) as bd:
        return bd.files.delete(paths)


# --- 分享


@server.tool()
def create_share(
    paths: list[str] | None = None,
    fs_ids: list[int] | None = None,
    period: int = 7,
    pwd: str = "",
    account: str = "",
) -> dict:
    """创建私密分享链接(默认 7 天有效, 未传 pwd 时自动生成 4 位提取码)."""
    with _open(account or None) as bd:
        return bd.share.create(
            paths,
            fs_ids=fs_ids,
            period=period,
            pwd=pwd or None,
        ).model_dump()


@server.tool()
def list_shares(
    page: int = 1,
    limit: int = 20,
    fetch_all: bool = False,
    account: str = "",
) -> dict:
    """查询我的分享列表."""
    with _open(account or None) as bd:
        return bd.share.list_shares(page=page, limit=limit, fetch_all=fetch_all).model_dump()


@server.tool()
def cancel_share(
    share_ids: list[int],
    confirm: bool = False,
    account: str = "",
) -> dict:
    """取消一个或多个分享链接.

    破坏性操作: 必须显式传 confirm=true, 否则拒绝执行.
    """
    if not confirm:
        raise ValueError("取消分享需要显式传 confirm=true")
    with _open(account or None) as bd:
        return bd.share.cancel(share_ids)


@server.tool()
def inspect_share(
    link: str,
    pwd: str = "",
    dir_path: str = "",
    page: int = 1,
    limit: int = 100,
    account: str = "",
) -> dict:
    """解析分享链接(支持完整文案/URL/短码)并浏览其中的文件列表."""
    with _open(account or None) as bd:
        return bd.share.inspect(
            link,
            pwd=pwd or None,
            dir_path=dir_path or None,
            page=page,
            limit=limit,
        ).model_dump()


@server.tool()
def save_share(
    link: str,
    dest: str = "",
    pwd: str = "",
    fs_ids: list[int] | None = None,
    names: list[str] | None = None,
    account: str = "",
) -> dict:
    """将分享链接中的文件转存到个人网盘(dest 缺省读取 share_save_dir 配置)."""
    with _open(account or None) as bd:
        return bd.share.save(
            link,
            dest=dest or None,
            pwd=pwd or None,
            fs_ids=fs_ids,
            names=names,
        ).model_dump()


# --- 传输


@server.tool()
def upload_file(
    local_path: str,
    remote_dir: str = "",
    name: str = "",
    overwrite: bool = False,
    account: str = "",
) -> dict:
    """上传本地文件并记录任务.

    overwrite 为 true 时会覆盖同名远端文件, 属于破坏性操作.
    """
    with _open(account or None) as bd:
        item = bd.batches.upload_file(
            local_path,
            remote_dir or None,
            name=name or None,
            overwrite=overwrite,
        )
    return {
        "task": item.task.to_dict(),
        "path": item.target,
        "size": item.task.size,
    }


@server.tool()
def download_file(
    remote_path: str,
    local_dir: str = "",
    name: str = "",
    resume: bool = True,
    account: str = "",
) -> dict:
    """下载远端文件到本地并记录任务."""
    with _open(account or None) as bd:
        item = bd.batches.download_file(
            remote_path,
            local_dir or None,
            name=name or None,
            resume=resume,
        )
    return {
        "task": item.task.to_dict(),
        "local_path": item.target,
        "skipped": item.skipped,
    }


@server.tool()
def download_dir(
    remote_dir: str,
    local_dir: str,
    resume: bool = True,
    concurrency: int = 0,
    account: str = "",
) -> dict:
    """递归下载远端目录到本地目录, 保留目录结构并记录任务."""
    with _open(account or None) as bd:
        outcome = bd.batches.download_dir(
            remote_dir,
            local_dir,
            resume=resume,
            concurrency=concurrency or None,
        )
    failures = outcome.failures
    return {
        "total": outcome.total,
        "succeeded": outcome.succeeded,
        "skipped": outcome.skipped,
        "failed": len(failures),
        "failures": [{"path": item.source, "error": item.error} for item in failures],
    }


# --- 任务与认证


@server.tool()
def list_tasks(
    status: str = "",
    limit: int = 20,
    account: str = "",
) -> list[dict]:
    """列出任务, status 可取 PENDING / RUNNING / PAUSED / COMPLETED / FAILED / CANCELLED."""
    wanted: TaskStatus | None = None
    if status:
        try:
            wanted = TaskStatus(status.upper())
        except ValueError as exc:
            valid = ", ".join(item.value for item in TaskStatus)
            raise TaskError("未知的任务状态", detail=f"可选: {valid}") from exc
    with _open(account or None) as bd:
        return [task.to_dict() for task in bd.tasks.list_tasks(status=wanted, limit=limit)]


@server.tool()
def get_task(task_id: int, account: str = "") -> dict:
    """查看单个任务."""
    with _open(account or None) as bd:
        return bd.tasks.get(task_id).to_dict()


@server.tool()
def cancel_task(task_id: int, account: str = "") -> dict:
    """取消任务; 运行中的批量任务会在下一个文件前停止."""
    with _open(account or None) as bd:
        return bd.tasks.cancel(task_id).to_dict()


@server.tool()
def auth_status(account: str = "") -> dict:
    """查看本地登录状态."""
    service = AuthService(_settings(account or None))
    try:
        return asdict(service.status())
    finally:
        service.close()
