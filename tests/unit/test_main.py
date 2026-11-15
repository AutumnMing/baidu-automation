"""`python -m baidu_automation` 入口测试."""

from __future__ import annotations

import runpy
import subprocess
import sys

import pytest

from baidu_automation import __version__


def test_module_entrypoint_in_process(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["baidu_automation", "version"])

    # typer 在主入口会以 SystemExit 结束进程
    with pytest.raises(SystemExit) as excinfo:
        runpy.run_module("baidu_automation", run_name="__main__")

    assert excinfo.value.code in (0, None)
    assert __version__ in capsys.readouterr().out


def test_module_entrypoint_subprocess():
    result = subprocess.run(
        [sys.executable, "-m", "baidu_automation", "version"],
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )

    assert result.returncode == 0
    assert __version__ in result.stdout
