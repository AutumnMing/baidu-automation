"""HTTP 服务测试: 鉴权、端点、错误映射与任务创建."""

from __future__ import annotations

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient  # noqa: E402
from pydantic import SecretStr  # noqa: E402

from baidu_automation.adapters.baidu.models import FileEntry, Quota, UserInfo  # noqa: E402
from baidu_automation.core.config import Settings  # noqa: E402
from baidu_automation.core.exceptions import TaskError  # noqa: E402
from baidu_automation.server import create_app  # noqa: E402
from baidu_automation.services.file_service import ListResult  # noqa: E402
from baidu_automation.storage.task_store import TaskStore  # noqa: E402
from baidu_automation.tasks.manager import TaskManager  # noqa: E402
from baidu_automation.tasks.states import TaskType  # noqa: E402

TOKEN = "0123456789abcdef"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


class FakeFiles:
    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.last_path: str | None = None

    def list_dir(self, path=None, **kwargs):
        self.last_path = path
        if self.fail:
            raise TaskError("目录不可访问", detail=str(path))
        return ListResult([_entry("/apps/demo/a.txt")])

    def list_tree(self, path=None, **kwargs):
        return ListResult([_entry("/apps/demo/sub/b.txt")])

    def search(self, key, dir_path=None, recursion=True):
        return [_entry(f"/apps/demo/{key}.txt")]

    def info(self, path):
        return _entry(path)

    def mkdir(self, path):
        return {"path": path}

    def rename(self, path, newname):
        return {"path": path, "newname": newname}

    def move(self, path, dest, newname=None):
        return {"path": path, "dest": dest, "newname": newname}

    def copy(self, path, dest, newname=None):
        return {"path": path, "dest": dest, "newname": newname}

    def delete(self, paths):
        return {"info": [{"path": path} for path in paths]}


class FakeUser:
    def info(self) -> UserInfo:
        return UserInfo(uk=42, baidu_name="tester")

    def quota(self) -> Quota:
        return Quota(total=100, used=25, free=75)


class FakeBaidu:
    def __init__(self, *, fail: bool = False) -> None:
        self.files = FakeFiles(fail=fail)
        self.user = FakeUser()
        self.tasks = None
        self.batches = None
        self.closed = False

    def close(self) -> None:
        self.closed = True


class FakeRunner:
    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def submit(self, settings, account, job) -> int:
        self.calls.append((account, job.type, job.local_path, job.remote_path))
        return 42

    def submit_download_dir(self, settings, account, job):
        from baidu_automation.server.models import DownloadDirCreated

        self.calls.append((account, "download_dir", job.remote_dir, job.local_dir))
        return DownloadDirCreated(total=2, task_ids=[11, 12])


def _entry(path: str) -> FileEntry:
    return FileEntry(fs_id=1, path=path, server_filename=path.rsplit("/", 1)[-1], size=10)


def _app(tmp_path, **kwargs):
    settings = Settings(server_token=SecretStr(TOKEN), user_config_dir=tmp_path)
    app = create_app(settings, **kwargs)
    return app, settings


def test_health_does_not_require_token(tmp_path):
    app, _ = _app(tmp_path)

    response = TestClient(app).get("/health")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_missing_token_is_401_with_error_body(tmp_path):
    app, _ = _app(tmp_path)

    response = TestClient(app).get("/auth/status")

    assert response.status_code == 401
    payload = response.json()
    assert payload["ok"] is False
    assert payload["error"]["code"] == "HTTP"


def test_wrong_token_is_401(tmp_path):
    app, _ = _app(tmp_path)

    response = TestClient(app).get("/auth/status", headers={"Authorization": "Bearer wrong"})

    assert response.status_code == 401


def test_list_files_passes_account_header(tmp_path):
    seen: list[str | None] = []

    def factory(account):
        seen.append(account)
        return FakeBaidu()

    app, _ = _app(tmp_path, baidu_factory=factory)
    client = TestClient(app)

    response = client.get(
        "/files",
        params={"path": "/apps/demo"},
        headers={**AUTH, "X-BD-Account": "work"},
    )

    assert response.status_code == 200
    assert response.json()[0]["path"] == "/apps/demo/a.txt"
    assert seen == ["work"]


