"""auth login 流程测试(不发起网络请求)."""

from __future__ import annotations

from types import SimpleNamespace

from typer.testing import CliRunner

from baidu_automation.adapters.baidu.models import DeviceCodeResponse, UserInfo
from baidu_automation.cli.app import app
from baidu_automation.services.file_service import PathScope, ScopeProbe
from baidu_automation.storage.profile_store import ProfileStore
from baidu_automation.storage.token_store import TokenData

runner = CliRunner()

DEVICE = DeviceCodeResponse(
    device_code="dc-1",
    user_code="8drp69hk",
    verification_url="https://openapi.baidu.com/device",
    qrcode_url="https://example.com/qr.png",
    expires_in=300,
    interval=5,
)
TOKEN = TokenData(
    access_token="126.a", refresh_token="127.b", scope="basic netdisk", expires_at=1_900_000_000
)


class FakeAuthService:
    def __init__(self, settings, **kwargs) -> None:
        self.settings = settings
        self.store = SimpleNamespace(path="C:/tmp/token.dat")
        self.last_code: str | None = None

    def login_device(self, on_device_code=None):
        if on_device_code is not None:
            on_device_code(DEVICE)
        return TOKEN

    def login_code(self, code, *, redirect_uri="oob"):
        self.last_code = code
        return TOKEN

    def bind_identity(self, *, uk, baidu_name="", force=False, clear_on_conflict=False):
        return ProfileStore(self.settings.user_config_dir).bind(
            self.settings.profile_name,
            uk=uk,
            baidu_name=baidu_name,
            app_name=self.settings.app_name or "",
            force=force,
        )

    def refresh(self):
        return TOKEN

    def close(self) -> None:
        pass


class FakeUserService:
    fail = False

    def __init__(self, client) -> None:
        pass

    def info(self) -> UserInfo:
        if FakeUserService.fail:
            from baidu_automation.core.exceptions import APIError

            raise APIError("查询失败", errno=20012)
        return UserInfo(baidu_name="测测", uk=892640217)


class FakeFileService:
    list_scope = PathScope.FULL
    restricted_scope = PathScope.FULL

    def __init__(self, client) -> None:
        pass

    def probe_scope(self) -> ScopeProbe:
        return ScopeProbe(FakeFileService.list_scope, FakeFileService.restricted_scope)


class FakeClient:
    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False


def _patch(
    monkeypatch,
    *,
    user_fail: bool = False,
    list_scope: PathScope = PathScope.FULL,
    restricted_scope: PathScope = PathScope.FULL,
) -> None:
    monkeypatch.setenv("BD_APP_KEY", "ak")
    monkeypatch.setenv("BD_APP_SECRET", "sk")
    FakeUserService.fail = user_fail
    FakeFileService.list_scope = list_scope
    FakeFileService.restricted_scope = restricted_scope
    monkeypatch.setattr("baidu_automation.cli.auth.AuthService", FakeAuthService)
    monkeypatch.setattr("baidu_automation.cli.auth.UserService", FakeUserService)
    monkeypatch.setattr("baidu_automation.cli.auth.FileService", FakeFileService)
    monkeypatch.setattr("baidu_automation.cli.auth.build_client", lambda settings: FakeClient())


def test_device_login_prints_user_code(monkeypatch):
    _patch(monkeypatch)
    result = runner.invoke(app, ["auth", "login"])
    assert result.exit_code == 0
    assert "8drp69hk" in result.output
    assert "登录成功" in result.output
    assert "测测" in result.output


def test_device_login_without_account_info(monkeypatch):
    _patch(monkeypatch, user_fail=True)
    result = runner.invoke(app, ["auth", "login"])
    assert result.exit_code == 0
    assert "未能查询账号信息" in result.output


