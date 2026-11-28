"""7-Zip 适配层测试."""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any

import pytest

from baidu_automation.adapters.sevenzip import (
    SevenZipCancelled,
    SevenZipRunner,
    locate_sevenzip,
)
from baidu_automation.core.exceptions import CompressError, ConfigError


class FakePopen:
    """替代真实 7z 进程, 在目标位置生成文件并返回预设输出."""

    def __init__(
        self,
        args: list[str],
        *,
        parts: int = 1,
        returncode: int = 0,
        output: bytes = b"",
        errors: bytes = b"",
        create: bool = True,
        **kwargs: object,
    ) -> None:
        self.args = args
        self.final_returncode = returncode
        self.returncode: int | None = None
        self.stdout = io.BytesIO(output)
        self.stderr = io.BytesIO(errors)
        self.terminated = False
        if create:
            target = Path(args[-2])
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b"archive")
            for index in range(1, parts):
                part = target.with_name(f"{target.name}.{index:03d}")
                part.write_bytes(b"part")

    def poll(self) -> int | None:
        return self.returncode

    def wait(self, timeout: float | None = None) -> int:
        if self.returncode is None:
            self.returncode = self.final_returncode
        return self.returncode

    def terminate(self) -> None:
        self.terminated = True
        self.returncode = -15

    def kill(self) -> None:
        self.terminated = True
        self.returncode = -9


def _capture_factory(
    processes: list[FakePopen],
    **defaults: Any,
):
    def factory(args: list[str], **kwargs: Any) -> FakePopen:
        process = FakePopen(args, **kwargs, **defaults)
        processes.append(process)
        return process

    return factory


def _runner(
    tmp_path: Path,
    *,
    processes: list[FakePopen] | None = None,
    **kwargs: object,
) -> SevenZipRunner:
    executable = tmp_path / "7z.exe"
    executable.write_bytes(b"")
    captured = processes if processes is not None else []
    return SevenZipRunner(
        executable=executable,
        popen_factory=_capture_factory(captured, **kwargs),
    )


def test_locate_sevenzip_accepts_configured_path(tmp_path):
    executable = tmp_path / "7z"
    executable.write_bytes(b"")
    assert locate_sevenzip(executable) == executable


def test_locate_sevenzip_rejects_missing_configured_path(tmp_path):
    with pytest.raises(ConfigError):
        locate_sevenzip(tmp_path / "missing")


def test_compress_reports_progress_and_parts(tmp_path, monkeypatch):
    source = tmp_path / "src.txt"
    source.write_text("hello", encoding="utf-8")
    target = tmp_path / "out" / "src.7z"
    runner = _runner(tmp_path, parts=2, output=b" 45%\n 90%\n100%\n")
    monkeypatch.setattr(runner, "verify", lambda archive: None)

    progress: list[float] = []
    result = runner.compress(source, target, progress=progress.append)

    assert progress == [45.0, 90.0, 100.0]
    assert result.target == target
    assert [part.name for part in result.parts] == ["src.7z", "src.7z.001"]
    assert all(part.exists() for part in result.parts)
    assert not list(target.parent.glob(".src.7z.tmp-*"))


def test_compress_redacts_password_in_display_command(tmp_path, monkeypatch):
    source = tmp_path / "src.txt"
    source.write_text("hello", encoding="utf-8")
    target = tmp_path / "src.7z"
    processes: list[FakePopen] = []
    runner = _runner(tmp_path, processes=processes)
    monkeypatch.setattr(runner, "verify", lambda archive: None)

    result = runner.compress(source, target, password="topsecret")

    assert "-ptopsecret" in processes[0].args
    assert "topsecret" not in result.command
    assert "-p***" in result.command


def test_compress_raises_on_failure_and_cleans_temp(tmp_path):
    source = tmp_path / "src.txt"
    source.write_text("hello", encoding="utf-8")
    target = tmp_path / "src.7z"
    runner = _runner(tmp_path, returncode=2, errors=b"ERROR: bad archive\n")

    with pytest.raises(CompressError) as excinfo:
        runner.compress(source, target)

    assert "退出码 2" in str(excinfo.value)
    assert "ERROR: bad archive" in str(excinfo.value)
    assert not list(target.parent.glob(".src.7z.tmp-*"))


def test_compress_cancel_terminates_process_and_cleans_temp(tmp_path):
    source = tmp_path / "src.txt"
    source.write_text("hello", encoding="utf-8")
    target = tmp_path / "src.7z"
    processes: list[FakePopen] = []
    runner = _runner(tmp_path, processes=processes)

    with pytest.raises(SevenZipCancelled):
        runner.compress(source, target, should_cancel=lambda: True)

    assert processes[0].terminated
    assert not list(target.parent.glob(".src.7z.tmp-*"))


def test_compress_rejects_volume_for_zip(tmp_path):
    source = tmp_path / "src.txt"
    source.write_text("hello", encoding="utf-8")
    runner = _runner(tmp_path)

    with pytest.raises(CompressError):
        runner.compress(source, tmp_path / "src.zip", format="zip", volume_size="500m")


def test_compress_rejects_missing_source(tmp_path):
    runner = _runner(tmp_path)
    with pytest.raises(CompressError):
        runner.compress(tmp_path / "missing", tmp_path / "missing.7z")


def test_compress_rejects_invalid_level(tmp_path):
    source = tmp_path / "src.txt"
    source.write_text("hello", encoding="utf-8")
    runner = _runner(tmp_path)
    with pytest.raises(CompressError):
        runner.compress(source, tmp_path / "src.7z", level=10)
