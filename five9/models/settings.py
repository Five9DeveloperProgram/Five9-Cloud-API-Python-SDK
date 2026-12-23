"""Domain-level singleton settings, exposed as ``client.settings``.

Each attribute is a :class:`SingleResourceAccessor` (``.get()`` / ``.update(body)``)
or, for read-only lists, a :class:`SubResourceManager`.
"""

from typing import TYPE_CHECKING
from ..resources import SubCollection

if TYPE_CHECKING:
    from ..client import Five9AdminClient


def _single(svc: str, path: str) -> SubCollection:
    return SubCollection(f"/{svc}/v1/domains/{{domain_id}}/{path}", single=True)


class DomainSettings:
    """Singleton configuration objects scoped to the domain."""

    # campaigns-api
    campaigns = _single("campaigns", "domain-settings")  # GET only
    email_notifications = _single("campaigns", "email-notification-settings")
    internal_calls = _single("campaigns", "internal-calls-settings")

    # agent-sessions-api
    campaign_session_settings = _single("agent-sessions", "campaigns/session-settings")
    call_logging = _single("agent-sessions", "call-logging")
    client_settings = _single("agent-sessions", "client-settings")
    agent_sessions = _single("agent-sessions", "domain-settings")
    reason_code_domain_status = _single("agent-sessions", "reason-codes/domain-status")

    # dialer-api
    utilization = _single("dialer", "utilization-settings")
    campaigns_prioritization = _single("dialer", "campaigns-prioritization")

    # lists service
    timezone_lookup = _single("lists", "timezone-lookup")
    region_lookup = _single("lists", "region-lookup")

    # acl-api
    allowed_cors_origins = _single("acl", "allowed-cors-origins")

    # auth-profiles-api
    certificates = _single("auth-profiles", "certificates-settings")

    # reference data
    states_or_provinces = SubCollection("/lists/v1/domains/{domain_id}/states-or-provinces")
    country_codes = SubCollection("/lists/v1/country-codes")  # not domain scoped
    jwks = SubCollection("/auth-profiles/v1/public/oauth2/jwks", single=True)

    def __init__(self, client: "Five9AdminClient"):
        self._client = client
