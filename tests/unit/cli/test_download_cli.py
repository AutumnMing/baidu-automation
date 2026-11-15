"""download 命令组测试."""

from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from baidu_automation.adapters.baidu.download import DownloadResult
from baidu_automation.cli.app import app

runner = CliRunner()


class FakeService:
    def __init__(self, results: list[DownloadResult] | None = None) -> None:
        self.calls: list[tuple] = []
        self.results = results or []

    def download_file(self, remote, local=None, *, name=None, resume=True, progress=None):
        self.calls.append((remote, local, name, resume))
        return DownloadResult(
            path=remote, local_path=Path(local or ".") / (name or "a.bin"), size=1024
        )

    def download_dir(self, remote, local, *, resume=True, progress=None):
        self.calls.append((remote, local, resume))
        return self.results


class FakeClient:
    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False


def _patch(monkeypatch, service: FakeService) -> None:
    monkeypatch.setattr("baidu_automation.cli.download.build_client", lambda settings: FakeClient())
    monkeypatch.setattr("baidu_automation.cli.download.DownloadService", lambda client: service)


def test_download_file_prints_result(monkeypatch, tmp_path):
    service = FakeService()
    _patch(monkeypatch, service)

    result = runner.invoke(
        app, ["download", "file", "/apps/autobp/a.bin", "--local", str(tmp_path)]
    )

    assert result.exit_code == 0
    assert "下载完成" in result.output
    assert service.calls[0][0] == "/apps/autobp/a.bin"


def test_download_file_passes_no_resume(monkeypatch, tmp_path):
    service = FakeService()
    _patch(monkeypatch, service)

    runner.invoke(app, ["download", "file", "/apps/a.bin", "--local", str(tmp_path), "--no-resume"])

    assert service.calls[0][3] is False


def test_download_dir_reports_files(monkeypatch, tmp_path):
    results = [
        DownloadResult(path="/apps/d/a.jpg", local_path=tmp_path / "a.jpg", size=100),
        DownloadResult(path="/apps/d/b.jpg", local_path=tmp_path / "b.jpg", size=200),
    ]
    service = FakeService(results)
    _patch(monkeypatch, service)

    result = runner.invoke(app, ["download", "dir", "/apps/d", "--local", str(tmp_path)])

    assert result.exit_code == 0
    assert "2 个文件" in result.output


def test_download_dir_empty(monkeypatch, tmp_path):
    _patch(monkeypatch, FakeService([]))
    result = runner.invoke(app, ["download", "dir", "/apps/d", "--local", str(tmp_path)])
    assert result.exit_code == 0
    assert "没有可下载的文件" in result.output
