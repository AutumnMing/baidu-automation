"""compress 命令组测试."""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from baidu_automation.cli.app import app
from baidu_automation.core.exceptions import ConfigError
from baidu_automation.services.batch_service import BatchItemResult
from baidu_automation.services.compress_pipeline import (
    CompressUploadItem,
    CompressUploadResult,
)
from baidu_automation.services.compress_service import (
    CompressItemResult,
    CompressResult,
)
from baidu_automation.tasks.models import Task
from baidu_automation.tasks.states import TaskStatus, TaskType

runner = CliRunner()


class FakeService:
    def __init__(self, result: CompressResult) -> None:
        self.result = result
        self.calls: list[dict] = []

    def compress_dir(self, root, output=None, **kwargs):
        self.calls.append({"root": Path(root), "output": output, **kwargs})
        return self.result


class FakePipeline:
    def __init__(self, result: CompressUploadResult) -> None:
        self.result = result
        self.calls: list[dict] = []

    def run(self, root, output=None, **kwargs):
        self.calls.append({"root": Path(root), "output": output, **kwargs})
        return self.result


class FakeClient:
    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False


def _task(status: TaskStatus = TaskStatus.COMPLETED, task_id: int = 1) -> Task:
    return Task(
        type=TaskType.COMPRESS,
        source="a",
        target="a.7z",
        id=task_id,
        status=status,
    )


def _result(*items: CompressItemResult) -> CompressResult:
    return CompressResult(items=list(items))


def _patch_service(monkeypatch, service: FakeService) -> None:
    monkeypatch.setattr(
        "baidu_automation.cli.compress.build_tasks",
        lambda settings, **kwargs: object(),
    )
    monkeypatch.setattr(
        "baidu_automation.cli.compress.CompressService",
        lambda settings, manager: service,
    )


def test_compress_dir_prints_summary(monkeypatch, tmp_path):
    root = tmp_path / "src"
    root.mkdir()
    item = CompressItemResult(
        source=root / "a",
        target=root / "a.7z",
        parts=[root / "a.7z"],
        task=_task(),
    )
    service = FakeService(_result(item))
    _patch_service(monkeypatch, service)

    result = runner.invoke(app, ["compress", "dir", str(root)])

    assert result.exit_code == 0
    assert "完成: a -> a.7z" in result.output
    assert "汇总: 成功 1, 跳过 0, 失败 0" in result.output


def test_compress_dir_prints_skipped(monkeypatch, tmp_path):
    root = tmp_path / "src"
    root.mkdir()
    item = CompressItemResult(
        source=root / "a",
        target=root / "a.7z",
        parts=[root / "a.7z"],
        skipped=True,
    )
    service = FakeService(_result(item))
    _patch_service(monkeypatch, service)

    result = runner.invoke(app, ["compress", "dir", str(root)])

    assert result.exit_code == 0
    assert "跳过: a" in result.output


def test_compress_dir_json_output(monkeypatch, tmp_path):
    root = tmp_path / "src"
    root.mkdir()
    item = CompressItemResult(
        source=root / "a",
        target=root / "a.7z",
        parts=[root / "a.7z"],
        task=_task(),
    )
    service = FakeService(_result(item))
    _patch_service(monkeypatch, service)

    result = runner.invoke(app, ["compress", "dir", str(root), "--json"])

    assert result.exit_code == 0
    payload = json.loads(result.output)
    assert payload["total"] == 1
    assert payload["items"][0]["source"] == str(root / "a")
    assert payload["items"][0]["archives"] == [str(root / "a.7z")]


def test_compress_dir_failure_exits_nonzero(monkeypatch, tmp_path):
    root = tmp_path / "src"
    root.mkdir()
    item = CompressItemResult(
        source=root / "a",
        target=root / "a.7z",
        task=_task(TaskStatus.FAILED),
        error="7z 执行失败",
    )
    service = FakeService(_result(item))
    _patch_service(monkeypatch, service)

    result = runner.invoke(app, ["compress", "dir", str(root)])

    assert result.exit_code == 1
    assert "失败: a" in result.output


def test_compress_dir_rejects_remote_without_upload(tmp_path):
    root = tmp_path / "src"
    root.mkdir()

    result = runner.invoke(
        app,
        ["compress", "dir", str(root), "--remote", "/apps/demo"],
    )

    assert result.exit_code != 0
    assert isinstance(result.exception, ConfigError)
    assert "--remote" in str(result.exception)


def test_compress_dir_delete_source_requires_yes_in_non_tty(monkeypatch, tmp_path):
    root = tmp_path / "src"
    root.mkdir()
    service = FakeService(_result())
    _patch_service(monkeypatch, service)

    result = runner.invoke(app, ["compress", "dir", str(root), "--delete-source"])

    assert result.exit_code != 0
    assert isinstance(result.exception, ConfigError)
    assert "--yes" in str(result.exception)


def test_compress_dir_upload_pipeline(monkeypatch, tmp_path):
    root = tmp_path / "src"
    root.mkdir()
    compress_item = CompressItemResult(
        source=root / "a",
        target=root / "a.7z",
        parts=[root / "a.7z"],
        task=_task(),
    )
    upload_task = Task(
        type=TaskType.UPLOAD,
        source="a.7z",
        target="/apps/demo/a.7z",
        id=2,
        status=TaskStatus.COMPLETED,
    )
    pipeline_result = CompressUploadResult(
        items=[
            CompressUploadItem(
                compress=compress_item,
                uploads=[
                    BatchItemResult(
                        source="a.7z",
                        target="/apps/demo/a.7z",
                        task=upload_task,
                    )
                ],
                deleted_source=True,
            )
        ]
    )
    pipeline = FakePipeline(pipeline_result)

    monkeypatch.setattr(
        "baidu_automation.cli.compress.build_tasks",
        lambda settings, **kwargs: object(),
    )
    monkeypatch.setattr(
        "baidu_automation.cli.compress.CompressService",
        lambda settings, manager: FakeService(_result()),
    )
    monkeypatch.setattr(
        "baidu_automation.cli.compress.build_client",
        lambda settings: FakeClient(),
    )
    monkeypatch.setattr(
        "baidu_automation.cli.compress.BatchService",
        lambda settings, manager, upload=None: object(),
    )
    monkeypatch.setattr(
        "baidu_automation.cli.compress.UploadService",
        lambda client: object(),
    )
    monkeypatch.setattr(
        "baidu_automation.cli.compress.CompressPipelineService",
        lambda service, batch: pipeline,
    )

    result = runner.invoke(
        app,
        [
            "compress",
            "dir",
            str(root),
            "--upload",
            "--remote",
            "/apps/demo",
            "--upload-overwrite",
            "--delete-source",
            "--yes",
        ],
    )

    assert result.exit_code == 0
    assert "上传 1 个文件" in result.output
    assert "已删除源" in result.output
    assert pipeline.calls[0]["remote_dir"] == "/apps/demo"
    assert pipeline.calls[0]["upload_overwrite"] is True
    assert pipeline.calls[0]["delete_source"] is True
