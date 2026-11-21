"""全局常量与固定配置键."""

from __future__ import annotations

from pathlib import Path

# 项目与命令行
APP_NAME = "baidu-automation"
CLI_NAME = "bd"
DESCRIPTION = "百度网盘自动化 CLI"

# 仓库根目录: core/ -> baidu_automation/ -> src/ -> 仓库根
REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_CONFIG_FILE = REPO_ROOT / "config" / "default.toml"

# 开放平台域名
OAUTH_BASE = "https://openapi.baidu.com/oauth/2.0"
PAN_BASE = "https://pan.baidu.com"
PCS_BASE = "https://d.pcs.baidu.com"

# OAuth
DEFAULT_SCOPE = "basic,netdisk"
DEVICE_CODE_PATH = "/device/code"
TOKEN_PATH = "/token"
TOKEN_GRANT_DEVICE = "device_token"
TOKEN_GRANT_CODE = "authorization_code"
TOKEN_GRANT_REFRESH = "refresh_token"
DEVICE_POLL_MIN_INTERVAL = 5

# 网盘文件接口
APP_DIR_TEMPLATE = "/apps/{app_name}"
USER_AGENT = "pan.baidu.com"
API_TIMEOUT = 30.0

# 环境变量前缀, 对应 BD_APP_KEY / BD_APP_SECRET 等
ENV_PREFIX = "BD_"

# 账户(profile)相关
DEFAULT_ACCOUNT = "default"
PROFILES_DIR_NAME = "profiles"
ACTIVE_PROFILE_FILE = "active_profile"
# 账户别名限制: 小写字母或数字开头, 其后只允许小写字母、数字、下划线与连字符
ACCOUNT_ALIAS_PATTERN = r"^[a-z0-9][a-z0-9_-]{0,31}$"

# 日志脱敏: 需要遮蔽的键名
SENSITIVE_KEYS = (
    "access_token",
    "refresh_token",
    "client_secret",
    "app_secret",
    "secret_key",
    "session_secret",
    "sign",
    "bduss",
)