def test_login_binds_account_to_profile(tmp_path, monkeypatch):
    monkeypatch.setenv("BD_USER_CONFIG_DIR", str(tmp_path))
    _patch(monkeypatch)

    result = runner.invoke(app, ["auth", "login"])

    assert result.exit_code == 0
    meta = ProfileStore(tmp_path).load("default")
    assert meta is not None
    assert meta.uk == 892640217
    assert meta.baidu_name == "测测"


def test_login_rejects_rebinding_other_account(tmp_path, monkeypatch):
    monkeypatch.setenv("BD_USER_CONFIG_DIR", str(tmp_path))
    _patch(monkeypatch)
    store = ProfileStore(tmp_path)
    store.bind("default", uk=111, baidu_name="其他账号")

    result = runner.invoke(app, ["auth", "login"])

    assert result.exit_code != 0
    assert store.load("default").uk == 111  # type: ignore[union-attr]


def test_login_force_rebinds_account(tmp_path, monkeypatch):
    monkeypatch.setenv("BD_USER_CONFIG_DIR", str(tmp_path))
    _patch(monkeypatch)
    store = ProfileStore(tmp_path)
    store.bind("default", uk=111, baidu_name="其他账号")

    result = runner.invoke(app, ["auth", "login", "--force"])

    assert result.exit_code == 0
    assert store.load("default").uk == 892640217  # type: ignore[union-attr]


def test_login_without_account_info_skips_binding(tmp_path, monkeypatch):
    monkeypatch.setenv("BD_USER_CONFIG_DIR", str(tmp_path))
    _patch(monkeypatch, user_fail=True)

    result = runner.invoke(app, ["auth", "login"])

    assert result.exit_code == 0
    assert ProfileStore(tmp_path).load("default") is None


def test_code_login_prompts_for_code(monkeypatch):
    _patch(monkeypatch)
    result = runner.invoke(app, ["auth", "login", "--code"], input="c0de1234\n")
    assert result.exit_code == 0
    assert "force_login=1" in result.output
    assert "登录成功" in result.output


def test_status_remote_shows_account(monkeypatch, tmp_path):
    monkeypatch.setenv("BD_USER_CONFIG_DIR", str(tmp_path))
    monkeypatch.setenv("BD_APP_KEY", "ak")
    monkeypatch.setenv("BD_APP_SECRET", "sk")
    from baidu_automation.storage.token_store import TokenStore

    TokenStore(tmp_path / "profiles" / "default" / "token.dat").save(
        TokenData(
            access_token="a", refresh_token="r", scope="basic netdisk", expires_at=1_900_000_000
        )
    )
    monkeypatch.setattr("baidu_automation.cli.auth.build_client", lambda settings: FakeClient())
    monkeypatch.setattr("baidu_automation.cli.auth.UserService", FakeUserService)
    FakeFileService.list_scope = PathScope.FULL
    FakeFileService.restricted_scope = PathScope.FULL
    monkeypatch.setattr("baidu_automation.cli.auth.FileService", FakeFileService)

    result = runner.invoke(app, ["auth", "status", "--remote"])

    assert result.exit_code == 0
    assert "当前账号" in result.output
    assert "892640217" in result.output
    assert "列表 全盘" in result.output
    assert "受限接口 全盘" in result.output


def test_status_remote_reports_app_only_and_hints(monkeypatch, tmp_path):
    monkeypatch.setenv("BD_USER_CONFIG_DIR", str(tmp_path))
    monkeypatch.setenv("BD_APP_KEY", "ak")
    monkeypatch.setenv("BD_APP_SECRET", "sk")
    monkeypatch.setenv("BD_APP_NAME", "autobp")
    monkeypatch.setenv("BD_ALLOW_ARBITRARY_PATH", "true")
    from baidu_automation.storage.token_store import TokenStore

    TokenStore(tmp_path / "profiles" / "default" / "token.dat").save(
        TokenData(
            access_token="a", refresh_token="r", scope="basic netdisk", expires_at=1_900_000_000
        )
    )
    monkeypatch.setattr("baidu_automation.cli.auth.build_client", lambda settings: FakeClient())
    monkeypatch.setattr("baidu_automation.cli.auth.UserService", FakeUserService)
    FakeFileService.list_scope = PathScope.APP_ONLY
    FakeFileService.restricted_scope = PathScope.APP_ONLY
    monkeypatch.setattr("baidu_automation.cli.auth.FileService", FakeFileService)

    result = runner.invoke(app, ["auth", "status", "--remote"])

    assert result.exit_code == 0
    assert "列表 仅应用目录" in result.output
    assert "BD_ALLOW_ARBITRARY_PATH=false" in result.output


