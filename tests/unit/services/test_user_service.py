"""用户业务层测试."""

from __future__ import annotations

from baidu_automation.adapters.baidu.models import Quota, UserInfo
from baidu_automation.services.user_service import UserService


class FakeUserAPI:
    def uinfo(self) -> UserInfo:
        return UserInfo(baidu_name="测测", uk=1)

    def quota(self) -> Quota:
        return Quota(total=100, used=40, free=60)


class FakeClient:
    def __init__(self) -> None:
        self.user = FakeUserAPI()


def test_info_delegates_to_api():
    assert UserService(FakeClient()).info().baidu_name == "测测"  # type: ignore[arg-type]


def test_quota_delegates_to_api():
    quota = UserService(FakeClient()).quota()  # type: ignore[arg-type]
    assert quota.used == 40
    assert quota.used_ratio == 0.4
