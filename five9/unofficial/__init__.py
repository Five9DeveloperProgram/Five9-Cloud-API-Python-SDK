"""Unofficial endpoints, as ``client.unofficial``.

Everything here was inferred from HAR captures of the Admin Console, or is a
path an official spec lists without any operation. Five9 does not support these
for API access: they can change without notice, and they may reject OAuth
client-credentials tokens.

Do not add anything here that an official spec documents, and do not add
undocumented endpoints anywhere else in ``five9/``.
"""

from typing import Optional

from ..models.campaign import CampaignProfile
from ..models.user import UserProfile
from ..resources import (
    ResourceManager, SingleResourceAccessor, SubResourceManager, check_response,
)
from .ani import AniGroup, AniSettingsAccessor


class _Service:
    def __init__(self, client):
        self._client = client

    def _path(self, template: str, **values) -> str:
        return template.format(domain_id=self._client.domain_id, **values)

    def _single(self, template: str, **values) -> SingleResourceAccessor:
        return SingleResourceAccessor(self._client, self._path(template, **values))

    def _sub(self, template: str, **values) -> SubResourceManager:
        return SubResourceManager(self._client, self._path(template, **values))

    def _post(self, template: str, payload=None, **values):
        resp = self._client.session.post(
            self._client._url(self._path(template, **values)), json=payload
        )
        check_response(resp)
        return resp.json() if resp.content else None

    def _get(self, template: str, **values) -> dict:
        return self._single(template, **values).get()


# -- campaign profiles ----------------------------------------------------


class CampaignProfileDetail(CampaignProfile):
    """A campaign profile with its layout and fields (``contacts/v1``)."""

    # True for items from ``list()``, which carry no layout or fields.
    _summary = False

    @property
    def ani_settings(self) -> AniSettingsAccessor:
        """This profile's ANI group and default ANIs (``routes/v1``)."""
        path = (
            f"/routes/v1/domains/{self._client.domain_id}"
            f"/campaign-profiles/{self.id}/ani-settings"
        )
        return AniSettingsAccessor(self._client, path)

    def save(self) -> "CampaignProfileDetail":
        return self.update()

    def update(self, payload: Optional[dict] = None) -> "CampaignProfileDetail":
        """Full-object PUT of the detail; defaults to the current data."""
        if payload is None and self._summary:
            raise RuntimeError(
                "this is a list summary; saving it would erase the layout. "
                "Load it with campaign_profiles.get(id) first"
            )
        path = (
            f"/contacts/v1/domains/{self._client.domain_id}"
            f"/campaign-profiles/{self.id}"
        )
        resp = self._client.session.put(self._client._url(path), json=payload or self._data)
        check_response(resp)
        self._data = resp.json()
        self._summary = False
        return self


class CampaignProfiles(ResourceManager):
    """Lists through the official endpoint; reads and writes the full detail."""

    def __init__(self, client):
        super().__init__(
            client,
            "/campaigns/v1/domains/{domain_id}/campaign-profiles",
            CampaignProfileDetail,
        )

    def iter(self, *args, **params):
        for profile in super().iter(*args, **params):
            profile._summary = True
            yield profile

    def get(self, profile_id: str) -> CampaignProfileDetail:
        path = f"/contacts/v1/domains/{self._client.domain_id}/campaign-profiles/{profile_id}"
        resp = self._client.session.get(self._client._url(path))
        check_response(resp)
        return CampaignProfileDetail(self._client, resp.json())


# -- per-resource extras --------------------------------------------------


class Campaigns(_Service):
    def recording_settings(self, campaign_id) -> SingleResourceAccessor:
        return self._single(
            "/recordings/v1/domains/{domain_id}/campaigns/{id}/recording-settings",
            id=campaign_id,
        )

    def worksheet(self, campaign_id) -> SingleResourceAccessor:
        return self._single(
            "/skills/v1/domains/{domain_id}/campaigns/{id}/worksheet", id=campaign_id
        )

    def disposition_behavior(self, disposition) -> SingleResourceAccessor:
        """Read/write a :class:`~five9.models.CampaignDisposition`'s behaviour.

        Only the ``GET`` is officially documented.
        """
        return SingleResourceAccessor(
            self._client, f"{disposition['uri']}/disposition-type"
        )


