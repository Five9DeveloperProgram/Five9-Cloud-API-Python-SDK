"""Lists service resources: call lists, contact uploads, DNC, restrictions.

Official specs: lists-api, upload-contacts-api, dnc-api,
dialing-restrictions-api, outbound-campaigns-config-api.
"""

from typing import TYPE_CHECKING, Any, Optional
from ..resources import (
    Resource, ResourceManager, SingleResourceAccessor, SubCollection,
    SubResourceManager, check_response,
)

if TYPE_CHECKING:
    from ..client import Five9AdminClient

_BASE = "/lists/v1/domains/{domain_id}"


def _post(client: "Five9AdminClient", path: str, payload: Optional[dict] = None) -> Any:
    resp = client.session.post(client._url(path), json=payload)
    check_response(resp)
    return resp.json() if resp.content else None


class CallList(Resource):
    """A dialing list."""

    _id_field = "listId"

    contacts = SubCollection(f"{_BASE}/lists/{{id}}/contacts")
    # CRUD; .item_action(id, "enable"|"disable"|"cancel"), .action("cancel")
    schedules = SubCollection(f"{_BASE}/lists/{{id}}/schedules")

    def _list_action(self, name: str, payload: Optional[dict] = None) -> Any:
        path = f"{_BASE}/lists/{self.id}:{name}".format(domain_id=self._client.domain_id)
        return _post(self._client, path, payload)

    def fast_upload(self, payload: dict):
        """POST :fast-upload-inline (small synchronous upload)."""
        return self._list_action("fast-upload-inline", payload)

    def fast_delete(self, payload: dict):
        """POST :fast-delete-inline."""
        return self._list_action("fast-delete-inline", payload)

    def upload_remote(self, payload: dict):
        """POST :upload-remote (asynchronous; poll with ``lists.get_operation``)."""
        return self._list_action("upload-remote", payload)

    def delete_remote(self, payload: dict):
        """POST :delete-remote."""
        return self._list_action("delete-remote", payload)

    def add_contacts(self, payload: dict):
        """POST :add-contacts."""
        return self._list_action("add-contacts", payload)

    def delete_contacts(self, payload: dict):
        """POST :delete-contacts."""
        return self._list_action("delete-contacts", payload)

    def clear(self):
        """POST :clear — remove every contact from the list."""
        return self._list_action("clear")


class ListManager(ResourceManager):
    def __init__(self, client: "Five9AdminClient"):
        super().__init__(client, f"{_BASE}/lists", CallList)

    # spec: /lists/v1/domains/{}/lists/operations/{}
    def get_operation(self, operation_id: str) -> dict:
        """GET /lists/operations/{id} — status of an async list operation."""
        return SingleResourceAccessor(
            self._client, f"{self._resolve_path()}/operations/{operation_id}"
        ).get()


class ContactUploads:
    """Domain-level (list-less) contact uploads and their schedules."""

    def __init__(self, client: "Five9AdminClient"):
        self._client = client
        self.schedules = ResourceManager(client, f"{_BASE}/contacts/schedules")

    def _path(self, suffix: str) -> str:
        return f"{_BASE}/contacts{suffix}".format(domain_id=self._client.domain_id)

    # spec: /lists/v1/domains/{}/contacts:fast-upload-inline
    # spec: /lists/v1/domains/{}/contacts:upload-remote
    # spec: /lists/v1/domains/{}/contacts:delete-remote
    def fast_upload(self, payload: dict):
        return _post(self._client, self._path(":fast-upload-inline"), payload)

    def upload_remote(self, payload: dict):
        return _post(self._client, self._path(":upload-remote"), payload)

    def delete_remote(self, payload: dict):
        return _post(self._client, self._path(":delete-remote"), payload)

    # spec: /lists/v1/domains/{}/contacts/operations/{}
    def get_operation(self, operation_id: str) -> dict:
        return SingleResourceAccessor(
            self._client, self._path(f"/operations/{operation_id}")
        ).get()


class DncManager:
    """Do-not-call records."""

    def __init__(self, client: "Five9AdminClient"):
        self._client = client

    # spec: /lists/v1/domains/{}/dnc
    # spec: /lists/v1/domains/{}/dnc:add
    # spec: /lists/v1/domains/{}/dnc:remove
    # spec: /lists/v1/domains/{}/dnc:remove-time-range
    def _path(self, suffix: str = "") -> str:
        return f"{_BASE}/dnc{suffix}".format(domain_id=self._client.domain_id)

    def list(self, **params) -> list:
        """GET /dnc — records in a time range (e.g. ``startTime``/``endTime``)."""
        return SubResourceManager(self._client, self._path()).list(**params)

    def add(self, payload: dict):
        """POST /dnc:add."""
        return _post(self._client, self._path(":add"), payload)

    def remove(self, payload: dict):
        """POST /dnc:remove."""
        return _post(self._client, self._path(":remove"), payload)

    def remove_time_range(self, payload: dict):
        """POST /dnc:remove-time-range."""
        return _post(self._client, self._path(":remove-time-range"), payload)


class DialingRestriction(Resource):
    """A dialing restriction rule."""

    _id_field = "dialingRestrictionId"


def lists_managers(client: "Five9AdminClient") -> dict:
    return {
        "lists": ListManager(client),
        "contact_uploads": ContactUploads(client),
        "dnc": DncManager(client),
        "dialing_restrictions": ResourceManager(
            client, f"{_BASE}/dialing-restrictions", DialingRestriction
        ),
    }