def test_domain_error_maps_to_http_status(tmp_path):
    app, _ = _app(tmp_path, baidu_factory=lambda account: FakeBaidu(fail=True))
    response = TestClient(app).get("/files", params={"path": "/apps/demo"}, headers=AUTH)

    assert response.status_code == 404
    payload = response.json()
    assert payload["ok"] is False
    assert payload["error"]["code"] == "TASK"
    assert payload["error"]["detail"] == "/apps/demo"


def test_user_endpoints(tmp_path):
    app, _ = _app(tmp_path, baidu_factory=lambda account: FakeBaidu())
    client = TestClient(app)

    assert client.get("/user/info", headers=AUTH).json()["uk"] == 42
    quota = client.get("/user/quota", headers=AUTH).json()
    assert quota["used_percent"] == 25.0


def test_create_transfer_returns_task_id(tmp_path):
    runner = FakeRunner()
    app, _ = _app(tmp_path, baidu_factory=lambda account: FakeBaidu(), runner=runner)
    response = TestClient(app).post(
        "/transfers",
        json={"type": "upload", "local_path": "D:/data/a.zip"},
        headers={**AUTH, "X-BD-Account": "work"},
    )

    assert response.status_code == 202
    assert response.json() == {"task_id": 42, "status": "PENDING"}
    assert runner.calls == [("work", "upload", "D:/data/a.zip", None)]


def test_create_transfer_validates_paths(tmp_path):
    app, _ = _app(tmp_path, baidu_factory=lambda account: FakeBaidu(), runner=FakeRunner())
    response = TestClient(app).post("/transfers", json={"type": "upload"}, headers=AUTH)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION"


def test_create_download_dir_endpoint(tmp_path):
    runner = FakeRunner()
    app, _ = _app(tmp_path, baidu_factory=lambda account: FakeBaidu(), runner=runner)
    response = TestClient(app).post(
        "/transfers/download-dir",
        json={"remote_dir": "/apps/demo", "local_dir": "D:/out"},
        headers={**AUTH, "X-BD-Account": "work"},
    )

    assert response.status_code == 202
    assert response.json() == {"total": 2, "task_ids": [11, 12]}
    assert runner.calls == [("work", "download_dir", "/apps/demo", "D:/out")]


def test_tasks_endpoints_read_task_store(tmp_path):
    app, settings = _app(tmp_path)
    manager = TaskManager(TaskStore.default(settings))
    task = manager.create(TaskType.UPLOAD, "D:/a.txt", "/apps/demo/a.txt", size=10)

    client = TestClient(app)
    listed = client.get("/tasks", headers=AUTH)
    shown = client.get(f"/tasks/{task.id}", headers=AUTH)
    missing = client.get("/tasks/999", headers=AUTH)

    assert listed.status_code == 200
    assert listed.json()[0]["id"] == task.id
    assert shown.json()["source"] == "D:/a.txt"
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "TASK"


def test_auth_status_with_token(tmp_path):
    app, _ = _app(tmp_path)

    response = TestClient(app).get("/auth/status", headers=AUTH)

    assert response.status_code == 200
    payload = response.json()
    assert payload["account"] == "default"
    assert payload["logged_in"] is False


def test_auth_status_respects_account_header(tmp_path):
    import time

    from baidu_automation.storage.token_store import TokenData, TokenStore

    app, settings = _app(tmp_path)
    TokenStore.default(settings.with_account("work")).save(
        TokenData(access_token="a", refresh_token="r", expires_at=int(time.time()) + 3600)
    )

    client = TestClient(app)
    default_resp = client.get("/auth/status", headers=AUTH)
    work_resp = client.get("/auth/status", headers={**AUTH, "X-BD-Account": "work"})

    assert default_resp.status_code == 200
    assert default_resp.json()["account"] == "default"
    assert default_resp.json()["logged_in"] is False

    assert work_resp.status_code == 200
    assert work_resp.json()["account"] == "work"
    assert work_resp.json()["logged_in"] is True


