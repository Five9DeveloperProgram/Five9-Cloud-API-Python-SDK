"""ANI groups and campaign profile ANI settings (``routes/v1``).

HAR-inferred: no official spec documents the routes service.
"""

from typing import Any, Dict, Optional, TYPE_CHECKING

from ..resources import (
    Resource, SingleResourceAccessor, SubResourceManager, check_response,
)

if TYPE_CHECKING:
    from ..client import Five9AdminClient


class AniGroup(Resource):
    """An ANI (Automatic Number Identification) group for routing."""

    _id_field = "aniGroupId"

    @staticmethod
    def _coerce_id_value(value) -> str | None:
        if isinstance(value, (str, int)):
            return str(value)
        if isinstance(value, dict):
            for nested_key in ("aniGroupId", "id", "groupId", "uri"):
                nested_value = value.get(nested_key)
                if isinstance(nested_value, (str, int)):
                    if nested_key == "uri":
                        return str(nested_value).rstrip("/").split("/")[-1]
                    return str(nested_value)
        return None

    @property
    def id(self) -> str:
        """Resolve ANI group ID across inconsistent payload shapes."""
        for key in ("aniGroupId", "id", "aniGroup", "groupId", "aniGroupName", "name"):
            value = self._coerce_id_value(self._data.get(key))
            if value:
                return value
        uri = self._data.get("uri")
        if isinstance(uri, str) and uri:
            return uri.rstrip("/").split("/")[-1]
        raise KeyError("aniGroupId")

    def _group_url(self, suffix: str = "") -> str:
        return self._client._url(
            f"/routes/v1/domains/{self._client.domain_id}/ani-groups/{self.id}{suffix}"
        )

    @property
    def prefixes(self) -> SubResourceManager:
        """Access prefixes in this ANI group."""
        path = f"/routes/v1/domains/{self._client.domain_id}/ani-groups/{self.id}/prefixes"
        return SubResourceManager(self._client, path)

    @property
    def campaign_profiles(self) -> list:
        """Fetch campaign profiles linked to this ANI group."""
        resp = self._client.session.get(self._group_url("/campaign-profiles"))
        check_response(resp)
        return resp.json().get("items", [])

    def add_ani(self, prefix: str, ani: str) -> None:
        """Map an ANI to a prefix in this ANI group."""
        resp = self._client.session.post(
            self._group_url(f"/prefixes/{prefix}/anis/{ani}")
        )
        check_response(resp)

    def add_prefix(self, prefix: str) -> None:
        """Create/attach a prefix in this ANI group."""
        resp = self._client.session.post(self._group_url(f"/prefixes/{prefix}"))
        check_response(resp)

    def remove_prefix(self, prefix: str) -> None:
        """Remove a prefix from this ANI group."""
        resp = self._client.session.delete(self._group_url(f"/prefixes/{prefix}"))
        check_response(resp)

    def remove_ani(self, prefix: str, ani: str) -> None:
        """Remove an ANI-to-prefix mapping from this ANI group."""
        resp = self._client.session.delete(
            self._group_url(f"/prefixes/{prefix}/anis/{ani}")
        )
        check_response(resp)

    def delete(self) -> None:
        """Delete this ANI group."""
        resp = self._client.session.delete(self._group_url())
        check_response(resp)


class AniSettingsAccessor(SingleResourceAccessor):
    """A campaign profile's ANI settings (routes/v1 ani-settings).

    The PUT body is shaped differently from the GET response: GET nests
    ``aniGroup`` objects and reports ``*Owned`` flags, while PUT expects flat
    ``aniGroupId`` keys. ``update_settings`` bridges the two so callers can
    change individual values without rebuilding the whole payload.
    """

    @staticmethod
    def to_update_payload(current: Dict[str, Any]) -> Dict[str, Any]:
        """Convert a GET response into the equivalent PUT body."""
        outbound = current.get("outboundCalls", {})
        transfers = current.get("transfersAndConferences", {})
        callbacks = current.get("queueCallbacks", {})

        out: Dict[str, Any] = {}
        out_group = outbound.get("aniGroup") or {}
        if out_group.get("aniGroupId"):
            out["aniGroupId"] = out_group["aniGroupId"]
            out["applyAniGroupToManualCalls"] = out_group.get("applyToManualCalls", False)
        for key in ("agentDidNumber", "defaultAni", "applyContactFieldToManualCalls"):
            if key in outbound:
                out[key] = outbound[key]

        xfer: Dict[str, Any] = {}
        xfer_group = transfers.get("aniGroup") or {}
        if xfer_group.get("aniGroupId"):
            xfer["aniGroupId"] = xfer_group["aniGroupId"]
        for key in ("defaultAniForTransfers", "defaultAniForConferences"):
            if key in transfers:
                xfer[key] = transfers[key]

        cb = {k: v for k, v in callbacks.items() if k != "defaultAniOwned"}

        payload: Dict[str, Any] = {}
        if out:
            payload["outboundCalls"] = out
        if xfer:
            payload["transfersAndConferences"] = xfer
        if cb:
            payload["queueCallbacks"] = cb
        return payload

    def update_settings(
        self,
        ani_group_id: Optional[str] = None,
        default_ani: Optional[str] = None,
        apply_ani_group_to_manual_calls: Optional[bool] = None,
        apply_contact_field_to_manual_calls: Optional[bool] = None,
        agent_did_number: Optional[bool] = None,
        transfer_ani_group_id: Optional[str] = None,
        default_ani_for_transfers: Optional[str] = None,
        default_ani_for_conferences: Optional[str] = None,
        queue_callback_ani_selection: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Read-modify-write the ANI settings; only non-None args change.

        Args:
            ani_group_id: ANI group for outbound calls.
            default_ani: Default E.164 ANI for outbound calls.
            transfer_ani_group_id: ANI group for transfers/conferences.
                Defaults to ``ani_group_id`` when that is given.
            default_ani_for_transfers: E.164 ANI for transfers. Defaults to
                ``default_ani`` when that is given.
            default_ani_for_conferences: E.164 ANI for conferences. Defaults
                to ``default_ani`` when that is given.
            queue_callback_ani_selection: e.g. ``USE_INBOUND_CAMPAIGN_DNIS``.

        Returns:
            The updated settings as returned by the API.
        """
        payload = self.to_update_payload(self.get())
        out = payload.setdefault("outboundCalls", {})
        xfer = payload.setdefault("transfersAndConferences", {})

        if transfer_ani_group_id is None:
            transfer_ani_group_id = ani_group_id
        if default_ani_for_transfers is None:
            default_ani_for_transfers = default_ani
        if default_ani_for_conferences is None:
            default_ani_for_conferences = default_ani

        for target, key, value in (
            (out, "aniGroupId", ani_group_id),
            (out, "defaultAni", default_ani),
            (out, "applyAniGroupToManualCalls", apply_ani_group_to_manual_calls),
            (out, "applyContactFieldToManualCalls", apply_contact_field_to_manual_calls),
            (out, "agentDidNumber", agent_did_number),
            (xfer, "aniGroupId", transfer_ani_group_id),
            (xfer, "defaultAniForTransfers", default_ani_for_transfers),
            (xfer, "defaultAniForConferences", default_ani_for_conferences),
        ):
            if value is not None:
                target[key] = value
        if queue_callback_ani_selection is not None:
            payload.setdefault("queueCallbacks", {})[
                "aniSelection"
            ] = queue_callback_ani_selection

        return self.update(payload)
