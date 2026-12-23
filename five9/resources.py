"""
Base classes for resource-oriented API client.

These classes provide a Django-ORM-like interface for interacting with Five9 REST endpoints.

Conventions shared by the official (documented) Five9 services:

* list responses are ``{"items": [...], "paging": {"next": <url>}}`` and the
  ``next`` link may be a full URL or a bare path;
* ``GET`` responses may carry an ``ETag`` that must be echoed back as
  ``If-Match`` on the following ``PUT`` (optimistic concurrency);
* non-CRUD operations are custom verbs appended to a path with a colon, e.g.
  ``POST /campaigns/{id}:start`` (see :meth:`ResourceManager.action`);
* error bodies look like ``{"traceId": str, "details": [...]}``.
"""

import logging
import string
from typing import Optional, Dict, Iterator, List, Any, Type

import requests

logger = logging.getLogger(__name__)


# -- Errors -------------------------------------------------------------


class Five9APIError(requests.HTTPError):
    """HTTP error enriched with Five9's ``{traceId, details}`` error body.

    Subclasses :class:`requests.HTTPError`, so existing
    ``except requests.HTTPError`` handlers keep working.
    """

    def __init__(self, message: str, response=None, trace_id: str | None = None,
                 details: list | None = None):
        super().__init__(message, response=response)
        self.trace_id = trace_id
        self.details = details or []


def check_response(resp) -> None:
    """Like ``resp.raise_for_status()`` but raises :class:`Five9APIError`.

    The Five9 ``traceId`` and ``details`` (when present) are attached to the
    exception and included in its message, which makes support tickets and
    log correlation much easier.
    """
    try:
        resp.raise_for_status()
    except requests.HTTPError as exc:
        trace_id = None
        details: list = []
        try:
            body = resp.json()
        except Exception:
            body = None
        if isinstance(body, dict):
            trace_id = body.get("traceId")
            details = body.get("details") or []
        message = str(exc)
        if trace_id:
            message += f" [traceId={trace_id}]"
        if details:
            message += f" details={details}"
        raise Five9APIError(
            message, response=exc.response if exc.response is not None else resp,
            trace_id=trace_id, details=details,
        ) from exc


# -- Helpers ------------------------------------------------------------


def _etag(resp) -> Optional[str]:
    """Return the response's ETag if it is a real string."""
    value = getattr(resp, "headers", {}).get("ETag") if resp is not None else None
    return value if isinstance(value, str) else None


def _if_match(etag: Optional[str]) -> Optional[Dict[str, str]]:
    return {"If-Match": etag} if etag else None


def _body(resp) -> Any:
    """Decode a JSON body, tolerating empty (204) responses."""
    if getattr(resp, "status_code", 200) == 204 or not getattr(resp, "content", b"x"):
        return None
    try:
        return resp.json()
    except ValueError:
        return None


def _extract_items(data: dict) -> list:
    """Find the item list in a paged body.

    Most services use ``items``; a few use a resource-specific key
    (``tags``, ``chatMessages``, ``attachments``), so fall back to the first
    list-valued field.
    """
    items = data.get("items")
    if items is None:
        items = next((v for v in data.values() if isinstance(v, list)), [])
    return items


def _paginate(client: "Five9AdminClient", url: str, params: Optional[dict]) -> Iterator[Any]:
    """Yield raw items from a (possibly paged) list endpoint.

    Handles bare-list responses, ``items`` / ``tags`` list keys, both
    ``paging`` and ``pagination`` keys, and ``next`` links that are either
    absolute URLs or paths.
    """
    page = 1
    while True:
        resp = client.session.get(url, params=params)
        check_response(resp)
        data = resp.json()

        if isinstance(data, list):
            items, paging = data, {}
        else:
            items = _extract_items(data)
            paging = data.get("pagination") or data.get("paging") or {}

        yield from items

        next_ref = paging.get("next")
        logger.debug(
            f"paginate page {page}: {len(items)} items, has_next={bool(next_ref)}"
        )
        if not next_ref:
            return
        url = client._url(next_ref)
        params = None  # pageCursor is in the URL now
        page += 1


