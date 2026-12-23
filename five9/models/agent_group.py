"""AgentGroup resource class."""

from typing import TYPE_CHECKING
from ..resources import Resource, SubCollection, SubResourceManager

if TYPE_CHECKING:
    from ..client import Five9AdminClient


class AgentGroup(Resource):
    """An agent group (set of agents)."""

    _id_field = "agentGroupId"
    # The official spec names the identifier ``groupId``.
    _id_aliases = ("groupId",)

    tags = SubCollection("/agent-groups/v1/domains/{domain_id}/agent-groups/{id}/tags")

    @property
    def users(self) -> SubResourceManager:
        """Access users in this agent group.

        ``.add(uid)`` / ``.remove(uid)`` manage membership and
        ``.update(uid, payload)`` changes a member's role.
        """
        path = f"/agent-groups/v1/domains/{self._client.domain_id}/agent-groups/{self.id}/users"
        return SubResourceManager(self._client, path)
