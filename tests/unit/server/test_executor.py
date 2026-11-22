"""后台传输执行测试."""

from __future__ import annotations

from baidu_automation.core.config import Settings
from baidu_automation.core.exceptions import UploadError
from baidu_automation.server import executor
from baidu_automation.server.executor import TransferRunner
from baidu_automation.server.models import TransferRequest


class FakeTasks:
    def get(self, task_id):
        return object()


class FakeBatches:
    def __init__(self, *, fail: bool = False, error: Exception | None = None) -> None:
        self.calls: list[tuple] = []
        self.fail = fail
        self.error = error

    def run_upload_task(self, task, local_path, remote_dir=None, **kwargs):
        self.calls.append(("upload", local_path, remote_dir))
        if self.error is not None:
            raise self.error
        if self.fail:
            raise UploadError("上传失败")

    def run_download_task(self, task, remote_path, local_dir=None, **kwargs):
        self.calls.append(("download", remote_path, local_dir))
        if self.error is not None:
            raise self.error
        if self.fail:
            raise UploadError("下载失败")


class FakeBaidu:
    def __init__(self, *, fail: bool = False, error: Exception | None = None) -> None:
        self.tasks = FakeTasks()
        self.batches = FakeBatches(fail=fail, error=error)

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False


def _patch_baidu(monkeypatch, fake: FakeBaidu) -> None:
    class FakeBaiduClass:
        @staticmethod
        def from_settings(settings):
            return fake

    monkeypatch.setattr(executor, "Baidu", FakeBaiduClass)


def test_local_size(tmp_path):
    path = tmp_path / "a.bin"
    path.write_bytes(b"123")

    assert TransferRunner._local_size(str(path)) == 3
    assert TransferRunner._local_size(None) == 0
    assert TransferRunner._local_size(str(tmp_path / "missing")) == 0


def test_targets_follow_settings(tmp_path):
    runner = TransferRunner(max_workers=1)
    settings = Settings(app_name="demo", user_config_dir=tmp_path)
    try:
        upload = TransferRequest(type="upload", local_path=str(tmp_path / "a.txt"))
        download = TransferRequest(
            type="download",
            remote_path="/apps/demo/b.bin",
            local_dir=str(tmp_path / "out"),
        )
        assert runner._upload_target(settings, upload) == "/apps/demo/a.txt"
        assert runner._download_target(settings, download) == str(tmp_path / "out" / "b.bin")
    finally:
        runner.close()


def test_submit_creates_task_and_runs(monkeypatch, tmp_path):
    fake = FakeBaidu()
    _patch_baidu(monkeypatch, fake)
    settings = Settings(app_name="demo", user_config_dir=tmp_path)
    runner = TransferRunner(max_workers=1)
    local = tmp_path / "a.txt"
    local.write_bytes(b"data")

    try:
        task_id = runner.submit(
            settings,
            None,
            TransferRequest(type="upload", local_path=str(local)),
        )
        runner._pool.shutdown(wait=True)
    finally:
        runner.close()

    assert task_id > 0
    assert fake.batches.calls == [("upload", str(local), None)]


def test_run_download_uses_job_fields(monkeypatch, tmp_path):
    fake = FakeBaidu()
    _patch_baidu(monkeypatch, fake)
    runner = TransferRunner(max_workers=1)
    settings = Settings(user_config_dir=tmp_path)
    job = TransferRequest(
        type="download",
        remote_path="/apps/demo/b.bin",
        local_dir=str(tmp_path / "out"),
        resume=False,
    )

    try:
        runner._run(settings, 1, job)
    finally:
        runner.close()

    assert fake.batches.calls[0][0] == "download"
    assert fake.batches.calls[0][1] == "/apps/demo/b.bin"


def test_run_swallows_domain_error(monkeypatch, tmp_path):
    fake = FakeBaidu(fail=True)
    _patch_baidu(monkeypatch, fake)
    runner = TransferRunner(max_workers=1)
    settings = Settings(user_config_dir=tmp_path)

    try:
        runner._run(settings, 1, TransferRequest(type="download", remote_path="/apps/demo/b.bin"))
    finally:
        runner.close()

    assert fake.batches.calls


def test_run_swallows_unexpected_error(monkeypatch, tmp_path):
    fake = FakeBaidu(error=RuntimeError("boom"))
    _patch_baidu(monkeypatch, fake)
    runner = TransferRunner(max_workers=1)
    settings = Settings(user_config_dir=tmp_path)

    try:
        runner._run(settings, 1, TransferRequest(type="upload", local_path="D:/a.txt"))
    finally:
        runner.close()

    assert fake.batches.calls
