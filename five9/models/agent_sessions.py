"""Agent-sessions resources: reason codes, station pools, CRM adapters."""

from typing import TYPE_CHECKING
from ..resources import (
    Resource, ResourceManager, SubCollection, SubResourceManager, check_response,
)

if TYPE_CHECKING:
    from ..client import Five9AdminClient

_BASE = "/agent-sessions/v1/domains/{domain_id}"


class ReasonCode(Resource):
    """A not-ready/logout reason code."""

    _id_field = "reasonCodeId"

    users = SubCollection(f"{_BASE}/reason-codes/{{id}}/users")
    reason_code_sets = SubCollection(f"{_BASE}/reason-codes/{{id}}/reason-code-sets")


class ReasonCodeSet(Resource):
    """A named set of reason codes assignable to users."""

    _id_field = "reasonCodeSetId"

    reason_codes = SubCollection(f"{_BASE}/reason-code-sets/{{id}}/reason-codes")
    users = SubCollection(f"{_BASE}/reason-code-sets/{{id}}/users")


class StationRangeManager(SubResourceManager):
    """Station ranges of one pool, with the merge/split/move verbs."""

    def merge(self, payload: dict):
        """POST station-ranges:merge."""
        return self.action("merge", payload=payload)

    def split(self, range_id, payload: dict):
        """POST station-ranges/{id}:split."""
        return self.item_action(range_id, "split", payload=payload)

    def move(self, range_id, payload: dict):
        """POST station-ranges/{id}:move."""
        return self.item_action(range_id, "move", payload=payload)


class StationPool(Resource):
    """A pool of agent stations."""

    _id_field = "stationPoolId"

    users = SubCollection(f"{_BASE}/station-pools/{{id}}/users")

    @property
    def station_ranges(self) -> StationRangeManager:
        path = f"{_BASE}/station-pools/{self.id}/station-ranges".format(
            domain_id=self._client.domain_id
        )
        return StationRangeManager(self._client, path)


class CrmAdapter(Resource):
    """A CRM adapter configuration."""

    _id_field = "crmAdapterId"


class AutomatedStationAssignment:
    """Domain-wide automated station assignment (enable/disable/eligibility)."""

    def __init__(self, client: "Five9AdminClient"):
        self._client = client

    def _path(self) -> str:
        return self._client._url(
            f"{_BASE}/automated-station-assignment".format(domain_id=self._client.domain_id)
        )

    def status(self) -> dict:
        resp = self._client.session.get(self._path())
        check_response(resp)
        return resp.json()

    def _post(self, name: str, payload=None):
        resp = self._client.session.post(f"{self._path()}:{name}", json=payload)
        check_response(resp)
        return resp.json() if resp.content else None

    def enable(self):
        return self._post("enable")

    def disable(self):
        return self._post("disable")

    def check_eligibility(self, payload=None):
        return self._post("check-eligibility", payload)


def agent_session_managers(client: "Five9AdminClient") -> dict:
    return {
        "reason_codes": ResourceManager(client, f"{_BASE}/reason-codes", ReasonCode),
        "reason_code_sets": ResourceManager(client, f"{_BASE}/reason-code-sets", ReasonCodeSet),
        "station_pools": ResourceManager(client, f"{_BASE}/station-pools", StationPool),
        "crm_adapters": ResourceManager(client, f"{_BASE}/crmadapters", CrmAdapter),
        "automated_station_assignment": AutomatedStationAssignment(client),
    }
