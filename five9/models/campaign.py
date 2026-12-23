"""Campaign and CampaignProfile resource classes."""

from typing import TYPE_CHECKING
from ..resources import (
    Resource, ResourceManager, SubCollection, SubResourceManager,
    SingleResourceAccessor, check_response,
)
from .disposition import CampaignDispositionManager

if TYPE_CHECKING:
    from ..client import Five9AdminClient


class Campaign(Resource):
    """A Five9 campaign resource."""

    _id_field = "campaignId"

    # -- campaigns-api (official) ----------------------------------------
    schedules = SubCollection(
        "/campaigns/v1/domains/{domain_id}/campaigns/{id}/schedules"
    )
    tag_assignments = SubCollection(
        "/campaigns/v1/domains/{domain_id}/campaigns/{id}/tags"
    )  # .add(tag_id) / .remove(tag_id)
    connector_assignments = SubCollection(
        "/campaigns/v1/domains/{domain_id}/campaigns/{id}/connectors"
    )  # .get/.add/.remove(connector_id)
    css = SubCollection(
        "/campaigns/v1/domains/{domain_id}/campaigns/{id}/css/current", single=True
    )
    default_css = SubCollection(
        "/campaigns/v1/domains/{domain_id}/campaigns/{id}/css/default", single=True
    )

    # -- dialer-api ------------------------------------------------------
    dialer_configuration = SubCollection(
        "/dialer/v1/domains/{domain_id}/campaigns/{id}/configuration", single=True
    )
    dialing_settings = SubCollection(
        "/dialer/v1/domains/{domain_id}/campaigns/{id}/dialing-settings", single=True
    )
    call_lists = SubCollection("/dialer/v1/domains/{domain_id}/campaigns/{id}/lists")

    # -- agent-sessions-api ----------------------------------------------
    acw_limits = SubCollection(
        "/agent-sessions/v1/domains/{domain_id}/campaigns/{id}/acw-limits", single=True
    )

    # -- opt-in/out ------------------------------------------------------
    keywords = SubCollection("/opt-in/v1/domains/{domain_id}/campaigns/{id}/keywords")
    consent_groups = SubCollection(
        "/opt-in/v1/domains/{domain_id}/campaigns/{id}/consent-groups"
    )

    # -- lists service: outbound config ----------------------------------
    timezone_lookup = SubCollection(
        "/lists/v1/domains/{domain_id}/campaigns/{id}/timezone-lookup", single=True
    )
    region_lookup = SubCollection(
        "/lists/v1/domains/{domain_id}/campaigns/{id}/region-lookup", single=True
    )
    disposition_schedules = SubCollection(
        "/lists/v1/domains/{domain_id}/campaigns/{id}/schedules"
    )  # CRUD; .item_action(id, "enable"|"disable"|"cancel"), .action("cancel")

    def _campaign_action(self, name: str, method: str = "PUT", payload=None):
        return self._client.campaigns.action(self.id, name, method=method, payload=payload)

    def start(self):
        """PUT /campaigns/{id}:start."""
        return self._campaign_action("start")

    def stop(self):
        """PUT /campaigns/{id}:stop (lets active calls finish)."""
        return self._campaign_action("stop")

    def force_stop(self):
        """PUT /campaigns/{id}:force-stop."""
        return self._campaign_action("force-stop")

    def reset(self):
        """PUT /campaigns/{id}:reset."""
        return self._campaign_action("reset")

    def reset_dispositions(self):
        """PUT /campaigns/{id}:reset-dispositions."""
        return self._campaign_action("reset-dispositions")

    def reset_dialing_list_positions(self):
        """PUT /campaigns/{id}:reset-dialing-list-positions."""
        return self._campaign_action("reset-dialing-list-positions")

    def reset_abandoned_call_rate(self):
        """PUT /campaigns/{id}:reset-abandoned-call-rate."""
        return self._campaign_action("reset-abandoned-call-rate")

    def start_ivr_debugger(self, payload: dict | None = None):
        """POST /campaigns/{id}/ivr-debugger:start."""
        return self._campaign_action_at("ivr-debugger", "start", payload)

    def restore_default_css(self):
        """POST /campaigns/{id}/css/current:restore-default."""
        return self.css.action("restore-default")

    def fast_update_dispositions(self, payload: dict):
        """POST lists/campaigns/{id}/dispositions:fast-update-inline (<=100)."""
        return self._lists_action("fast-update-inline", payload)

    def update_dispositions_remote(self, payload: dict):
        """POST lists/campaigns/{id}/dispositions:update-remote."""
        return self._lists_action("update-remote", payload)

    def _lists_action(self, name: str, payload: dict):
        url = self._client._url(
            f"/lists/v1/domains/{self._client.domain_id}/campaigns/{self.id}"
            f"/dispositions:{name}"
        )
        resp = self._client.session.post(url, json=payload)
        check_response(resp)
        return resp.json()

    def _campaign_action_at(self, subpath: str, name: str, payload=None):
        url = self._client._url(
            f"/campaigns/v1/domains/{self._client.domain_id}/campaigns/{self.id}"
            f"/{subpath}:{name}"
        )
        resp = self._client.session.post(url, json=payload)
        check_response(resp)
        return resp.json() if resp.content else None

    @property
    def skills(self) -> SubResourceManager:
        """Access skills assigned to this campaign."""
        path = (
            f"/campaigns/v1/domains/{self._client.domain_id}/campaigns/{self.id}/skills"
        )
        return SubResourceManager(self._client, path)

    @property
    def numbers(self) -> SubResourceManager:
        """Access phone numbers assigned to this campaign."""
        path = (
            f"/campaigns/v1/domains/{self._client.domain_id}/campaigns/{self.id}/numbers"
        )
        return SubResourceManager(self._client, path)

    @property
    def dispositions(self) -> CampaignDispositionManager:
        """Access dispositions for this campaign."""
        path = f"/interactions/v1/domains/{self._client.domain_id}/campaigns/{self.id}/dispositions"
        return CampaignDispositionManager(self._client, path)

    @property
    def agent_script(self) -> SingleResourceAccessor:
        """Access this campaign's agent script assignment."""
        path = f"/campaigns/v1/domains/{self._client.domain_id}/campaigns/{self.id}/agent-script"
        return SingleResourceAccessor(self._client, path)

    @property
    def tags(self) -> list:
        """Fetch tags for this campaign."""
        path = f"/campaigns/v1/domains/{self._client.domain_id}/campaigns/{self.id}/tags"
        url = self._client._url(path)
        resp = self._client.session.get(url)
        check_response(resp)
        return resp.json().get("items", [])

    @property
    def connectors(self) -> list:
        """Fetch connectors (CRM integrations) for this campaign."""
        path = f"/campaigns/v1/domains/{self._client.domain_id}/campaigns/{self.id}/connectors"
        url = self._client._url(path)
        resp = self._client.session.get(url)
        check_response(resp)
        return resp.json().get("items", [])

    @property
    def visual_ivr_info(self) -> dict:
        """Fetch Visual IVR info for this campaign."""
        path = f"/campaigns/v1/domains/{self._client.domain_id}/campaigns/{self.id}/visual-ivr-info"
        url = self._client._url(path)
        resp = self._client.session.get(url)
        check_response(resp)
        return resp.json()


