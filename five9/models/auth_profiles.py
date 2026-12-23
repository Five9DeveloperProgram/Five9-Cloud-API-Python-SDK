"""Auth-profiles resources (official: auth-profiles-api)."""

from typing import TYPE_CHECKING
from ..resources import Resource, ResourceManager

if TYPE_CHECKING:
    from ..client import Five9AdminClient

_BASE = "/auth-profiles/v1/domains/{domain_id}"


class AuthProfile(Resource):
    """An authentication profile used by connectors/integrations."""

    _id_field = "authProfileId"

    def test(self, payload: dict | None = None):
        """POST /auth-profiles/{id}:test."""
        return self.action("test", payload=payload)


class AuthorizationServer(Resource):
    """An OAuth authorization server (no delete in the official API)."""

    _id_field = "authorizationServerId"


class Certificate(Resource):
    """A certificate (no update in the official API)."""

    _id_field = "certificateId"


class Brand(Resource):
    """A brand (e.g. a messaging brand)."""

    _id_field = "brandId"

    def authorize(self, payload: dict | None = None):
        """POST /brands/{id}:authorize."""
        return self.action("authorize", payload=payload)


class Connection(Resource):
    """A connection with a managed lifecycle."""

    _id_field = "connectionId"

    def activate(self):
        return self.action("activate")

    def deactivate(self):
        return self.action("deactivate")

    def deploy(self):
        return self.action("deploy")

    def undeploy(self):
        return self.action("undeploy")

    def check_health(self):
        return self.action("check-health")

    def submit_health_report(self, payload: dict):
        return self.action("submit-health-report", payload=payload)

    def setup_web_auth_prompt(self, payload: dict | None = None):
        return self.action("setup-web-auth-prompt", payload=payload)


def auth_profile_managers(client: "Five9AdminClient") -> dict:
    return {
        "auth_profiles": ResourceManager(client, f"{_BASE}/auth-profiles", AuthProfile),
        "authorization_servers": ResourceManager(
            client, f"{_BASE}/authorization-servers", AuthorizationServer
        ),
        "certificates": ResourceManager(client, f"{_BASE}/certificates", Certificate),
        "brands": ResourceManager(client, f"{_BASE}/brands", Brand),
        "connections": ResourceManager(client, f"{_BASE}/connections", Connection),
    }
