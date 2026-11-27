"""Stateless signed access tokens (itsdangerous, no server-side storage)."""
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from .config import get_settings

_SALT = "tob-auth-access-token"


class TokenError(Exception):
    """Raised when an access token is missing, invalid or expired."""


def _serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(get_settings().token_secret, salt=_SALT)


def create_access_token(account: str) -> str:
    return _serializer().dumps({"account": account})


def parse_access_token(token: str) -> str:
    """Return the account embedded in a valid token; raise on expiry/tampering."""
    max_age = get_settings().token_expire_seconds
    try:
        payload = _serializer().loads(token, max_age=max_age)
    except SignatureExpired as exc:
        raise TokenError("登录已过期，请重新登录") from exc
    except BadSignature as exc:
        raise TokenError("无效的登录凭证") from exc
    account = payload.get("account") if isinstance(payload, dict) else None
    if not account:
        raise TokenError("无效的登录凭证")
    return account
