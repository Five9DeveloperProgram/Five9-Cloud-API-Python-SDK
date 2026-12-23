"""OAuth 2.0 client credentials ("API Access Control") authentication.

Create a consumer key and secret in the Admin Console under API Access
Control, then use :meth:`five9.Five9AdminClient.from_client_credentials`.
This is the only authorization method Five9 supports for new API access.
"""

import logging
import threading
import time

import requests

from .resources import check_response

logger = logging.getLogger(__name__)

TOKEN_PATH = "/oauth2/v1/token"

REGION_URLS = {
    "us": "https://api.prod.us.five9.net",
    "us-alpha": "https://api.alpha.us.five9.net",
    "ca": "https://api.prod.ca.five9.net",
    "eu": "https://api.prod.eu.five9.net",
    "in": "https://api.prod.in.five9.net",
    "uk": "https://api.prod.uk.five9.net",
}

# Request a new token this long before the current one expires.
REFRESH_MARGIN_SECONDS = 300


class ClientCredentials:
    """Fetches, caches and refreshes a bearer token. Thread safe.

    A rejected key/secret is remembered and not retried, because repeated
    failed attempts can lock the account.
    """

    def __init__(self, consumer_key: str, consumer_secret: str, base_url: str,
                 timeout: float = 30.0):
        if not consumer_key or not consumer_secret:
            raise ValueError("consumer_key and consumer_secret are required")
        self._key = consumer_key
        self._secret = consumer_secret
        self.token_url = f"{base_url.rstrip('/')}{TOKEN_PATH}"
        self._timeout = timeout
        self._lock = threading.Lock()
        self._header: str | None = None
        self._refresh_at = 0.0
        self._rejected: Exception | None = None

    def __repr__(self) -> str:  # never expose the secret or token
        return f"<ClientCredentials {self.token_url}>"

    def header(self, stale: str | None = None) -> str:
        """The ``Authorization`` value to send.

        Pass the value a request just received a 401 with as ``stale`` to force
        a new token (unless another thread has already replaced it).
        """
        with self._lock:
            expired = time.monotonic() >= self._refresh_at
            if self._header is None or expired or self._header == stale:
                self._fetch()
            return self._header

    def _fetch(self) -> None:
        if self._rejected:
            raise self._rejected
        requested_at = time.monotonic()
        resp = requests.post(
            self.token_url,
            data={"grant_type": "client_credentials"},
            auth=(self._key, self._secret),  # Basic base64(key:secret)
            headers={"Accept": "application/json"},
            timeout=self._timeout,
        )
        try:
            check_response(resp)
        except requests.HTTPError as exc:
            if resp.status_code in (400, 401, 403):
                self._rejected = exc
            raise
        body = resp.json()
        lifetime = float(body["expires_in"])
        # Short-lived tokens refresh at half-life so they are still reused.
        margin = min(REFRESH_MARGIN_SECONDS, lifetime / 2)
        self._refresh_at = requested_at + lifetime - margin
        self._header = f"{body.get('token_type', 'Bearer')} {body['access_token']}"
        logger.info("Obtained access token (valid %.0f s)", lifetime)
