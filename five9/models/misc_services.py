"""Smaller services: circles, tasks, data tables, transcripts.

Official specs: circles-api, tasks-api, data-tables-api, transcript-services-api.
"""

from typing import TYPE_CHECKING
from ..resources import (
    Resource, ResourceManager, SingleResourceAccessor, SubCollection,
    SubResourceManager, check_response,
)

if TYPE_CHECKING:
    from ..client import Five9AdminClient


# -- circles --------------------------------------------------------------


class Circle(Resource):
    """A circle (grouping of resources such as users or skills)."""

    _id_field = "id"

    def members(self, resource: str) -> SubResourceManager:
        """Members of one type (``users``, ``skills``, ...): list/add/remove/get."""
        path = f"/circles/v1/domains/{self._client.domain_id}/circles/{self.id}/{resource}"
        return SubResourceManager(self._client, path)


class CircleManager(ResourceManager):
    def __init__(self, client: "Five9AdminClient"):
        super().__init__(client, "/circles/v1/domains/{domain_id}/circles", Circle)

    def for_resource(self, resource: str, resource_id: str, **params) -> list:
        """GET /{resource}/{resourceId}/circles — circles a resource belongs to."""
        path = f"/circles/v1/domains/{self._client.domain_id}/{resource}/{resource_id}/circles"
        return [
            self._wrap(i)
            for i in SubResourceManager(self._client, path).list(**params)
        ]


# -- tasks ----------------------------------------------------------------


class Task(Resource):
    """A task (tasks-api)."""

    _id_field = "taskId"

    def cancel(self):
        return self.action("cancel")

    def complete(self):
        return self.action("complete")

    def in_progress(self):
        return self.action("in-progress")


# -- data tables ----------------------------------------------------------

_DT = "/data-tables/v1/domains/{domain_id}"


class DataTableQuery(Resource):
    _id_field = "queryId"


class DataTable(Resource):
    """A data table."""

    _id_field = "dataTableId"

    attributes = SubCollection(f"{_DT}/data-tables/{{id}}/attributes")
    rows = SubCollection(f"{_DT}/data-tables/{{id}}/data")  # list + get/update(dataId)
    queries = SubCollection(f"{_DT}/data-tables/{{id}}/queries", resource_class=DataTableQuery)

    def execute_query(self, query_id: str, payload: dict | None = None):
        """POST /queries/{queryId}:execute."""
        return self.queries.item_action(query_id, "execute", payload=payload)


# -- transcripts ----------------------------------------------------------


class Transcripts:
    """Transcripts of an interaction (transcript-services-api)."""

    def __init__(self, client: "Five9AdminClient"):
        self._client = client

    # spec: /transcripts/v1/domains/{}/interactions/{}/transcripts
    # spec: /transcripts/v1/domains/{}/interactions/{}/transcripts/{}
    # spec: /transcripts/v1/domains/{}/interactions/{}/transcripts/{}/uris
    # spec: /transcripts/v1/domains/{}/interactions/{}/transcripts/{}/download
    def _path(self, interaction_id: str, suffix: str = "") -> str:
        return (
            f"/transcripts/v1/domains/{self._client.domain_id}"
            f"/interactions/{interaction_id}/transcripts{suffix}"
        )

    def create(self, interaction_id: str, payload: dict | None = None) -> dict:
        resp = self._client.session.post(
            self._client._url(self._path(interaction_id)), json=payload
        )
        check_response(resp)
        return resp.json()

    def get(self, interaction_id: str, transcript_id: str) -> dict:
        return SingleResourceAccessor(
            self._client, self._path(interaction_id, f"/{transcript_id}")
        ).get()

    def uris(self, interaction_id: str, transcript_id: str) -> dict:
        """Signed URIs for the transcript content."""
        return SingleResourceAccessor(
            self._client, self._path(interaction_id, f"/{transcript_id}/uris")
        ).get()

    def download(self, interaction_id: str, transcript_id: str) -> bytes:
        resp = self._client.session.get(
            self._client._url(self._path(interaction_id, f"/{transcript_id}/download"))
        )
        check_response(resp)
        return resp.content


def misc_managers(client: "Five9AdminClient") -> dict:
    return {
        "circles": CircleManager(client),
        "tasks": ResourceManager(client, "/tasks/v1/domains/{domain_id}/tasks", Task),
        "my_tasks": ResourceManager(client, "/tasks/v1/domains/{domain_id}/my-tasks", Task),
        "task_actions": ResourceManager(client, "/tasks/v1/domains/{domain_id}/actions"),
        "data_tables": ResourceManager(client, f"{_DT}/data-tables", DataTable),
        "transcripts": Transcripts(client),
    }