class CampaignManager(ResourceManager):
    """Campaigns, plus collection-level operations from campaigns-api."""

    def __init__(self, client: "Five9AdminClient"):
        super().__init__(client, "/campaigns/v1/domains/{domain_id}/campaigns", Campaign)

    # spec: /campaigns/v1/domains/{}/numbers/{}/campaigns:map
    def map_number(self, phone_number: str) -> dict:
        """POST /numbers/{phoneNumber}/campaigns:map — campaign + scheduled action."""
        url = self._client._url(
            f"/campaigns/v1/domains/{self._client.domain_id}"
            f"/numbers/{phone_number}/campaigns:map"
        )
        resp = self._client.session.post(url)
        check_response(resp)
        return resp.json()

    def dialing_restrictions_enabled(self, **params) -> list:
        """GET lists/campaigns/dialing-restrictions-enabled."""
        return SubResourceManager(
            self._client,
            f"/lists/v1/domains/{self._client.domain_id}/campaigns/dialing-restrictions-enabled",
        ).list(**params)

    def get_operation(self, operation_id: str) -> dict:
        """GET lists/campaigns/operations/{id} — status of an async disposition update."""
        return SingleResourceAccessor(
            self._client,
            f"/lists/v1/domains/{self._client.domain_id}/campaigns/operations/{operation_id}",
        ).get()


class Schedule(Resource):
    """A predefined campaign schedule (campaigns-api ``/schedules``)."""

    _id_field = "scheduleId"

    campaigns = SubCollection(
        "/campaigns/v1/domains/{domain_id}/schedules/{id}/campaigns"
    )


class Script(Resource):
    """An agent script (read-only in campaigns-api)."""

    _id_field = "scriptId"

    parameters = SubCollection(
        "/campaigns/v1/domains/{domain_id}/scripts/{id}/parameters", single=True
    )


class CampaignProfile(Resource):
    """A campaign profile (defines custom fields for profiles)."""

    _id_field = "campaignProfileId"

    tag_assignments = SubCollection(
        "/campaigns/v1/domains/{domain_id}/campaign-profiles/{id}/tags"
    )
    dial_schedule = SubCollection(
        "/lists/v1/domains/{domain_id}/campaign-profiles/{id}/dial-schedule", single=True
    )
    dial_asap = SubCollection(
        "/lists/v1/domains/{domain_id}/campaign-profiles/{id}/dial-asap", single=True
    )

    @property
    def id(self) -> str:
        """Resolve profile ID across inconsistent payload shapes."""
        if self._data.get("campaignProfileId"):
            return self._data["campaignProfileId"]
        if self._data.get("id"):
            return self._data["id"]
        uri = self._data.get("uri")
        if isinstance(uri, str) and uri:
            return uri.rstrip("/").split("/")[-1]
        raise KeyError("campaignProfileId")

    @property
    def dialing_config(self) -> SingleResourceAccessor:
        """Access this profile's dialing config (priority, timeout, attempts)."""
        path = f"/dialer/v1/domains/{self._client.domain_id}/campaign-profiles/{self.id}/dialing-config"
        return SingleResourceAccessor(self._client, path)
