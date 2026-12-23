"""Genius routing resources (official: genius-routing-apis, ``task-router/v1``)."""

from typing import TYPE_CHECKING
from ..resources import (
    Resource, ResourceManager, SubCollection, check_response,
)

if TYPE_CHECKING:
    from ..client import Five9AdminClient

_BASE = "/task-router/v1/domains/{domain_id}"


class RoutingAttribute(Resource):
    """A routing attribute (e.g. a numeric proficiency)."""

    _id_field = "attributeId"

    # GET/PUT/POST/DELETE on the collection and /{itemId} members.
    numeric = SubCollection(f"{_BASE}/attributes/{{id}}/numeric")


class Queue(Resource):
    """A routing queue."""

    _id_field = "queueId"

    users = SubCollection(f"{_BASE}/queues/{{id}}/users")  # .add(uid)/.remove(uid)
    routing_rule = SubCollection(f"{_BASE}/queues/{{id}}/routing-rule", single=True)

    def set_routing_rule(self, payload: dict) -> dict:
        """POST the queue's routing rule (create/replace)."""
        path = f"{_BASE}/queues/{self.id}/routing-rule".format(
            domain_id=self._client.domain_id
        )
        resp = self._client.session.post(self._client._url(path), json=payload)
        check_response(resp)
        return resp.json()


class RoutingTask(Resource):
    """A queued routing task."""

    _id_field = "taskId"

    state = SubCollection(f"{_BASE}/tasks/{{id}}/state", single=True)


class RoutingTaskManager(ResourceManager):
    def __init__(self, client: "Five9AdminClient"):
        super().__init__(client, f"{_BASE}/tasks", RoutingTask)

    def dequeue(self, **params):
        """DELETE /tasks:dequeue."""
        return self.collection_action("dequeue", method="DELETE", **params)


def routing_managers(client: "Five9AdminClient") -> dict:
    return {
        "routing_attributes": ResourceManager(client, f"{_BASE}/attributes", RoutingAttribute),
        "queues": ResourceManager(client, f"{_BASE}/queues", Queue),
        "routing_tasks": RoutingTaskManager(client),
        "user_routing_attributes": ResourceManager(client, f"{_BASE}/users-attributes"),
    }
