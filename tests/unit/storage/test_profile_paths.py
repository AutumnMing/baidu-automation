"""存储层按账户解析路径的测试."""

from __future__ import annotations

from baidu_automation.core.config import Settings
from baidu_automation.storage.task_store import TaskStore
from baidu_automation.storage.token_store import TokenStore


def test_token_store_follows_account(tmp_path):
    settings = Settings(user_config_dir=tmp_path, account="work")
    assert TokenStore.default(settings).path == tmp_path / "profiles" / "work" / "token.dat"


def test_task_store_follows_account(tmp_path):
    settings = Settings(user_config_dir=tmp_path, account="personal")
    assert TaskStore.default(settings).path == tmp_path / "profiles" / "personal" / "tasks.db"


def test_stores_are_isolated_between_accounts(tmp_path):
    work = Settings(user_config_dir=tmp_path, account="work")
    personal = Settings(user_config_dir=tmp_path, account="personal")
    assert TokenStore.default(work).path != TokenStore.default(personal).path
    assert TaskStore.default(work).path != TaskStore.default(personal).path
