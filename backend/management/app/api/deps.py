"""Shared API dependencies for bearer-token authentication."""
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from ..core.tokens import TokenError, parse_access_token
from ..services.errors import ServiceError

_bearer = HTTPBearer(auto_error=False)


def require_account(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> str:
    """Validate the bearer token and return the authenticated account name."""
    if credentials is None:
        raise ServiceError("缺少登录凭证，请重新登录", 401)
    try:
        return parse_access_token(credentials.credentials)
    except TokenError as exc:
        raise ServiceError(str(exc), 401) from exc
