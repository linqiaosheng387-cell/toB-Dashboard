"""Server-side Lagride upstream client.

The dashboard's corporate allocation balance is not in the local database; it
comes from the Lagride admin backend. The browser cannot call it directly due
to CORS and the login flow, so the backend does it once per daily sync.

Login is reproduced exactly like the upstream frontend:
- POST /login/v1/complex as an urlencoded form
- fields: phone = "#account_" + account, smsCode = "1",
  password = CryptoJS AES-128-CBC (PKCS7, base64 output)
The AES key/IV are fixed constants shipped in the upstream JavaScript; the
user's real password is read from the shared port/.env and never hard-coded.
"""
import base64

import requests
from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from management.app.core.config import DashboardSettings, get_dashboard_settings

# CryptoJS-compatible AES-128-CBC constants (public in the upstream bundle).
_AES_KEY = bytes.fromhex("8ddbe7bf31d2ee7409bbbc0914544f14")
_AES_IV = bytes.fromhex("23d0b79ce1931380a3916ca20070cf12")
_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 Chrome/145.0.0.0 Safari/537.36"
)
_TIMEOUT = 30


def encrypt_password(plain_password: str) -> str:
    """Return the CryptoJS-compatible AES-128-CBC base64 ciphertext."""
    padder = padding.PKCS7(128).padder()
    padded = padder.update(plain_password.encode("utf-8")) + padder.finalize()
    encryptor = Cipher(
        algorithms.AES(_AES_KEY), modes.CBC(_AES_IV)
    ).encryptor()
    ciphertext = encryptor.update(padded) + encryptor.finalize()
    return base64.b64encode(ciphertext).decode("ascii")


class LagrideClient:
    """Thin client that logs in once and returns the company info list."""

    def __init__(self, settings: DashboardSettings | None = None):
        self._settings = settings or get_dashboard_settings()
        self._http = requests.Session()

    def _common_headers(self) -> dict:
        return {
            "user-agent": _USER_AGENT,
            "local-language": "zh",
            "module": self._settings.lagride_module,
            "comm_header": self._settings.lagride_comm_header,
            "origin": self._settings.lagride_web_origin,
            "referer": self._settings.lagride_web_origin + "/",
        }

    def login(self) -> None:
        """Authenticate and keep the session cookies on the requests session."""
        settings = self._settings
        form = {
            "password": encrypt_password(settings.lagride_password),
            "phone": f"#account_{settings.lagride_account}",
            "smsCode": "1",
        }
        response = self._http.post(
            settings.lagride_base_url + "/login/v1/complex",
            data=form,
            headers={
                **self._common_headers(),
                "content-type": "application/x-www-form-urlencoded",
            },
            timeout=_TIMEOUT,
        )
        body = response.json()
        if body.get("code") != 0:
            raise RuntimeError(
                f"Lagride login failed: {body.get('message') or body}"
            )

    def list_company_info(self) -> list[dict]:
        """Return all company info rows (one upstream call)."""
        settings = self._settings
        response = self._http.post(
            settings.lagride_base_url + "/qiuser/companyInfo/list",
            json={"pageNo": 1, "pageSize": 100},
            headers={
                **self._common_headers(),
                "content-type": "application/json",
            },
            timeout=_TIMEOUT,
        )
        body = response.json()
        if body.get("code") != 0:
            raise RuntimeError(
                f"Lagride company list failed: {body.get('message') or body}"
            )
        return body["data"]["data"]

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> "LagrideClient":
        return self

    def __exit__(self, *exc) -> None:
        self.close()
