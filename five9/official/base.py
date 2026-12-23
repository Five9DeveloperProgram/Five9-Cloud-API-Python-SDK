"""Shared request handling for the generated services (hand written)."""

from typing import Any
from urllib.parse import quote

from ..resources import check_response


class ApiObject(dict):
    """A JSON object response. ``etag`` holds the response's ``ETag``, which
    update operations accept back as ``if_match``."""

    etag: str | None = None


class Service:
    def __init__(self, client):
        self._client = client

    def _request(self, method, path, *, path_params=None, query=None,
                 payload=None, files=None, headers=None) -> Any:
        values = {"domainId": self._client.domain_id, **(path_params or {})}
        url = self._client._url(path.format(**{
            key: quote(str(value), safe="") for key, value in values.items()
        }))

        kwargs: dict = {}
        if query:
            kwargs["params"] = query
        if payload is not None:
            kwargs["json"] = payload
        send = {k: v for k, v in (headers or {}).items() if v is not None}
        if files is not None:
            kwargs["files"] = files
            send["Content-Type"] = None  # let requests set the multipart boundary
        if send:
            kwargs["headers"] = send

        resp = self._client.session.request(method, url, **kwargs)
        check_response(resp)
        if resp.status_code == 204 or not resp.content:
            return None
        if "json" not in resp.headers.get("Content-Type", "").lower():
            return resp.content
        data = resp.json()
        if isinstance(data, dict):
            data = ApiObject(data)
            data.etag = resp.headers.get("ETag")
        return data