# -- Resource managers --------------------------------------------------


class ResourceManager:
    """
    Manages CRUD operations for a top-level resource collection.

    Handles automatic pagination and path resolution with domain_id substitution.
    """

    def __init__(
        self,
        client: "Five9AdminClient",
        path: str,
        resource_class: Optional[Type["Resource"]] = None,
    ):
        """
        Args:
            client: The Five9AdminClient instance
            path: Template path with {domain_id} placeholder
                  e.g. "/campaigns/v1/domains/{domain_id}/campaigns"
            resource_class: Optional Resource subclass to wrap returned items.
                           If None, dicts are returned as-is.
        """
        self._client = client
        self._path = path
        self._resource_class = resource_class

    def _resolve_path(self, **kwargs) -> str:
        """Resolve template path with domain_id and any other params."""
        return self._path.format(domain_id=self._client.domain_id, **kwargs)

    def _item_path(self, resource_id: Any) -> str:
        return f"{self._resolve_path()}/{resource_id}"

    def _wrap(self, data: Any, etag: Optional[str] = None) -> Any:
        if self._resource_class and isinstance(data, dict):
            obj = self._resource_class(self._client, data)
            obj._etag = etag
            obj._manager = self
            return obj
        return data

    def iter(
        self,
        sort: Optional[str] = None,
        page_limit: Optional[int] = None,
        filter: Optional[str] = None,
        fields: Optional[str] = None,
        tag_ids: Optional[List[str]] = None,
        **params,
    ) -> Iterator[Any]:
        """Lazily iterate all items, following ``paging.next`` links.

        Args:
            sort: Field to sort by; prefix with ``-`` for descending.
            page_limit: Requested page size (server may cap it).
            filter: RSQL-style filter, e.g. ``name==foo`` or ``id=in=(1,2)``.
            fields: Comma separated list of fields to return.
            tag_ids: Restrict to resources carrying these tags.
            **params: Any additional query parameters.
        """
        url = self._client._url(self._resolve_path())
        for key, value in (
            ("sort", sort), ("pageLimit", page_limit), ("filter", filter),
            ("fields", fields), ("tagId", tag_ids),
        ):
            if value is not None:
                params[key] = value
        for item in _paginate(self._client, url, params):
            yield self._wrap(item)

    def list(self, sort: Optional[str] = None, **params) -> List[Any]:
        """
        List all items, auto-paginating.

        Accepts the same arguments as :meth:`iter`.

        Returns:
            List of Resource instances (if resource_class set) or dicts.
        """
        return list(self.iter(sort=sort, **params))

    def get(self, resource_id: str, **params) -> Any:
        """
        Fetch a single resource by ID.

        Args:
            resource_id: The resource's ID (resource_id field varies by type)

        Returns:
            Resource instance or dict.
        """
        url = self._client._url(self._item_path(resource_id))
        resp = self._client.session.get(url, params=params or None)
        check_response(resp)
        return self._wrap(resp.json(), _etag(resp))

    def create(self, payload: Dict[str, Any]) -> Any:
        """
        Create a new resource (POST).

        Args:
            payload: The resource data

        Returns:
            Resource instance or dict.
        """
        url = self._client._url(self._resolve_path())
        resp = self._client.session.post(url, json=payload)
        check_response(resp)
        return self._wrap(resp.json(), _etag(resp))

    def update(
        self, resource_id: Any, payload: Dict[str, Any], etag: Optional[str] = None
    ) -> Any:
        """Replace a resource (full-object PUT), sending ``If-Match`` if given."""
        url = self._client._url(self._item_path(resource_id))
        resp = self._client.session.put(url, json=payload, headers=_if_match(etag))
        check_response(resp)
        data = _body(resp)
        return self._wrap(data, _etag(resp)) if data is not None else None

    def patch(self, payload: Dict[str, Any], resource_id: Any = None) -> Any:
        """PATCH one resource, or the collection when ``resource_id`` is None."""
        path = self._resolve_path() if resource_id is None else self._item_path(resource_id)
        resp = self._client.session.patch(self._client._url(path), json=payload)
        check_response(resp)
        return _body(resp)

    def delete(self, resource_id: str) -> None:
        """Delete a resource by ID (DELETE)."""
        url = self._client._url(self._item_path(resource_id))
        resp = self._client.session.delete(url)
        check_response(resp)

    def action(
        self,
        resource_id: Any,
        name: str,
        method: str = "POST",
        payload: Optional[Dict[str, Any]] = None,
        etag: Optional[str] = None,
        **params,
    ) -> Any:
        """Invoke a custom verb on one resource: ``{method} /items/{id}:{name}``.

        Example: ``client.campaigns.action(42, "start", method="PUT")``.
        """
        url = self._client._url(f"{self._item_path(resource_id)}:{name}")
        resp = self._client.session.request(
            method, url, json=payload, params=params or None, headers=_if_match(etag)
        )
        check_response(resp)
        return _body(resp)

    def collection_action(
        self,
        name: str,
        method: str = "POST",
        payload: Optional[Dict[str, Any]] = None,
        **params,
    ) -> Any:
        """Invoke a custom verb on the collection: ``{method} /items:{name}``."""
        url = self._client._url(f"{self._resolve_path()}:{name}")
        resp = self._client.session.request(
            method, url, json=payload, params=params or None
        )
        check_response(resp)
        return _body(resp)


