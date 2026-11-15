"""用户信息与容量接口."""

from __future__ import annotations

from baidu_automation.adapters.baidu.models import Quota, UserInfo
from baidu_automation.api.base import BaseAPI
from baidu_automation.core.constants import PAN_BASE

NAS_URL = f"{PAN_BASE}/rest/2.0/xpan/nas"
QUOTA_URL = f"{PAN_BASE}/api/quota"


class UserAPI(BaseAPI):
    """`method=uinfo` 与 `api/quota`."""

    def uinfo(self) -> UserInfo:
        """获取用户基本信息."""
        payload = self._transport.get_json(
            NAS_URL,
            params=self._params(method="uinfo", vip_version="v2"),
        )
        return UserInfo.model_validate(payload)

    def quota(self) -> Quota:
        """获取网盘容量使用情况."""
        payload = self._transport.get_json(
            QUOTA_URL,
            params=self._params(checkfree=1, checkexpire=1),
        )
        return Quota.model_validate(payload)
