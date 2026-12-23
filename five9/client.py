import logging
import os
import threading
import time
from collections.abc import Callable

import requests
from getpass import getpass
from pathlib import Path

from .auth import ClientCredentials, REGION_URLS
from .official import OfficialApi
from .resources import ResourceManager, check_response
from .unofficial import UnofficialApi
from .models import (
    Campaign,
    CampaignManager,
    CampaignProfile,
    Schedule,
    Script,
    User,
    UserManager,
    UserProfileManager,
    Skill,
    Disposition,
    Variable,
    VariableGroup,
    AgentGroup,
    Permission,
    Tag,
    DomainSettings,
    acl_managers,
    agent_session_managers,
    auth_profile_managers,
    lists_managers,
    messaging_managers,
    misc_managers,
    routing_managers,
)


logger = logging.getLogger(__name__)

AUTH_TOKEN_PATH = Path(__file__).resolve().parent.parent / "auth.token"
DEFAULT_API_HOST = "https://api.prod.us.five9.net"


class RateLimitedSession(requests.Session):
    """Session with request throttling and an optional one-time 401 retry."""

    _lock = threading.Lock()
    _reauth_lock = threading.Lock()
    _last_request_monotonic = 0.0

    def __init__(self, min_request_interval: float = 0.3):
        super().__init__()
        self.min_request_interval = max(0.0, float(min_request_interval))
        self.reauthenticate: Callable[[], str] | None = None
        self.token_provider: ClientCredentials | None = None

    def request(self, method, url, **kwargs):
        reauth_attempted = kwargs.pop("_reauth_attempted", False)
        interval = self.min_request_interval
        if interval > 0:
            with type(self)._lock:
                now = time.monotonic()
                elapsed = now - type(self)._last_request_monotonic
                wait = interval - elapsed
                if wait > 0:
                    time.sleep(wait)
                    now = time.monotonic()
                type(self)._last_request_monotonic = now

        sent = None
        if self.token_provider:
            # Refreshes shortly before expiry; otherwise returns the cached token.
            sent = self.headers["Authorization"] = self.token_provider.header()

        response = super().request(method, url, **kwargs)
        retryable = self.token_provider or self.reauthenticate
        if response.status_code != 401 or reauth_attempted or not retryable:
            return response

        response.close()
        with type(self)._reauth_lock:
            if self.token_provider:
                auth_header = self.token_provider.header(stale=sent)
            else:
                auth_header = self.reauthenticate()
            self.headers["Authorization"] = auth_header

        request_headers = kwargs.get("headers")
        if request_headers and "Authorization" in request_headers:
            kwargs["headers"] = dict(request_headers)
            kwargs["headers"]["Authorization"] = auth_header

        return self.request(method, url, _reauth_attempted=True, **kwargs)


