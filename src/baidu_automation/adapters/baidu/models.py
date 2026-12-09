"""百度 API 响应模型.

只声明业务需要的字段, 接口多返回的字段一律忽略, 避免接口演进导致解析失败.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class DeviceCodeResponse(BaseModel):
    """`device/code` 响应."""

    model_config = ConfigDict(extra="ignore")

    device_code: str
    user_code: str = ""
    verification_url: str = ""
    qrcode_url: str = ""
    expires_in: int = 300
    interval: int = 5


class TokenResponse(BaseModel):
    """授权换取 / 刷新的令牌响应."""

    model_config = ConfigDict(extra="ignore")

    access_token: str
    refresh_token: str = ""
    expires_in: int = 0
    scope: str = ""


class UserInfo(BaseModel):
    """`method=uinfo` 响应."""

    model_config = ConfigDict(extra="ignore")

    baidu_name: str = ""
    netdisk_name: str = ""
    avatar_url: str = ""
    vip_type: int = 0
    uk: int = 0

    @property
    def is_svip(self) -> bool:
        return self.vip_type == 2


class Quota(BaseModel):
    """`api/quota` 响应, 单位均为字节."""

    model_config = ConfigDict(extra="ignore")

    total: int = 0
    used: int = 0
    free: int = 0
    expire: bool = False

    @property
    def used_ratio(self) -> float:
        return self.used / self.total if self.total else 0.0


class FileEntry(BaseModel):
    """文件或目录条目, 兼容 list / listall / meta 的字段子集."""

    model_config = ConfigDict(extra="ignore")

    fs_id: int | None = None
    path: str = ""
    server_filename: str = ""
    size: int = 0
    isdir: int = 0
    category: int = 6
    md5: str | None = None
    server_ctime: int = 0
    server_mtime: int = 0
    parent_path: str | None = None
    dlink: str | None = None
    block_list: list[str] = Field(default_factory=list)

    @property
    def is_dir(self) -> bool:
        return self.isdir == 1


class ShareCreateResult(BaseModel):
    """`xpan/share?method=set` 创建分享响应."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    share_id: int = Field(alias="shareid")
    link: str = ""
    shorturl: str = ""
    ctime: int = 0
    expired_type: int = Field(default=0, alias="expiredType")
    pwd: str = ""
    premis: bool = False


class ShareRecord(BaseModel):
    """`xpan/share?method=record` 分享列表条目."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    share_id: int = Field(alias="shareId")
    fs_ids: list[int] = Field(default_factory=list, alias="fsIds")
    shortlink: str = ""
    shorturl: str = ""
    passwd: str = ""
    expired_type: int = Field(default=0, alias="expiredType")
    status: int = 0
    ctime: int = 0
    typical_path: str = Field(default="", alias="typicalPath")
    view_count: int = Field(default=0, alias="vCnt")
    download_count: int = Field(default=0, alias="dCnt")
    transfer_count: int = Field(default=0, alias="tCnt")

    @property
    def is_active(self) -> bool:
        """status 为 0 表示分享处于有效状态."""
        return self.status == 0


class ShareRecordPage(BaseModel):
    """`xpan/share?method=record` 分页结果."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    count: int = 0
    nextpage: int = 0
    records: list[ShareRecord] = Field(default_factory=list)


class ParsedShareLink(BaseModel):
    """从分享文案或 URL 解析出的短链与提取码."""

    model_config = ConfigDict(extra="ignore")

    surl: str
    pwd: str | None = None
    url: str = ""


class ShareFileEntry(BaseModel):
    """`share/list` 返回的分享内容条目."""

    model_config = ConfigDict(extra="ignore")

    fs_id: int
    path: str = ""
    server_filename: str = ""
    size: int = 0
    isdir: int = 0
    category: int = 6
    server_ctime: int = 0
    server_mtime: int = 0

    @property
    def is_dir(self) -> bool:
        return self.isdir == 1


class ShareBrowseResult(BaseModel):
    """`share/list` 浏览分享链接内容结果."""

    model_config = ConfigDict(extra="ignore")

    share_id: int = 0
    uk: int = 0
    title: str = ""
    expired_type: int = 0
    surl: str = ""
    entries: list[ShareFileEntry] = Field(default_factory=list)


class ShareTransferResult(BaseModel):
    """`share/transfer` 转存到个人网盘的结果."""

    model_config = ConfigDict(extra="ignore")

    share_id: int = 0
    dest_dir: str = ""
    fs_ids: list[int] = Field(default_factory=list)
    transferred_paths: list[str] = Field(default_factory=list)