class Resource:
    """
    A fetched API object with identity and optional sub-resource accessors.

    Wraps the raw API response dict and provides typed property accessors.
    Objects obtained from a :class:`ResourceManager` remember the manager and
    the response ``ETag``, enabling :meth:`save`, :meth:`delete`,
    :meth:`action` and :meth:`refresh`.
    """

    _etag: Optional[str] = None
    _manager: Optional[ResourceManager] = None
    # Other payload keys that may carry the identity (docs and HAR payloads
    # sometimes disagree, e.g. ``groupId`` vs ``agentGroupId``).
    _id_aliases: tuple = ()

    def __init__(self, client: "Five9AdminClient", data: Dict[str, Any]):
        """
        Args:
            client: The Five9AdminClient instance (for sub-resource managers)
            data: The raw API response dict
        """
        self._client = client
        self._data = data

    def __getitem__(self, key: str) -> Any:
        """Access fields like a dict: resource['fieldName']"""
        return self._data[key]

    def __setitem__(self, key: str, value: Any) -> None:
        """Modify fields like a dict: resource['fieldName'] = value"""
        self._data[key] = value

    def get(self, key: str, default: Any = None) -> Any:
        """Access optional fields like a dict: resource.get('fieldName')."""
        return self._data.get(key, default)

    def items(self):
        """Iterate key/value pairs like a dict."""
        return self._data.items()

    def keys(self):
        """Return keys like a dict."""
        return self._data.keys()

    def values(self):
        """Return values like a dict."""
        return self._data.values()

    def __repr__(self) -> str:
        try:
            id_value = self.id
        except KeyError:
            id_value = "?"
        return f"<{type(self).__name__} {id_value}>"

    @property
    def _id_field(self) -> str:
        """Override in subclasses. E.g. 'campaignId', 'userUID'"""
        raise NotImplementedError(f"{type(self).__name__} must define _id_field")

    @property
    def id(self) -> str:
        """Get the resource's identity."""
        for key in (self._id_field, *self._id_aliases):
            if self._data.get(key) is not None:
                return self._data[key]
        return self._data[self._id_field]

    def to_dict(self) -> Dict[str, Any]:
        """Return a copy of the raw API dict (e.g., for full-object PUTs)."""
        return dict(self._data)

    def _require_manager(self) -> ResourceManager:
        if self._manager is None:
            raise RuntimeError(
                f"{type(self).__name__} was not loaded through a ResourceManager"
            )
        return self._manager

    def save(self) -> "Resource":
        """PUT the current data back (with ``If-Match`` when an ETag is known)."""
        updated = self._require_manager().update(
            self.id, self._data, etag=self._etag
        )
        if isinstance(updated, Resource):
            self._data, self._etag = updated._data, updated._etag
        return self

    def refresh(self) -> "Resource":
        """Re-fetch this resource, replacing local data and ETag."""
        fresh = self._require_manager().get(self.id)
        self._data, self._etag = fresh._data, fresh._etag
        return self

    def delete(self) -> None:
        """Delete this resource."""
        self._require_manager().delete(self.id)

    def action(self, name: str, method: str = "POST", payload=None, **params) -> Any:
        """Invoke a custom verb on this resource (``{path}/{id}:{name}``)."""
        return self._require_manager().action(
            self.id, name, method=method, payload=payload, **params
        )


