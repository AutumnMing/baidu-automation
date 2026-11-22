"""Bearer 访问令牌校验."""

from __future__ import annotations

import secrets

from fastapi import HTTPException, Request, status


def verify_token(request: Request) -> None:
    """校验 `Authorization: Bearer <BD_SERVER_TOKEN>`."""
    expected = request.app.state.settings.require_server_token()
    header = request.headers.get("authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not secrets.compare_digest(token, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="无效的访问令牌",
            headers={"WWW-Authenticate": "Bearer"},
        )
