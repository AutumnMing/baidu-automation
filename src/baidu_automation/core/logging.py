"""日志初始化与敏感信息脱敏.

脱敏在 loguru 的 filter 阶段完成, 因此控制台和文件日志都生效.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any

from loguru import logger

from baidu_automation.core.constants import SENSITIVE_KEYS

MASK = "***"

# key=value / key: value 形式, 覆盖 .env、query string 与 JSON
_KEY_VALUE = re.compile(
    r"(?i)\b(" + "|".join(SENSITIVE_KEYS) + r")[\"']?\s*[=:]\s*(\"[^\"]*\"|'[^']*'|[^\s&,;}\]]+)"
)
# 百度的 access_token 形如 126.xxxx，快速授权形如 xpan-xxxx
_TOKEN_LITERAL = re.compile(r"\b(?:\d{3}\.[A-Za-z0-9._-]{20,}|xpan-[A-Za-z0-9._-]{20,})")

_FORMAT = (
    "<green>{time:YYYY-MM-DD HH:mm:ss}</green> | "
    "<level>{level: <8}</level> | "
    "<magenta>{extra[account]}</magenta> | "
    "<cyan>{name}</cyan>:<cyan>{function}</cyan> - <level>{message}</level>"
)


def redact(text: str) -> str:
    """遮蔽文本中的令牌与密钥."""
    text = _KEY_VALUE.sub(lambda m: f"{m.group(1)}={MASK}", text)
    return _TOKEN_LITERAL.sub(MASK, text)


def _redaction_filter(record: Any) -> bool:
    # loguru 的 Record 类型未对外导出, 这里按 duck typing 处理
    record["message"] = redact(record["message"])
    return True


def setup_logging(
    level: str = "INFO",
    *,
    log_file: Path | None = None,
    colorize: bool | None = None,
    account: str | None = None,
) -> None:
    """初始化日志. 重复调用会先移除已有 handler."""
    logger.remove()
    # 账户字段用于区分多账户日志; 未指定时占位, 保证格式统一
    logger.configure(extra={"account": account or "-"})
    logger.add(
        sys.stderr,
        level=level.upper(),
        format=_FORMAT,
        filter=_redaction_filter,
        colorize=colorize,
    )
    if log_file is not None:
        try:
            log_file.parent.mkdir(parents=True, exist_ok=True)
            logger.add(
                log_file,
                level=level.upper(),
                format=_FORMAT,
                filter=_redaction_filter,
                encoding="utf-8",
                rotation="10 MB",
                retention=5,
                enqueue=False,
            )
        except OSError as exc:
            # 日志目录不可写时退回控制台, 不影响主流程
            logger.warning("日志文件不可写, 仅输出到控制台: {} ({})", log_file, exc)


def get_logger():
    """获取全局 logger, 便于统一替换实现."""
    return logger
