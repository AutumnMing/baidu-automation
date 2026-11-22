"""本地 HTTP 服务.

仅在使用 `pip install -e ".[server]"` 后可用; 主包不依赖 FastAPI.
"""

from __future__ import annotations

from baidu_automation.server.app import create_app

__all__ = ["create_app"]