class SubResourceManager:
    """
    Manages a sub-resource collection scoped to a parent resource.

    Used for many-to-many relationships like campaign.skills,
    user.agent_groups, etc.
    """

    def __init__(
        self,
        client: "Five9AdminClient",
        path: str,
        resource_class: Optional[Type[Resource]] = None,
    ):
        """
        Args:
            client: The Five9AdminClient instance
            path: Fully-resolved path (no template variables)
                  e.g. "/campaigns/v1/domains/123/campaigns/456/skills"
            resource_class: Optional Resource subclass for list items
        """
        self._client = client
        self._path = path
        self._resource_class = resource_class

    def _wrap(self, item: Any) -> Any:
        if self._resource_class and isinstance(item, dict):
            return self._resource_class(self._client, item)
        return item

    def iter(self, **params) -> Iterator[Any]:
        """Lazily iterate sub-resources, following paging links."""
        url = self._client._url(self._path)
        for item in _paginate(self._client, url, params or None):
            yield self._wrap(item)

    def list(self, **params) -> List[Any]:
        """List sub-resources (auto-paginating)."""
        return list(self.iter(**params))

    def get(self, resource_id: Any) -> Any:
        """Fetch one member of the collection (GET)."""
        url = self._client._url(f"{self._path}/{resource_id}")
        resp = self._client.session.get(url)
        check_response(resp)
        return self._wrap(resp.json())

    def create(self, payload: Dict[str, Any]) -> Any:
        """POST to the collection itself (for collections that create members)."""
        url = self._client._url(self._path)
        resp = self._client.session.post(url, json=payload)
        check_response(resp)
        data = _body(resp)
        return self._wrap(data) if data is not None else None

    def replace(self, payload: Dict[str, Any]) -> Any:
        """PUT the whole collection."""
        url = self._client._url(self._path)
        resp = self._client.session.put(url, json=payload)
        check_response(resp)
        return _body(resp)

    def clear(self) -> None:
        """DELETE the whole collection."""
        url = self._client._url(self._path)
        resp = self._client.session.delete(url)
        check_response(resp)

    def item_action(self, resource_id: Any, name: str, method: str = "POST",
                    payload=None, **params) -> Any:
        """Invoke a custom verb on one member (``{path}/{id}:{name}``)."""
        url = self._client._url(f"{self._path}/{resource_id}:{name}")
        resp = self._client.session.request(
            method, url, json=payload, params=params or None
        )
        check_response(resp)
        return _body(resp)

    def add(self, resource_id: Any, payload: Optional[Dict[str, Any]] = None) -> Any:
        """Add a resource to the collection (POST)."""
        url = self._client._url(f"{self._path}/{resource_id}")
        resp = self._client.session.post(url, json=payload)
        check_response(resp)
        return _body(resp)

    def update(self, resource_id: Any, payload: Dict[str, Any]) -> Any:
        """Update a member's relationship properties (PUT)."""
        url = self._client._url(f"{self._path}/{resource_id}")
        resp = self._client.session.put(url, json=payload)
        check_response(resp)
        return _body(resp)

    def remove(self, resource_id: Any) -> None:
        """Remove a resource from the collection (DELETE)."""
        url = self._client._url(f"{self._path}/{resource_id}")
        resp = self._client.session.delete(url)
        check_response(resp)

    def action(self, name: str, method: str = "POST", payload=None, **params) -> Any:
        """Invoke a custom verb on the collection (``{path}:{name}``)."""
        url = self._client._url(f"{self._path}:{name}")
        resp = self._client.session.request(
            method, url, json=payload, params=params or None
        )
        check_response(resp)
        return _body(resp)