def test_accounts_endpoint_lists_profiles(tmp_path):
    import time

    from baidu_automation.storage.credential_store import AppCredentials, CredentialStore
    from baidu_automation.storage.profile_store import ProfileStore
    from baidu_automation.storage.token_store import TokenData, TokenStore

    app, settings = _app(tmp_path)
    store = ProfileStore(tmp_path)
    store.bind("work", uk=1001, baidu_name="工作号")
    store.bind("personal", uk=1002, baidu_name="个人号")
    store.set_active("work")
    TokenStore.default(settings.with_account("work")).save(
        TokenData(access_token="a", refresh_token="r", expires_at=int(time.time()) + 7200)
    )
    CredentialStore.for_profile(store.profile_dir("work")).save(
        AppCredentials(app_key="ak1", app_secret="sk1", app_name="work_app", app_id="id1")
    )

    response = TestClient(app).get("/accounts", headers=AUTH)

    assert response.status_code == 200
    rows = response.json()
    assert [row["alias"] for row in rows] == ["personal", "work"]
    work = next(row for row in rows if row["alias"] == "work")
    personal = next(row for row in rows if row["alias"] == "personal")
    assert work["active"] is True
    assert work["logged_in"] is True
    assert work["app_name"] == "work_app"
    assert work["credential_source"] == "profile"
    assert personal["active"] is False
    assert personal["logged_in"] is False
    assert personal["credential_source"] == "none"


def test_file_query_and_management_endpoints(tmp_path):
    app, _ = _app(tmp_path, baidu_factory=lambda account: FakeBaidu())
    client = TestClient(app)

    assert (
        client.get("/files/search", params={"q": "abc"}, headers=AUTH).json()[0]["server_filename"]
        == "abc.txt"
    )
    assert (
        client.get("/files/info", params={"path": "/apps/demo/a.txt"}, headers=AUTH).json()["path"]
        == "/apps/demo/a.txt"
    )
    assert (
        client.post("/files/mkdir", json={"path": "/apps/demo/x"}, headers=AUTH).json()["path"]
        == "/apps/demo/x"
    )
    assert (
        client.post(
            "/files/rename", json={"path": "/apps/demo/a", "newname": "b"}, headers=AUTH
        ).json()["newname"]
        == "b"
    )
    assert (
        client.post(
            "/files/move", json={"path": "/apps/demo/a", "dest": "/apps/demo/sub"}, headers=AUTH
        ).json()["dest"]
        == "/apps/demo/sub"
    )
    assert (
        client.post(
            "/files/copy", json={"path": "/apps/demo/a", "dest": "/apps/demo/sub"}, headers=AUTH
        ).json()["dest"]
        == "/apps/demo/sub"
    )
    assert (
        client.request("DELETE", "/files", json={"paths": ["/apps/demo/a"]}, headers=AUTH).json()[
            "info"
        ][0]["path"]
        == "/apps/demo/a"
    )


def test_task_status_filter_and_cancel(tmp_path):
    app, settings = _app(tmp_path)
    manager = TaskManager(TaskStore.default(settings))
    task = manager.create(TaskType.UPLOAD, "D:/a.txt", "/apps/demo/a.txt", size=10)

    client = TestClient(app)
    listed = client.get("/tasks", params={"status": "pending"}, headers=AUTH)
    bad = client.get("/tasks", params={"status": "bogus"}, headers=AUTH)
    cancelled = client.post(f"/tasks/{task.id}/cancel", headers=AUTH)

    assert [item["id"] for item in listed.json()] == [task.id]
    assert bad.status_code == 404
    assert cancelled.json()["status"] == "CANCELLED"


def test_openapi_is_exposed(tmp_path):
    app, _ = _app(tmp_path)

    response = TestClient(app).get("/openapi.json")

    assert response.status_code == 200
    assert "/transfers" in response.json()["paths"]
