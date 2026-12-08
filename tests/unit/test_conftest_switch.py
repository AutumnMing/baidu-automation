"""测试 conftest 的集成测试环境放行开关."""

from __future__ import annotations

from types import SimpleNamespace

from tests.conftest import should_use_real_env


def test_should_use_real_env_requires_flag_and_marker(monkeypatch):
    req_integration = SimpleNamespace(keywords={"integration": True})
    req_unit = SimpleNamespace(keywords={})

    monkeypatch.delenv("BD_RUN_INTEGRATION", raising=False)
    assert should_use_real_env(req_integration) is False  # type: ignore[arg-type]

    monkeypatch.setenv("BD_RUN_INTEGRATION", "1")
    assert should_use_real_env(req_integration) is True  # type: ignore[arg-type]
    assert should_use_real_env(req_unit) is False  # type: ignore[arg-type]
