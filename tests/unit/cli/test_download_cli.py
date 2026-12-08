"""download 命令组测试."""

from __future__ import annotations

from pathlib import Path, PurePosixPath

from typer.testing import CliRunner

from baidu_automation.adapters.baidu.download import DownloadResult
from baidu_automation.adapters.baidu.models import FileEntry
from baidu_automation.cli.app import app
from baidu_automation.storage.task_store import TaskStore
from baidu_automation.tasks.manager import TaskManager

runner = CliRunner()


class FakeService:
    def __init__(
        self,
        results: list[DownloadResult] | None = None,
        entries: list | None = None,
    ) -> None:
        self.calls: list[tuple] = []
        self.results = results or []
        self.entries = entries or []

    def local_path(self, remote, local_dir=None, name=None):
        return Path(local_dir or ".") / (name or PurePosixPath(remote).name)

    def download_file(
        self, remote, local=None, *, name=None, resume=True, progress=None, is_cancelled=None
    ):
        self.calls.append((remote, local, name, resume))
        return DownloadResult(
            path=remote, local_path=Path(local or ".") / (name or "a.bin"), size=1024
        )

    def list_files(self, remote_dir):
        return self.entries


class FakeFileService:
    entries: list = []

    def __init__(self, client) -> None:
        pass

    def list_files(self, remote_dir):
        return FakeFileService.entries


class FakeClient:
    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False


def _patch(monkeypatch, service: FakeService, tmp_path) -> None:
    monkeypatch.setattr("baidu_automation.cli.download.build_client", lambda settings: FakeClient())
    monkeypatch.setattr("baidu_automation.cli.download.DownloadService", lambda client: service)
    manager = TaskManager(TaskStore(tmp_path / "tasks.db"))
    monkeypatch.setattr(
        "baidu_automation.cli.download.build_tasks", lambda settings, **kwargs: manager
    )
    monkeypatch.setattr("baidu_automation.cli.download.FileService", FakeFileService)


def test_download_file_prints_result(monkeypatch, tmp_path):
    service = FakeService()
    _patch(monkeypatch, service, tmp_path)

    result = runner.invoke(
        app, ["download", "file", "/apps/autobp/a.bin", "--local", str(tmp_path)]
    )

    assert result.exit_code == 0
    assert "下载完成" in result.output
    assert service.calls[0][0] == "/apps/autobp/a.bin"


def test_download_file_passes_no_resume(monkeypatch, tmp_path):
    service = FakeService()
    _patch(monkeypatch, service, tmp_path)

    runner.invoke(app, ["download", "file", "/apps/a.bin", "--local", str(tmp_path), "--no-resume"])

    assert service.calls[0][3] is False


def test_download_dir_reports_files(monkeypatch, tmp_path):
    entries = [
        FileEntry(fs_id=1, path="/apps/d/a.jpg", server_filename="a.jpg", size=100),
        FileEntry(fs_id=2, path="/apps/d/b.jpg", server_filename="b.jpg", size=200),
    ]
    FakeFileService.entries = entries
    service = FakeService(entries=entries)
    _patch(monkeypatch, service, tmp_path)

    result = runner.invoke(app, ["download", "dir", "/apps/d", "--local", str(tmp_path)])

    assert result.exit_code == 0
    assert "2 个文件" in result.output


def test_download_dir_empty(monkeypatch, tmp_path):
    FakeFileService.entries = []
    _patch(monkeypatch, FakeService(entries=[]), tmp_path)
    result = runner.invoke(app, ["download", "dir", "/apps/d", "--local", str(tmp_path)])
    assert result.exit_code == 0
    assert "没有可下载的文件" in result.output


def test_download_dir_json_reports_skipped(monkeypatch, tmp_path):
    import json

    class SkippedService(FakeService):
        def download_file(
            self, remote, local=None, *, name=None, resume=True, progress=None, is_cancelled=None
        ):
            return DownloadResult(
                path=remote,
                local_path=Path(local or ".") / (name or "a.bin"),
                size=100,
                skipped=True,
            )

    entries = [FileEntry(fs_id=1, path="/apps/d/a.jpg", server_filename="a.jpg", size=100)]
    FakeFileService.entries = entries
    _patch(monkeypatch, SkippedService(entries=entries), tmp_path)

    result = runner.invoke(
        app, ["download", "dir", "/apps/d", "--local", str(tmp_path), "--json"]
    )

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload == {
        "total": 1,
        "succeeded": 1,
        "skipped": 1,
        "failed": 0,
        "failures": [],
    }
