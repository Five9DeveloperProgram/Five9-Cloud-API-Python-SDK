"""User resource class."""

from typing import TYPE_CHECKING
from ..resources import (
    Resource, ResourceManager, SubCollection, SubResourceManager,
    SingleResourceAccessor, check_response,
)

if TYPE_CHECKING:
    from ..client import Five9AdminClient


class User(Resource):
    """A Five9 user resource."""

    _id_field = "userUID"

    # -- user-management (official: user-management-api) -----------------
    idp_policies = SubCollection(
        "/users/v1/domains/{domain_id}/users/{id}/idp-policies"
    )  # .update(policy_id, payload) / .remove(policy_id)

    # -- ACL (official: acl-api); assign with .add(x) / .remove(x),
    #    bulk-copy from another user with .action("copy", payload=...) ------
    applications = SubCollection("/acl/v1/domains/{domain_id}/users/{id}/applications")
    application_sets = SubCollection("/acl/v1/domains/{domain_id}/users/{id}/application-sets")
    permissions = SubCollection("/acl/v1/domains/{domain_id}/users/{id}/permissions")
    roles = SubCollection("/acl/v1/domains/{domain_id}/users/{id}/roles")
    role_sets = SubCollection("/acl/v1/domains/{domain_id}/users/{id}/role-sets")
    tag_assignments = SubCollection("/acl/v1/domains/{domain_id}/users/{id}/tags")

    # -- agent-sessions (official: agent-sessions-api) -------------------
    reason_code_assignments = SubCollection(
        "/agent-sessions/v1/domains/{domain_id}/users/{id}/reason-codes"
    )  # .add(id) / .remove(id) / .action("copy", payload=...)
    reason_code_sets = SubCollection(
        "/agent-sessions/v1/domains/{domain_id}/users/{id}/reason-code-sets"
    )
    station_pools = SubCollection(
        "/agent-sessions/v1/domains/{domain_id}/users/{id}/station-pools"
    )
    call_forwarding = SubCollection(
        "/agent-sessions/v1/domains/{domain_id}/users/{id}/call-forwarding", single=True
    )

    # -- other services ---------------------------------------------------
    queues = SubCollection("/task-router/v1/domains/{domain_id}/users/{id}/queues")
    task_attributes = SubCollection(
        "/task-router/v1/domains/{domain_id}/users/{id}/attributes"
    )
    circles = SubCollection("/circles/v1/domains/{domain_id}/circles/users/{id}")

    def _user_action(self, name: str, method: str = "PUT", payload=None):
        return self._client.users.action(self.id, name, method=method, payload=payload)

    def activate(self):
        """PUT /users/{uid}:activate."""
        return self._user_action("activate")

    def deactivate(self):
        """PUT /users/{uid}:deactivate."""
        return self._user_action("deactivate")

    def unlock(self):
        """PUT /users/{uid}:unlock."""
        return self._user_action("unlock")

    def duplicate(self, payload: dict):
        """POST /users/{uid}:duplicate — create a user cloned from this one."""
        return self._user_action("duplicate", method="POST", payload=payload)

    def reset_password(self, payload: dict | None = None):
        """PUT /users/{uid}/password:reset."""
        url = self._client._url(
            f"/users/v1/domains/{self._client.domain_id}/users/{self.id}/password:reset"
        )
        resp = self._client.session.put(url, json=payload)
        check_response(resp)

    @property
    def skills(self) -> SubResourceManager:
        """Access skills assigned to this user."""
        path = f"/skills/v1/domains/{self._client.domain_id}/users/{self.id}/skills"
        return SubResourceManager(self._client, path)

    @property
    def agent_groups(self) -> SubResourceManager:
        """Access agent groups this user belongs to."""
        path = f"/agent-groups/v1/domains/{self._client.domain_id}/users/{self.id}/agent-groups"
        return SubResourceManager(self._client, path)

    @property
    def reason_codes(self) -> list:
        """Fetch reason codes assigned to this user."""
        path = f"/agent-sessions/v1/domains/{self._client.domain_id}/users/{self.id}/reason-codes"
        url = self._client._url(path)
        resp = self._client.session.get(url)
        check_response(resp)
        return resp.json().get("items", [])

    @property
    def permissions_roles(self) -> list:
        """Fetch this user's permissions and originating roles."""
        path = f"/acl/v1/domains/{self._client.domain_id}/users/{self.id}/permissions-roles"
        url = self._client._url(path)
        resp = self._client.session.get(url)
        check_response(resp)
        return resp.json().get("items", [])


class UserManager(ResourceManager):
    """Users, plus the bulk operations of the official user-management API."""

    def __init__(self, client: "Five9AdminClient"):
        super().__init__(client, "/users/v1/domains/{domain_id}/users", User)

    # spec: /users/v1/domains/{}/users/bulk
    def list_by_uids(self, user_uids: list, view: str = "basic"):
        """POST /users/bulk: fetch users by UID (read-only despite the POST).

        ``view`` is "minimum", "basic" or "all". The API caps one call at 500
        UIDs (1,000 for "minimum" only via the deprecated CSV field).
        """
        url = self._client._url(f"{self._resolve_path()}/bulk")
        resp = self._client.session.post(
            url, json={"userUIDs": list(user_uids)}, params={"view": view}
        )
        check_response(resp)
        return resp.json()


    # spec: /users/v1/domains/{}/migration-groups/{}/users:bulk-remove
    def bulk_remove_from_migration_group(self, group_id: str, payload: dict):
        """POST /migration-groups/{groupId}/users:bulk-remove."""
        url = self._client._url(
            f"/users/v1/domains/{self._client.domain_id}"
            f"/migration-groups/{group_id}/users:bulk-remove"
        )
        resp = self._client.session.post(url, json=payload)
        check_response(resp)
        return resp.json() if resp.content else None


class UserProfileManager(ResourceManager):
    """User profiles. The official API has no single-profile ``GET``."""

    def __init__(self, client: "Five9AdminClient"):
        super().__init__(client, "/users/v1/domains/{domain_id}/user-profiles", UserProfile)

    def get(self, resource_id, **params):
        raise NotImplementedError(
            "the official API cannot fetch one user profile; use .list() or "
            "client.unofficial.user_profiles.get(id)"
        )


class UserProfile(Resource):
    """A user profile (permission/skill template applied to users)."""

    _id_field = "userProfileId"

    users = SubCollection(
        "/users/v1/domains/{domain_id}/user-profiles/{id}/users"
    )
    role = SubCollection("/acl/v1/domains/{domain_id}/user-profiles/{id}/role", single=True)
    permissions = SubCollection(
        "/acl/v1/domains/{domain_id}/user-profiles/{id}/permissions"
    )
