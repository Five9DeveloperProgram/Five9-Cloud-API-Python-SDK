"""ACL (Access Control) resource classes (official: acl-api)."""

from typing import TYPE_CHECKING
from ..resources import Resource, ResourceManager, SubCollection

if TYPE_CHECKING:
    from ..client import Five9AdminClient


class Role(Resource):
    """A role (system or custom) with associated permissions."""

    _id_field = "role"  # System roles use 'role', custom may use something else

    # .add(permission) / .remove(permission) edit a custom role's grants.
    permission_grants = SubCollection(
        "/acl/v1/domains/{domain_id}/roles/{id}/permissions"
    )

    @property
    def permissions(self) -> list:
        """Get permissions associated with this role."""
        return self._data.get("permissions", [])


class Permission(Resource):
    """An individual permission."""

    _id_field = "permission"


class Tag(Resource):
    """An ACL tag."""

    _id_field = "tagId"


class Application(Resource):
    """An application a user can be granted (read-only)."""

    _id_field = "appId"

    users = SubCollection("/acl/v1/domains/{domain_id}/applications/{id}/users")


class ApplicationSet(Resource):
    """A named set of applications."""

    _id_field = "applicationSetId"
    _id_aliases = ("setId",)

    # .add(uid) / .remove(uid)
    users = SubCollection("/acl/v1/domains/{domain_id}/application-sets/{id}/users")


class RoleSet(Resource):
    """A role set (read-only)."""

    _id_field = "roleId"
    _id_aliases = ("setId",)

    users = SubCollection("/acl/v1/domains/{domain_id}/role-sets/{id}/users")


def acl_managers(client: "Five9AdminClient") -> dict:
    """Build the ACL managers wired onto the client (see ``client.py``)."""
    p = "/acl/v1/domains/{domain_id}"
    return {
        "roles": ResourceManager(client, f"{p}/roles", Role),
        "system_roles": ResourceManager(client, f"{p}/system-roles", Role),
        "role_sets": ResourceManager(client, f"{p}/role-sets", RoleSet),
        "application_sets": ResourceManager(client, f"{p}/application-sets", ApplicationSet),
        "applications": ResourceManager(client, f"{p}/applications", Application),
        "acl_users": ResourceManager(client, f"{p}/users"),
        "tags": ResourceManager(client, f"{p}/tags", Tag),
        "permissions": ResourceManager(client, f"{p}/permissions", Permission),
    }