class Users(_Service):
    _BASE = "/users/v1/domains/{domain_id}/users/{id}"

    def numbers(self, user_uid) -> list:
        return self._sub(f"{self._BASE}/numbers", id=user_uid).list()

    def tags(self, user_uid) -> list:
        return self._sub(f"{self._BASE}/tags", id=user_uid).list()

    def media_types(self, user_uid) -> list:
        return self._sub(
            "/skills/v1/domains/{domain_id}/users/{id}/media-types", id=user_uid
        ).list()

    def recording_settings(self, user_uid) -> SingleResourceAccessor:
        return self._single(
            "/calls/v1/domains/{domain_id}/users/{id}/recording-settings", id=user_uid
        )

    def voicemail_email_settings(self, user_uid) -> SingleResourceAccessor:
        return self._single(
            "/voicemails/v1/domains/{domain_id}/users/{id}"
            "/voicemail-notification-settings/email",
            id=user_uid,
        )

    def security_events(self, user_uid=None) -> list:
        """MFA and password status per user, optionally for one user."""
        params = {} if user_uid is None else {"userUID": user_uid}
        return self._sub(
            "/users/v1/domains/{domain_id}/security-events"
        ).list(**params)

    def mfa_policy(self) -> dict:
        """The domain's multi-factor authentication policy."""
        return self._get("/users/v1/domains/{domain_id}/mfa/policy")

    def skill_sets(self, user_uid) -> list:
        return self._sub(
            "/skills/v1/domains/{domain_id}/users/{id}/skill-sets", id=user_uid
        ).list()

    def media_type_sets(self, user_uid) -> list:
        return self._sub(
            "/skills/v1/domains/{domain_id}/users/{id}/media-type-sets", id=user_uid
        ).list()

    def voicemail_greeting(self, user_uid) -> dict:
        """Raises a 404 :class:`~five9.resources.Five9APIError` in the only
        capture, so the response shape is unknown."""
        return self._get(
            "/prompts/v1/domains/{domain_id}/users/{id}/voicemail-greeting", id=user_uid
        )

    def digital_settings(self, user_uid) -> dict:
        """Chat name and welcome/goodbye messages."""
        return self._get(
            "/digital-config-svc/v1/domains/{domain_id}/users/{id}", id=user_uid
        )


class UserProfiles(_Service):
    def get(self, user_profile_id) -> UserProfile:
        """``GET /user-profiles/{id}`` (the spec only documents PUT and DELETE)."""
        return ResourceManager(
            self._client, "/users/v1/domains/{domain_id}/user-profiles", UserProfile
        ).get(user_profile_id)

    def skills(self, user_profile_id) -> SubResourceManager:
        return self._sub(
            "/skills/v1/domains/{domain_id}/user-profiles/{id}/skills", id=user_profile_id
        )

    def media_types(self, user_profile_id) -> SubResourceManager:
        return self._sub(
            "/skills/v1/domains/{domain_id}/user-profiles/{id}/media-types",
            id=user_profile_id,
        )


class Skills(_Service):
    """Skill paths the skills spec lists without operations, or omits."""

    _BASE = "/skills/v1/domains/{domain_id}"

    def tags(self, skill_id) -> SubResourceManager:
        return self._sub(f"{self._BASE}/skills/{{id}}/tags", id=skill_id)

    def messages(self, skill_id) -> SubResourceManager:
        return self._sub(f"{self._BASE}/skills/{{id}}/messages", id=skill_id)

    def users(self, skill_id) -> SubResourceManager:
        return self._sub(f"{self._BASE}/skills/{{id}}/users", id=skill_id)

    def media_types(self) -> SubResourceManager:
        return self._sub(f"{self._BASE}/media-types")

    def media_type_sets(self) -> list:
        return self._sub(f"{self._BASE}/media-type-sets").list()

    def skill_sets(self, **params) -> list:
        """All skill sets; the Admin Console also sends ``skillSetId``."""
        return self._sub(f"{self._BASE}/skill-sets").list(**params)

    def skill_set_skills(self, skill_set_id, **params) -> list:
        """The skills (with levels) in one skill set."""
        return self._sub(
            f"{self._BASE}/skill-sets/{{id}}/skills", id=skill_set_id
        ).list(**params)

    @property
    def skill_settings(self) -> SingleResourceAccessor:
        return self._single(f"{self._BASE}/skill-settings")

    @property
    def state_settings(self) -> SingleResourceAccessor:
        return self._single(f"{self._BASE}/state-settings")


