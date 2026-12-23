"""Disposition resource classes."""

from collections.abc import Iterable
from typing import TYPE_CHECKING
from ..resources import Resource, SubCollection, SubResourceManager, SingleResourceAccessor

if TYPE_CHECKING:
    from ..client import Five9AdminClient


class Disposition(Resource):
    """A disposition (outcome code for calls)."""

    _id_field = "dispositionId"

    # Official API only supports removing a tag: ``.tags.remove(tag_id)``.
    tags = SubCollection("/interactions/v1/domains/{domain_id}/dispositions/{id}/tags")

    # Note: Dispositions can be used at domain level or campaign level.
    # For campaign-specific details, use Campaign.dispositions manager.


class ReadOnlyAccessor(SingleResourceAccessor):
    def update(self, payload, etag=None):
        raise NotImplementedError(
            "the official API cannot change disposition behaviour; use "
            "client.unofficial.campaigns.disposition_behavior(disposition)"
        )


class CampaignDisposition(Disposition):
    """A disposition assignment and its behavior within one campaign."""

    # spec: /interactions/v1/domains/{}/campaigns/{}/dispositions/{}/disposition-type
    @property
    def behavior(self) -> ReadOnlyAccessor:
        """This campaign disposition's behaviour (official API: read only).

        To change it use ``client.unofficial.campaigns.disposition_behavior``.
        """
        path = f"{self._data['uri']}/disposition-type"
        return ReadOnlyAccessor(self._client, path)


class CampaignDispositionManager(SubResourceManager):
    """Manage and resolve the disposition assignments for one campaign."""

    def __init__(self, client: "Five9AdminClient", path: str):
        super().__init__(client, path, CampaignDisposition)

    def find_by_names(
        self, names: Iterable[str], **params
    ) -> list[CampaignDisposition]:
        """Return campaign assignments whose domain disposition names match."""
        requested_names = set(names)
        assignments = self.list(**params)
        if not assignments or not requested_names:
            return []

        disposition_ids = [assignment.id for assignment in assignments]
        id_filter = f"dispositionId=in=({','.join(disposition_ids)})"
        definitions = self._client.dispositions.list(filter=id_filter)
        names_by_id = {
            definition.id: definition.get("name") for definition in definitions
        }

        matches = []
        for assignment in assignments:
            name = names_by_id.get(assignment.id)
            if name in requested_names:
                assignment["name"] = name
                matches.append(assignment)
        return matches