class SingleResourceAccessor:
    """
    Accessor for a singular nested resource (one-to-one relationship).

    Used for things like campaign.recording_settings, user.recording_settings, etc.
    Remembers the ETag of the last ``get`` and sends it as ``If-Match`` on the
    next ``update`` so concurrent edits are rejected instead of overwritten.
    """

    def __init__(self, client: "Five9AdminClient", path: str):
        """
        Args:
            client: The Five9AdminClient instance
            path: Fully-resolved path
                  e.g. "/recordings/v1/domains/123/campaigns/456/recording-settings"
        """
        self._client = client
        self._path = path
        self.etag: Optional[str] = None

    def get(self) -> Dict[str, Any]:
        """Fetch the singular resource."""
        url = self._client._url(self._path)
        resp = self._client.session.get(url)
        check_response(resp)
        self.etag = _etag(resp)
        return resp.json()

    def update(self, payload: Dict[str, Any], etag: Optional[str] = None) -> Dict[str, Any]:
        """Update the singular resource (PUT)."""
        url = self._client._url(self._path)
        resp = self._client.session.put(
            url, json=payload, headers=_if_match(etag or self.etag)
        )
        check_response(resp)
        self.etag = _etag(resp) or self.etag
        return _body(resp)

    def action(self, name: str, method: str = "POST", payload=None, **params) -> Any:
        """Invoke a custom verb on this resource (``{path}:{name}``)."""
        url = self._client._url(f"{self._path}:{name}")
        resp = self._client.session.request(
            method, url, json=payload, params=params or None
        )
        check_response(resp)
        return _body(resp)


class SubCollection:
    """Descriptor declaring a nested endpoint on a :class:`Resource`.

    ``template`` may use ``{domain_id}`` and ``{id}`` (the parent's id)::

        class Campaign(Resource):
            skills = SubCollection("/campaigns/v1/domains/{domain_id}/campaigns/{id}/skills")
            css = SubCollection(".../campaigns/{id}/css/current", single=True)

    Other ``{field}`` placeholders are read from the parent's data, which lets
    items returned by a nested list reach their own children.

    ``single=True`` yields a :class:`SingleResourceAccessor`; otherwise a
    :class:`SubResourceManager` (optionally wrapping items in ``resource_class``).
    """

    def __init__(self, template: str, *, single: bool = False,
                 resource_class: Optional[Type[Resource]] = None):
        self.template = template
        self.single = single
        self.resource_class = resource_class

    def __get__(self, obj, owner=None):
        if obj is None:
            return self
        values = {"domain_id": obj._client.domain_id}
        for _, field, _, _ in string.Formatter().parse(self.template):
            if field == "id":
                values["id"] = obj.id
            elif field and field not in values:
                values[field] = obj._data[field]  # e.g. a parent id stored on the item
        path = self.template.format(**values)
        if self.single:
            return SingleResourceAccessor(obj._client, path)
        return SubResourceManager(obj._client, path, self.resource_class)