class DataTables(_Service):
    """Data-table paths the data-tables spec lists without operations."""

    _BASE = "/data-tables/v1/domains/{domain_id}/data-tables"

    def tags(self, data_table_id) -> SubResourceManager:
        return self._sub(f"{self._BASE}/{{id}}/tags", id=data_table_id)

    def attribute_tags(self, data_table_id, attribute_id) -> SubResourceManager:
        return self._sub(
            f"{self._BASE}/{{id}}/attributes/{{attribute_id}}/tags",
            id=data_table_id, attribute_id=attribute_id,
        )

    def update_attribute_sort_order(self, data_table_id, payload=None):
        return self._post(
            f"{self._BASE}/{{id}}/attributes:update-sort-order", payload, id=data_table_id
        )

    def refresh_cache(self, data_table_id):
        return self._post(f"{self._BASE}/{{id}}:refresh-cache", id=data_table_id)

    def composite_filters(self, data_table_id, query_id) -> SubResourceManager:
        return self._sub(
            f"{self._BASE}/{{id}}/queries/{{query_id}}/query-composite-filters",
            id=data_table_id, query_id=query_id,
        )

    def property_filters(self, data_table_id, query_id, composite_filter_id) -> SubResourceManager:
        return self._sub(
            f"{self._BASE}/{{id}}/queries/{{query_id}}/query-composite-filters"
            "/{filter_id}/query-property-filters",
            id=data_table_id, query_id=query_id, filter_id=composite_filter_id,
        )

    def entitlements(self) -> dict:
        return self._single(f"{self._BASE}/entitlements").get()

    def revoke_credential(self, credential_id):
        return self._post(
            f"{self._BASE}/entitlements/credentials/{{id}}:revoke", id=credential_id
        )

    def update_auth_profile(self, payload: dict):
        return self._post(
            f"{self._BASE}/entitlements/auth-profiles:update-auth-profile", payload
        )


# -- entry point ----------------------------------------------------------


class UnofficialApi:
    def __init__(self, client):
        self._client = client
        self.ani_groups = ResourceManager(
            client, "/routes/v1/domains/{domain_id}/ani-groups", AniGroup
        )
        self.campaign_profiles = CampaignProfiles(client)
        self.campaigns = Campaigns(client)
        self.users = Users(client)
        self.user_profiles = UserProfiles(client)
        self.skills = Skills(client)
        self.data_tables = DataTables(client)
        self.phone_numbers = ResourceManager(
            client, "/numbers-svc/v1/domains/{domain_id}/phone-numbers"
        )
        self.speed_dials = ResourceManager(
            client, "/users/v1/domains/{domain_id}/speed-dials"
        )
        self.security_logs = ResourceManager(
            client, "/config-audit/v1/domains/{domain_id}/security-logs"
        )

    def whoami(self) -> dict:
        """GET /users/v1/users/whoami."""
        resp = self._client.session.get(self._client._url("/users/v1/users/whoami"))
        check_response(resp)
        return resp.json()

    def prompts(self, **params) -> list:
        """IVR prompts (system and custom)."""
        return SubResourceManager(
            self._client, f"/prompts/v1/domains/{self._client.domain_id}/prompts"
        ).list(**params)

    def verint_packages(self) -> dict:
        """The domain's WFO (Verint) package settings."""
        resp = self._client.session.get(self._client._url(
            f"/wfo-verint-config/v1/domains/{self._client.domain_id}/verint-packages"
        ))
        check_response(resp)
        return resp.json()

    def get_domain(self, domain_id: str | None = None) -> dict:
        """GET /domains/v1/domains/{domain_id}."""
        did = domain_id or self._client.domain_id
        resp = self._client.session.get(self._client._url(f"/domains/v1/domains/{did}"))
        check_response(resp)
        return resp.json()
