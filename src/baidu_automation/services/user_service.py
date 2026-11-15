"""用户信息业务."""

from __future__ import annotations

from baidu_automation.adapters.baidu.client import BaiduClient
from baidu_automation.adapters.baidu.models import Quota, UserInfo


class UserService:
    """账号信息与容量查询."""

    def __init__(self, client: BaiduClient) -> None:
        self._client = client

    def info(self) -> UserInfo:
        return self._client.user.uinfo()

    def quota(self) -> Quota:
        return self._client.user.quota()