class Five9AdminClient:
    """Client for the Five9 Cloud REST APIs.

    Three surfaces:

    * ``client.official.<service>.<operation>()``: every documented operation,
      generated from ``official_documentation/``.
    * ``client.<resource>`` (``client.campaigns``, ``client.users`` ...): a
      resource-oriented layer over documented endpoints only.
    * ``client.unofficial``: endpoints inferred from HAR captures.

    Enforces a class-level minimum interval between authenticated API requests.
    """

    def __init__(
        self,
        domain_id: str,
        auth_header: str | None = None,
        api_url: str = DEFAULT_API_HOST,
        min_request_interval: float = 0.3,
    ):
        self.domain_id = domain_id
        self.api_url = api_url.rstrip("/")
        self.session = RateLimitedSession(min_request_interval=min_request_interval)
        self._reauth_username: str | None = None
        self._reauth_password: str | None = None
        self._reauth_api_host: str | None = None
        self._reauth_rejected: Exception | None = None

        if auth_header is None:
            auth_header = self._load_auth_token()

        self.session.headers.update({
            "Authorization": auth_header,
            "Content-Type": "application/json",
            "Accept": "application/json",
        })

        self.official = OfficialApi(self)
        self.unofficial = UnofficialApi(self)

        # Initialize resource managers
        self.campaigns = CampaignManager(self)
        self.campaign_schedules = ResourceManager(
            self, "/campaigns/v1/domains/{domain_id}/schedules", Schedule
        )
        self.scripts = ResourceManager(
            self, "/campaigns/v1/domains/{domain_id}/scripts", Script
        )
        self.campaign_profiles = ResourceManager(
            self, "/campaigns/v1/domains/{domain_id}/campaign-profiles", CampaignProfile
        )
        self.users = UserManager(self)
        self.user_profiles = UserProfileManager(self)
        self.skills = ResourceManager(
            self, "/skills/v1/domains/{domain_id}/skills", Skill
        )
        self.dispositions = ResourceManager(
            self, "/interactions/v1/domains/{domain_id}/dispositions", Disposition
        )
        self.variable_groups = ResourceManager(
            self, "/interactions/v1/domains/{domain_id}/variable-groups", VariableGroup
        )
        self.variables = ResourceManager(
            self, "/interactions/v1/domains/{domain_id}/variables", Variable
        )
        self.system_variables = ResourceManager(
            self, "/interactions/v1/domains/{domain_id}/system-variables"
        )  # GET /{variableTypeSystemId}
        self.agent_groups = ResourceManager(
            self, "/agent-groups/v1/domains/{domain_id}/agent-groups", AgentGroup
        )

        # Each factory returns
        # {attribute_name: manager}; ``tags``, ``permissions`` and ``roles``
        # (ACL) come from here too.
        self.settings = DomainSettings(self)
        for factory in (
            acl_managers,
            agent_session_managers,
            auth_profile_managers,
            lists_managers,
            messaging_managers,
            misc_managers,
            routing_managers,
        ):
            for name, manager in factory(self).items():
                setattr(self, name, manager)

    @classmethod
    def from_client_credentials(
        cls,
        consumer_key: str | None = None,
        consumer_secret: str | None = None,
        domain_id: str | None = None,
        base_url: str | None = None,
        min_request_interval: float = 0.3,
    ):
        """Authenticate with "API Access Controlled Credentials" (OAuth 2.0).

        This is Five9's supported method for API access. Arguments left as
        ``None`` come from ``FIVE9_CONSUMER_KEY``, ``FIVE9_CONSUMER_SECRET``,
        ``FIVE9_DOMAIN_ID`` and ``FIVE9_API_URL``; a missing key or secret is
        prompted for.

        Args:
            domain_id: Required; the token response does not include it.
            base_url: A region key (``us``, ``us-alpha``, ``ca``, ``eu``,
                ``in``, ``uk``) or a URL. Defaults to the US region.
        """
        domain_id = domain_id or os.environ.get("FIVE9_DOMAIN_ID")
        if not domain_id:
            raise ValueError("domain_id is required (argument or FIVE9_DOMAIN_ID)")
        base_url = base_url or os.environ.get("FIVE9_API_URL") or DEFAULT_API_HOST
        base_url = REGION_URLS.get(base_url.lower(), base_url).rstrip("/")
        consumer_key = (
            consumer_key or os.environ.get("FIVE9_CONSUMER_KEY")
            or input("Five9 consumer key: ").strip()
        )
        consumer_secret = (
            consumer_secret or os.environ.get("FIVE9_CONSUMER_SECRET")
            or getpass("Five9 consumer secret: ")
        )

        credentials = ClientCredentials(consumer_key, consumer_secret, base_url)
        instance = cls(
            domain_id=domain_id,
            auth_header=credentials.header(),  # fail now if rejected
            api_url=base_url,
            min_request_interval=min_request_interval,
        )
        instance.session.token_provider = credentials
        return instance

    @classmethod
    def from_credentials(
        cls,
        username: str | None = None,
        password: str | None = None,
        api_host: str | None = None,
        min_request_interval: float = 0.3,
    ):
        """Create a client by logging in with username/password.

        Uses unofficial Admin Console endpoints; prefer
        :meth:`from_client_credentials`.

        Prompts interactively for any credentials not provided.
        Automatically detects domain_id and service API URL via
        whoami + get_domain.

        Args:
            min_request_interval: Minimum seconds between authenticated requests.
        """
        if api_host is None:
            api_host = input(f"API host [{DEFAULT_API_HOST}]: ").strip() or DEFAULT_API_HOST
        if username is None:
            username = input("Five9 username: ")
        if password is None:
            password = getpass("Five9 password: ")

        login_resp = cls.login(username, password, api_host=api_host)
        auth_header = f"{login_resp['token_type']} {login_resp['access_token']}"

        # Bootstrap with the auth host; we'll resolve the real service URL next
        instance = cls(
            domain_id="0",
            auth_header=auth_header,
            api_url=api_host,
            min_request_interval=min_request_interval,
        )
        instance._reauth_username = username
        instance._reauth_password = password
        instance._reauth_api_host = api_host
        instance.session.reauthenticate = instance._reauthenticate

        # Detect domain from whoami
        user_info = instance.unofficial.whoami()
        instance.domain_id = user_info["domainId"]
        logger.info(f"Logged in as {user_info['username']}")
        logger.info(f"Domain ID: {instance.domain_id}")

        # Resolve the service API URL from domain info
        domain_info = instance.unofficial.get_domain()
        service_endpoint = instance._get_domain_endpoint(domain_info, "service.api")
        if service_endpoint:
            instance.api_url = service_endpoint.rstrip("/")
            logger.info(f"Service API: {instance.api_url}")

        return instance

    def _reauthenticate(self) -> str:
        """Refresh credentials after an authenticated request returns 401."""
        if not all(
            (self._reauth_username, self._reauth_password, self._reauth_api_host)
        ):
            raise RuntimeError("Re-authentication credentials are not configured")
        if self._reauth_rejected:  # repeating a bad password can lock the account
            raise self._reauth_rejected
        logger.warning("Authentication expired; logging in again and retrying request")
        try:
            login_resp = self.login(
                self._reauth_username,
                self._reauth_password,
                api_host=self._reauth_api_host,
            )
        except requests.HTTPError as exc:
            if exc.response is not None and exc.response.status_code in (400, 401, 403):
                self._reauth_rejected = exc
            raise
        logger.info("Re-authentication succeeded")
        return f"{login_resp['token_type']} {login_resp['access_token']}"

    @staticmethod
    def _load_auth_token() -> str:
        if not AUTH_TOKEN_PATH.exists():
            raise FileNotFoundError(
                f"Auth token file not found at {AUTH_TOKEN_PATH}. "
                "Create this file with your Authorization header value "
                "(e.g. 'Bearer <token>').\n"
                "Alternatively, use Five9AdminClient.from_credentials() to log in."
            )
        return AUTH_TOKEN_PATH.read_text().strip()

    def _url(self, path: str) -> str:
        """Join a service path onto the API host; absolute URLs pass through
        (the official ``paging.next`` links are full URLs)."""
        if path.startswith(("http://", "https://")):
            return path
        return f"{self.api_url}{path}"

    @staticmethod
    def login(username: str, password: str, api_host: str = DEFAULT_API_HOST) -> dict:
        """Unofficial: POST /cloudauthsvcs/v1/admin/login."""
        resp = requests.post(
            f"{api_host}/cloudauthsvcs/v1/admin/login",
            json={"userName": username, "password": password},
            headers={"Content-Type": "application/json"},
        )
        check_response(resp)
        return resp.json()

    # -- Helper Methods -----------------------------------------------

    @staticmethod
    def _get_domain_endpoint(domain_info: dict, endpoint_name: str) -> str | None:
        """Extract a URL from the domain endpoints list by name."""
        for ep in domain_info.get("endpoints", []):
            if ep.get("name") == endpoint_name:
                return ep.get("url")
        return None
