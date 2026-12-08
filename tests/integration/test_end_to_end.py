"""端到端集成测试: 需要真实账号与已保存的令牌.

未配置凭据或未登录时自动跳过。运行方式:

    .venv/Scripts/python.exe -m pytest tests/integration -q -m integration
"""

from __future__ import annotations

import contextlib
import hashlib
import os
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from baidu_automation.adapters.baidu.client import BaiduClient
from baidu_automation.core.config import Settings
from baidu_automation.core.exceptions import AuthenticationError
from baidu_automation.services.auth_service import AuthService
from baidu_automation.services.download_service import DownloadService
from baidu_automation.services.upload_service import UploadService
from baidu_automation.storage.task_store import TaskStore
from baidu_automation.tasks.manager import TaskManager
from baidu_automation.tasks.states import TaskStatus, TaskType

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def client():
    settings = Settings()
    if not settings.is_configured:
        pytest.skip("未配置 BD_APP_KEY / BD_APP_SECRET")
    service = AuthService(settings)
    try:
        token = service.ensure_valid()
    except AuthenticationError:
        pytest.skip("尚未登录, 请先执行 bd auth login")
    finally:
        service.close()
    with BaiduClient(settings, access_token=token.access_token) as opened:
        yield opened


@pytest.fixture()
def remote_dir(client) -> Iterator[str]:
    settings = client.settings
    base = settings.app_dir or "/apps/baidu-automation-e2e"
    path = f"{base}/_e2e_{os.getpid()}_{int(time.time())}"
    yield path
    with contextlib.suppress(Exception):
        client.files.delete([path])


def _md5(path: Path) -> str:
    return hashlib.md5(path.read_bytes()).hexdigest()


def test_upload_then_download_roundtrip(client, remote_dir, tmp_path):
    source_root = tmp_path / "src"
    (source_root / "sub").mkdir(parents=True)
    (source_root / "a.bin").write_bytes(os.urandom(2048))
    (source_root / "sub" / "b.bin").write_bytes(os.urandom(4096))

    manager = TaskManager(TaskStore(tmp_path / "tasks.db"))
    uploader = UploadService(client)

    tasks = []
    for path in sorted(source_root.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(source_root)
        target = f"{remote_dir}/{relative.as_posix()}"
        task = manager.create(TaskType.UPLOAD, str(path), target, size=path.stat().st_size)
        manager.start(task)
        uploader.upload_file(str(path), remote_dir, name=relative.as_posix())
        manager.complete(task)
        tasks.append(task)

    assert all(manager.get(task.id or 0).status == TaskStatus.COMPLETED for task in tasks)

    out_root = tmp_path / "out"
    downloader = DownloadService(client)
    for path in sorted(source_root.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(source_root)
        result = downloader.download_file(
            f"{remote_dir}/{relative.as_posix()}", out_root, name=relative.as_posix()
        )
        assert result.size == path.stat().st_size
        assert _md5(result.local_path) == _md5(path)


def test_task_persistence_across_manager(client, remote_dir, tmp_path, monkeypatch):
    db_path = tmp_path / "tasks.db"
    first = TaskManager(TaskStore(db_path))
    task = first.create(TaskType.DOWNLOAD, "/apps/x.bin", str(tmp_path / "x.bin"))
    first.start(task)

    # 模拟进程重启: 原持有进程已退出, 新管理器把 RUNNING 标为 PAUSED
    monkeypatch.setattr("baidu_automation.tasks.manager.pid_alive", lambda pid: False)
    second = TaskManager(TaskStore(db_path))
    recovered = second.recover()

    assert [item.id for item in recovered] == [task.id]
    assert second.get(task.id or 0).status == TaskStatus.PAUSED
