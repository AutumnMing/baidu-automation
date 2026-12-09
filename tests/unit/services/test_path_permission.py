"""越界路径权限探测、缓存与降级测试."""

from __future__ import annotations

from types import SimpleNamespace

from baidu_automation.core.config import Settings
from baidu_automation.core.enums import ErrorCode
from baidu_automation.core.exceptions import APIError, AuthenticationError
from baidu_automation.services import path_permission as pp
from baidu_automation.storage.profile_config import set_profile_config


class FakeFiles:
    def __init__(self, *, list_error=None, meta_error=None, entries=("/a",)):
        self.list_error = list_error
        self.meta_error = meta_error
        self.entries = entries
        self.list_calls = 0
        self.meta_calls = 0

    def list_dir(self, path, **_kwargs):
        self.list_calls += 1
        if self.list_error:
            raise self.list_error
        return [SimpleNamespace(path=p) for p in self.entries]

    def filemetas(self, paths, **_kwargs):
        self.meta_calls += 1
        if self.meta_error:
            raise self.meta_error
        return []


def _client(files):
    return SimpleNamespace(files=files)


def _settings(tmp_path, **kwargs):
    return Settings(app_name="demo", user_config_dir=tmp_path, allow_arbitrary_path=True, **kwargs)


def test_probe_granted():
    result = pp.probe_arbitrary_path(_client(FakeFiles()))
    assert result.granted and result.definite


def test_probe_granted_with_empty_root_skips_filemetas():
    files = FakeFiles(entries=())
    assert pp.probe_arbitrary_path(_client(files)).granted
    assert files.meta_calls == 0


def test_probe_denied_on_filemetas_20020():
    files = FakeFiles(meta_error=APIError("x", errno=ErrorCode.PATH_OUT_OF_SCOPE))
    result = pp.probe_arbitrary_path(_client(files))
    assert not result.granted and result.definite


def test_probe_other_errno_is_indefinite():
    files = FakeFiles(list_error=APIError("x", errno=31045))
    result = pp.probe_arbitrary_path(_client(files))
    assert not result.granted and not result.definite


def test_probe_auth_error_is_indefinite():
    files = FakeFiles(list_error=AuthenticationError("expired"))
    result = pp.probe_arbitrary_path(_client(files))
    assert not result.granted and not result.definite


def test_enforce_noop_when_disabled(tmp_path):
    settings = Settings(app_name="demo", user_config_dir=tmp_path, allow_arbitrary_path=False)
    files = FakeFiles()
    assert pp.enforce_path_permission(_client(files), settings) is None
    assert files.list_calls == 0


def test_enforce_noop_without_app_name(tmp_path):
    settings = Settings(user_config_dir=tmp_path, allow_arbitrary_path=True)
    assert pp.enforce_path_permission(_client(FakeFiles()), settings) is None


def test_enforce_keeps_true_and_caches(tmp_path):
    settings = _settings(tmp_path)
    files = FakeFiles()
    pp.enforce_path_permission(_client(files), settings)
    pp.enforce_path_permission(_client(files), settings)
    assert settings.allow_arbitrary_path is True
    assert files.list_calls == 1  # 第二次命中缓存


def test_enforce_downgrades_and_caches_denial(tmp_path):
    settings = _settings(tmp_path)
    files = FakeFiles(list_error=APIError("x", errno=ErrorCode.PATH_OUT_OF_SCOPE))
    pp.enforce_path_permission(_client(files), settings)
    assert settings.allow_arbitrary_path is False
    retry = _settings(tmp_path)
    pp.enforce_path_permission(_client(files), retry)
    assert retry.allow_arbitrary_path is False
    assert files.list_calls == 1


def test_enforce_indefinite_downgrades_without_cache(tmp_path):
    settings = _settings(tmp_path)
    files = FakeFiles(list_error=AuthenticationError("expired"))
    pp.enforce_path_permission(_client(files), settings)
    assert settings.allow_arbitrary_path is False
    assert not (settings.profile_dir / pp.CACHE_FILE).exists()
    pp.enforce_path_permission(_client(files), _settings(tmp_path))
    assert files.list_calls == 2  # 不缓存, 下次重新探测


def test_cache_expires_after_ttl(tmp_path):
    pp.write_cache(tmp_path, "demo", pp.PermissionResult(True, True), now=1000.0)
    assert pp.read_cache(tmp_path, "demo", now=1000.0 + pp.CACHE_TTL_SECONDS - 1) is not None
    assert pp.read_cache(tmp_path, "demo", now=1000.0 + pp.CACHE_TTL_SECONDS) is None


def test_cache_invalid_when_app_changes(tmp_path):
    pp.write_cache(tmp_path, "demo", pp.PermissionResult(True, True), now=1000.0)
    assert pp.read_cache(tmp_path, "other", now=1001.0) is None


def test_clear_cache(tmp_path):
    pp.write_cache(tmp_path, "demo", pp.PermissionResult(True, True))
    pp.clear_cache(tmp_path)
    assert pp.read_cache(tmp_path, "demo") is None
    pp.clear_cache(tmp_path)  # 重复清理不报错


def test_corrupt_cache_ignored(tmp_path):
    (tmp_path / pp.CACHE_FILE).write_text("not json", encoding="utf-8")
    assert pp.read_cache(tmp_path, "demo") is None


def test_set_profile_config_preserves_other_keys(tmp_path):
    set_profile_config(tmp_path, "max_concurrency", 9)
    path = set_profile_config(tmp_path, "allow_arbitrary_path", True)
    text = path.read_text(encoding="utf-8")
    assert "max_concurrency = 9" in text
    assert "allow_arbitrary_path = true" in text
    set_profile_config(tmp_path, "allow_arbitrary_path", False)
    assert "allow_arbitrary_path = false" in path.read_text(encoding="utf-8")
