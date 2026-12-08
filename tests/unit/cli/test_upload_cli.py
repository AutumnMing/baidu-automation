"""upload 命令组测试."""

from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from baidu_automation.adapters.baidu.upload import UploadResult
from baidu_automation.cli.app import app
from baidu_automation.core.exceptions import UploadError
from baidu_automation.storage.task_store import TaskStore
from baidu_automation.tasks.manager import TaskManager

runner = CliRunner()


class FakeService:
    def __init__(self, *, fail_on: set[str] | None = None, skip_on: set[str] | None = None) -> None:
        self.calls: list[tuple] = []
        self.fail_on = fail_on or set()
        self.skip_on = skip_on or set()

    def target_path(self, local, remote_dir=None, name=None):
        return f"{remote_dir or '/apps/demo'}/{name or Path(local).name}"

    def upload_file(
        self,
        local,
        remote_dir=None,
        *,
        name=None,
        overwrite=False,
        skip_existing=False,
        progress=None,
        is_cancelled=None,
        resume=True,
        chunk_concurrency=None,
    ):
        self.calls.append((str(local), remote_dir, name, overwrite, skip_existing, resume))
        if str(local) in self.fail_on:
            raise UploadError("网盘容量不足", detail="errno=-10")
        if skip_existing and str(local) in self.skip_on:
            return UploadResult(
                path=f"{remote_dir}/x", size=10, part_count=0, fs_id=7, skipped=True
            )
        return UploadResult(path=f"{remote_dir}/x", size=10, part_count=1, fs_id=7)


class FakeClient:
    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False


def _patch(monkeypatch, service: FakeService, tmp_path) -> None:
    monkeypatch.setattr("baidu_automation.cli.upload.build_client", lambda settings: FakeClient())
    monkeypatch.setattr("baidu_automation.cli.upload.UploadService", lambda client: service)
    manager = TaskManager(TaskStore(tmp_path / "tasks.db"))
    monkeypatch.setattr(
        "baidu_automation.cli.upload.build_tasks", lambda settings, **kwargs: manager
    )


def test_upload_file_prints_result(monkeypatch, tmp_path):
    service = FakeService()
    _patch(monkeypatch, service, tmp_path)
    local = tmp_path / "a.txt"
    local.write_bytes(b"data")

    result = runner.invoke(app, ["upload", "file", str(local), "--remote", "/apps/demo"])

    assert result.exit_code == 0
    assert "上传完成" in result.output
    assert service.calls[0][1] == "/apps/demo"


def test_upload_file_passes_overwrite(monkeypatch, tmp_path):
    service = FakeService()
    _patch(monkeypatch, service, tmp_path)
    local = tmp_path / "a.txt"
    local.write_bytes(b"data")

    runner.invoke(app, ["upload", "file", str(local), "--overwrite"])

    assert service.calls[0][3] is True


def test_upload_dir_reports_failures(monkeypatch, tmp_path):
    root = tmp_path / "src"
    (root / "sub").mkdir(parents=True)
    ok_file = root / "ok.txt"
    bad_file = root / "bad.txt"
    ok_file.write_bytes(b"1")
    bad_file.write_bytes(b"2")

    service = FakeService(fail_on={str(bad_file)})
    _patch(monkeypatch, service, tmp_path)
    monkeypatch.setenv("BD_APP_NAME", "autobp")

    result = runner.invoke(app, ["upload", "dir", str(root)])

    assert result.exit_code == 1
    assert "成功 1" in result.output
    assert "失败 1" in result.output
    # 子目录应拼接到远端路径
    assert any(call[1] == "/apps/autobp/sub" or call[1] == "/apps/autobp" for call in service.calls)


def test_upload_file_skip_existing_and_no_resume(monkeypatch, tmp_path):
    local = tmp_path / "a.txt"
    local.write_bytes(b"data")
    service = FakeService(skip_on={str(local)})
    _patch(monkeypatch, service, tmp_path)

    result = runner.invoke(
        app,
        ["upload", "file", str(local), "--remote", "/apps/demo", "--skip-existing", "--no-resume"],
    )

    assert result.exit_code == 0
    assert "已跳过" in result.output
    assert service.calls[0][4] is True
    assert service.calls[0][5] is False


def test_upload_dir_reports_skipped(monkeypatch, tmp_path):
    root = tmp_path / "src"
    root.mkdir()
    a = root / "a.txt"
    b = root / "b.txt"
    a.write_bytes(b"1")
    b.write_bytes(b"2")

    service = FakeService(skip_on={str(a)})
    _patch(monkeypatch, service, tmp_path)
    monkeypatch.setenv("BD_APP_NAME", "autobp")

    result = runner.invoke(app, ["upload", "dir", str(root), "--skip-existing"])

    assert result.exit_code == 0
    assert "成功 1, 跳过 1, 失败 0" in result.output


def test_upload_dir_requires_directory(monkeypatch, tmp_path):
    _patch(monkeypatch, FakeService(), tmp_path)
    with open(tmp_path / "file.txt", "w", encoding="utf-8") as handle:
        handle.write("x")
    result = runner.invoke(app, ["upload", "dir", str(tmp_path / "file.txt")])
    assert result.exit_code != 0
