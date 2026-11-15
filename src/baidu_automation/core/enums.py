"""通用枚举: 文件类型与官方错误码.

注意: 官方明确说明同一个数字错误码在不同业务中含义可能不同,
因此这里只收录语义稳定、跨接口通用的部分, 其余按原始 errno 透出.
"""

from __future__ import annotations

from enum import IntEnum


class FileCategory(IntEnum):
    """网盘文件分类, 对应接口的 category 字段."""

    VIDEO = 1
    AUDIO = 2
    IMAGE = 3
    DOCUMENT = 4
    APPLICATION = 5
    OTHER = 6
    TORRENT = 7


class ErrorCode(IntEnum):
    """官方公共错误码(节选)."""

    OK = 0
    RIGHTS_EXPIRED = -1
    FILE_NOT_FOUND = -9
    AUTH_FAILED = -6
    PATH_INVALID = -7
    ALREADY_EXISTS = -8
    NO_SPACE = -10

    PARAM_ERROR = 2
    PARAM_ERROR_ALT = 31023
    ASYNC_TASK_RUNNING = 111

    APP_UNDER_REVIEW = 20011
    RATE_LIMITED = 20012
    NO_PERMISSION = 20013
    APP_DISABLED = 20015
    TOKEN_EXPIRED = 20016
    TOKEN_INVALID = 20017
    PATH_OUT_OF_SCOPE = 20020
    APP_NAME_UNKNOWN = 20021
    PATH_FORMAT_ERROR = 20022
    PATH_PARAM_MISSING = 20023

    FREQUENCY_LIMITED = 31034
    TOKEN_CHECK_FAILED = 31045
    FILE_EXISTS = 31061
    FILENAME_INVALID = 31062
    UPLOAD_PATH_ERROR = 31064
    FILENAME_NOT_FOUND = 31066
    BLOCK_MISSING = 31363
    FILE_TOO_LARGE = 31365
    ANTI_LEECH = 31326
    URL_EXPIRED = 31360

    QUERY_USER_FAILED = 42905


_MEANINGS: dict[int, str] = {
    -1: "权益已过期",
    -6: "身份验证失败, 请检查 access_token",
    -7: "文件名错误或无权访问",
    -8: "文件或目录已存在",
    -9: "文件或目录不存在",
    -10: "容量不足",
    0: "成功",
    2: "参数错误",
    111: "有其他异步任务正在执行",
    20011: "应用审核中, 仅限前 10 个授权用户",
    20012: "调用次数超限, 触发限流",
    20013: "权限不足, 应用无该接口权限",
    20015: "应用已失效",
    20016: "access_token 已过期",
    20017: "access_token 无效",
    20020: "路径不在允许访问范围内",
    20021: "无法获取应用名称",
    20022: "路径参数格式不正确",
    20023: "缺少必需的路径参数",
    31023: "参数错误",
    31034: "命中接口频控",
    31045: "access_token 验证未通过",
    31061: "文件已存在",
    31062: "文件名无效",
    31064: "上传路径错误, 必须位于 /apps/{appname}",
    31066: "文件不存在",
    31326: "命中防盗链, 请检查 User-Agent",
    31360: "链接已过期, 请重新获取",
    31363: "分片缺失",
    31364: "超出分片大小限制",
    31365: "文件总大小超限",
    42213: "共享目录鉴权失败",
    42905: "查询用户名失败, 可重试",
}


def describe_error(errno: int) -> str:
    """返回错误码的中文说明, 未知码返回通用描述."""
    return _MEANINGS.get(errno, "未知错误码, 请参考开放平台错误码文档")


def is_token_error(errno: int) -> bool:
    """判断是否属于令牌失效类错误, 用于触发重新授权."""
    return errno in (
        ErrorCode.AUTH_FAILED,
        ErrorCode.TOKEN_EXPIRED,
        ErrorCode.TOKEN_INVALID,
        ErrorCode.TOKEN_CHECK_FAILED,
    )
