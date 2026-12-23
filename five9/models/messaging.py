"""Messaging resources: opt-in/out, send-SMS, open messaging chats."""

from typing import TYPE_CHECKING, Any
from ..resources import (
    Resource, ResourceManager, SingleResourceAccessor, SubCollection,
    SubResourceManager, check_response,
)

if TYPE_CHECKING:
    from ..client import Five9AdminClient

_OPT = "/opt-in/v1/domains/{domain_id}"
_SMS = "/send-sms/v1/domains/{domain_id}"
_MSG = "/messaging-service/v1/domains/{domain_id}"


# -- opt-in / opt-out -----------------------------------------------------


class Keyword(Resource):
    """An opt-in/opt-out keyword."""

    _id_field = "keywordId"

    campaigns = SubCollection(f"{_OPT}/keywords/{{id}}/campaigns")  # .add/.remove(campaign_id)


class ConsentGroup(Resource):
    """A consent group (no delete in the official API)."""

    _id_field = "consentGroupId"

    campaigns = SubCollection(f"{_OPT}/consent-groups/{{id}}/campaigns")


class OptInEntries:
    """Opt-in entries across channels (``optin-entries`` and ``optinlist/{channel}``)."""

    def __init__(self, client: "Five9AdminClient"):
        self._client = client
        self.all = ResourceManager(client, f"{_OPT}/optin-entries")

    def history(self, client_handle: str, **params) -> list:
        """GET optin-entries/{clientHandle}/optin-histories."""
        path = f"{_OPT}/optin-entries/{client_handle}/optin-histories".format(
            domain_id=self._client.domain_id
        )
        return SubResourceManager(self._client, path).list(**params)

    def channel(self, channel: str) -> ResourceManager:
        """Entries for one channel; ``.list()``, ``.get(handle)``, ``.update(handle, body)``."""
        return ResourceManager(self._client, f"{_OPT}/optinlist/{channel}/entries")

    def channel_history(self, channel: str, client_handle: str, **params) -> list:
        path = f"{_OPT}/optinlist/{channel}/entries/{client_handle}/history".format(
            domain_id=self._client.domain_id
        )
        return SubResourceManager(self._client, path).list(**params)


# -- send SMS -------------------------------------------------------------


class SendSmsTask(Resource):
    """A bulk send-SMS task (``send-sms-tasks``)."""

    _id_field = "sendSmsTaskId"

    messages = SubCollection(f"{_SMS}/send-sms-tasks/{{id}}/messages")  # .remove(message_id)


class SmsTask(Resource):
    """A send-SMS task (``tasks``); cancelable."""

    _id_field = "taskId"

    messages = SubCollection(f"{_SMS}/tasks/{{id}}/messages")

    def cancel(self):
        """POST /tasks/{id}:cancel."""
        return self.action("cancel")


# -- open messaging -------------------------------------------------------


class Chat(Resource):
    """An open-messaging chat."""

    _id_field = "chatId"

    sessions = SubCollection(f"{_MSG}/chats/{{id}}/sessions")
    messages = SubCollection(f"{_MSG}/chats/{{id}}/messages")
    attachments = SubCollection(f"{_MSG}/chats/{{id}}/attachments")
    chat_extensions = SubCollection(f"{_MSG}/chats/{{id}}/chat-extensions")

    def _chat_path(self, suffix: str) -> str:
        return self._client._url(
            f"{_MSG}/chats/{self.id}{suffix}".format(domain_id=self._client.domain_id)
        )

    def typing(self, payload: dict | None = None):
        """POST /chats/{id}:typing."""
        check_response(self._client.session.post(self._chat_path(":typing"), json=payload))

    def terminate(self, payload: dict | None = None):
        """POST /chats/{id}:terminate."""
        check_response(self._client.session.post(self._chat_path(":terminate"), json=payload))

    def acknowledge(self, message_id: str, status: str, payload: dict | None = None):
        """POST messages/{id}:acknowledge-{sent|delivered|read|failed}."""
        return self.messages.item_action(message_id, f"acknowledge-{status}", payload=payload)

    def attachment_uris(self, attachment_id: str) -> dict:
        """GET attachments/{id}/uris — signed upload/download URLs."""
        path = f"{_MSG}/chats/{self.id}/attachments/{attachment_id}/uris".format(
            domain_id=self._client.domain_id
        )
        return SingleResourceAccessor(self._client, path).get()


class ChatManager(ResourceManager):
    def __init__(self, client: "Five9AdminClient"):
        super().__init__(client, f"{_MSG}/chats", Chat)

    def start(self, delivery_profile_id: str, payload: dict) -> Any:
        """POST /delivery-profiles/{id}/chats — begin a new chat."""
        path = f"{_MSG}/delivery-profiles/{delivery_profile_id}/chats".format(
            domain_id=self._client.domain_id
        )
        resp = self._client.session.post(self._client._url(path), json=payload)
        check_response(resp)
        return self._wrap(resp.json())


def messaging_managers(client: "Five9AdminClient") -> dict:
    return {
        "keywords": ResourceManager(client, f"{_OPT}/keywords", Keyword),
        "consent_groups": ResourceManager(client, f"{_OPT}/consent-groups", ConsentGroup),
        "optin_entries": OptInEntries(client),
        "send_sms_tasks": ResourceManager(client, f"{_SMS}/send-sms-tasks", SendSmsTask),
        "sms_tasks": ResourceManager(client, f"{_SMS}/tasks", SmsTask),
        "chats": ChatManager(client),
    }
