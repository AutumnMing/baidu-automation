"""运行时装配: 客户端、任务管理器与并发执行.

CLI 与 SDK 共用这一层, 避免两套装配逻辑漂移.
这里只负责"拿到可用的对象", 不承载业务编排.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor, as_completed

from baidu_automation.adapters.baidu.client import BaiduClient
from baidu_automation.core.config import Settings
from baidu_automation.core.exceptions import AuthenticationError, BaiduAutomationError
from baidu_automation.services.auth_service import AuthService
from baidu_automation.services.path_permission import enforce_path_permission
from baidu_automation.services.user_service import UserService
from baidu_automation.storage.profile_store import ProfileStore
from baidu_automation.storage.task_store import TaskStore
from baidu_automation.tasks.manager import TaskManager

# 本进程内已通过身份校验的 (配置目录, uk), 避免每条命令重复查询
_VERIFIED_ACCOUNTS: set[tuple[str, int]] = set()


def build_tasks(settings: Settings, *, recover: bool = False) -> TaskManager:
    """构建任务管理器.

    `recover=True` 会把上次进程中断的 RUNNING 任务标为 PAUSED;
    只读命令不要开启, 否则会把别的进程正在跑的任务误判为中断.
    """
    manager = TaskManager(TaskStore.default(settings))
    if recover:
        manager.recover()
    return manager


def run_batch[T, R](
    items: Iterable[T],
    worker: Callable[[T], R],
    *,
    max_workers: int,
) -> list[tuple[T, Exception | None]]:
    """并发执行, 返回 (item, 异常或 None); 单个失败不影响其他项."""
    results: list[tuple[T, Exception | None]] = []
    with ThreadPoolExecutor(max_workers=max(1, max_workers)) as pool:
        futures = {pool.submit(worker, item): item for item in items}
        for future in as_completed(futures):
            item = futures[future]
            try:
                future.result()
            except Exception as exc:  # noqa: BLE001 - 需要收集每个任务的失败原因
                results.append((item, exc))
            else:
                results.append((item, None))
    return results


def build_client(settings: Settings, *, verify: bool | None = None) -> BaiduClient:
    """用本地已保存的令牌构建客户端, 临近过期会先刷新.

    `verify` 为 None 时沿用 `settings.verify_account`;
    显式传入可让 SDK 调用方跳过账户一致性校验.
    """
    service = AuthService(settings)
    try:
        token = service.ensure_valid()
    finally:
        service.close()

    client = BaiduClient(settings, access_token=token.access_token)
    should_verify = settings.verify_account if verify is None else verify
    if should_verify:
        try:
            _verify_account(client, settings)
        except BaiduAutomationError:
            client.close()
            raise
    # allow_arbitrary_path=True 只是声明, 无真实权限时在此降级为 False
    enforce_path_permission(client, settings)
    return client


def _verify_account(client: BaiduClient, settings: Settings) -> None:
    """校验当前令牌与账户档绑定的百度账号是否一致."""
    meta = ProfileStore(settings.user_config_dir).load(settings.profile_name)
    if meta is None or not meta.is_bound:
        return
    cache_key = (str(settings.profile_dir), meta.uk)
    if cache_key in _VERIFIED_ACCOUNTS:
        return
    uk = UserService(client).info().uk
    if uk != meta.uk:
        raise AuthenticationError(
            "令牌与账户档绑定的账号不一致",
            detail=(
                f"账户 {settings.profile_name} 绑定 uk={meta.uk}, 当前令牌 uk={uk}; "
                "请重新登录该账户, 或改用正确的 --account"
            ),
        )
    _VERIFIED_ACCOUNTS.add(cache_key)