def test_status_remote_reports_partially_restricted(monkeypatch, tmp_path):
    monkeypatch.setenv("BD_USER_CONFIG_DIR", str(tmp_path))
    monkeypatch.setenv("BD_APP_KEY", "ak")
    monkeypatch.setenv("BD_APP_SECRET", "sk")
    from baidu_automation.storage.token_store import TokenStore

    TokenStore(tmp_path / "profiles" / "default" / "token.dat").save(
        TokenData(
            access_token="a", refresh_token="r", scope="basic netdisk", expires_at=1_900_000_000
        )
    )
    monkeypatch.setattr("baidu_automation.cli.auth.build_client", lambda settings: FakeClient())
    monkeypatch.setattr("baidu_automation.cli.auth.UserService", FakeUserService)
    FakeFileService.list_scope = PathScope.FULL
    FakeFileService.restricted_scope = PathScope.APP_ONLY
    monkeypatch.setattr("baidu_automation.cli.auth.FileService", FakeFileService)

    result = runner.invoke(app, ["auth", "status", "--remote"])

    assert result.exit_code == 0
    assert "列表 全盘" in result.output
    assert "受限接口 仅应用目录" in result.output
    assert "下载/元信息" in result.output


def test_login_accepts_subcommand_account_option(tmp_path, monkeypatch):
    monkeypatch.setenv("BD_USER_CONFIG_DIR", str(tmp_path))
    _patch(monkeypatch)

    result = runner.invoke(app, ["auth", "login", "-a", "work", "--code"], input="c0de\n")

    assert result.exit_code == 0
    meta = ProfileStore(tmp_path).load("work")
    assert meta is not None
    assert meta.uk == 892640217


def test_status_remote_backfills_unbound_profile(tmp_path, monkeypatch):
    monkeypatch.setenv("BD_USER_CONFIG_DIR", str(tmp_path))
    monkeypatch.setenv("BD_APP_KEY", "ak")
    monkeypatch.setenv("BD_APP_SECRET", "sk")
    from baidu_automation.storage.token_store import TokenStore

    TokenStore(tmp_path / "profiles" / "work" / "token.dat").save(
        TokenData(
            access_token="a", refresh_token="r", scope="basic netdisk", expires_at=1_900_000_000
        )
    )
    monkeypatch.setattr("baidu_automation.cli.auth.build_client", lambda settings: FakeClient())
    monkeypatch.setattr("baidu_automation.cli.auth.UserService", FakeUserService)
    FakeFileService.list_scope = PathScope.FULL
    FakeFileService.restricted_scope = PathScope.FULL
    monkeypatch.setattr("baidu_automation.cli.auth.FileService", FakeFileService)

    result = runner.invoke(app, ["auth", "status", "-a", "work", "--remote"])

    assert result.exit_code == 0
    meta = ProfileStore(tmp_path).load("work")
    assert meta is not None
    assert meta.uk == 892640217
    assert meta.baidu_name == "测测"


def test_auth_refresh_command(tmp_path, monkeypatch):
    monkeypatch.setenv("BD_USER_CONFIG_DIR", str(tmp_path))
    _patch(monkeypatch)

    result = runner.invoke(app, ["auth", "refresh", "-a", "work"])

    assert result.exit_code == 0
    assert "令牌已刷新" in result.output
    assert "work" in result.output
