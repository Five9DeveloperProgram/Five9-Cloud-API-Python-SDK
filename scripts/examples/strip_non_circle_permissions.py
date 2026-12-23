#!/usr/bin/env python3
"""
Report, and optionally remove, users' permission grants that do not come from a circle.

With --add-circle (repeatable), users are first added to those circles, and
nothing is removed until the circles' grants show up on the user. The report
previews the result without adding anyone.

Removed with --apply, in this order:
  * the user's user profile membership, if any (permissions cannot be removed
    while it is in place); permissions are re-read afterwards
  * permissions assigned directly to the user
  * roles whose assignment sources include "direct"
  * applications and application sets assigned directly, but only for users
    whose circle grants application access (otherwise they could not log in)

Never touched: skills, and the VCC system roles (Agent, DomainAdmin,
DomainSupervisor), which the ACL API refuses to unassign. Role sets are not edited
directly; in the data seen so far they mirror the user's roles.

Output: --username prints the full report. --csv shows progress bars and a short
tally, and writes the per-user detail to logs/.

Usage (report only unless --apply is given):
  python scripts/examples/strip_non_circle_permissions.py --username jdoe@acme \
    --login --api-host https://api.alpha.us.five9.net

  # Many users: a CSV with a "username" column, or one username per line.
  python scripts/examples/strip_non_circle_permissions.py --csv users.csv \
    --login --api-host https://api.alpha.us.five9.net

  # Add circles first. A CSV may also have a "circles" column for per-user
  # circles, separated by ";" (added on top of any --add-circle):
  #   username,circles
  #   jdoe@acme,Standard Agent
  #   asmith@acme,Standard Agent;Supervisor
  ... --csv users.csv --add-circle "Standard Agent" --add-circle "Supervisor"

  # Remove, after a single confirmation prompt:
  ... --csv users.csv --apply
"""

import argparse
import csv
import json
import logging
import sys
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

from tqdm import tqdm

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))

from five9 import Five9AdminClient
from five9.resources import Five9APIError, SubResourceManager, check_response
from scripts.common import setup_logging

logger = logging.getLogger(__name__)


VCC_SYSTEM_ROLES = {"Agent", "DomainAdmin", "DomainSupervisor"}
# While a user holds this, the API rejects removing some other admin permissions.
FULL_ADMIN = "vcc.domainadmin.full-permissions"


class UI:
    """Console output plus two progress bars: users overall, and the current
    user's direct permissions being removed."""

    def __init__(self):
        self.verbose = True
        self.users_bar = self.user_bar = None
        self.name = ""

    def detail(self, message: str) -> None:
        """Per-user detail: shown for a single user, only logged for a CSV."""
        logger.log(logging.INFO if self.verbose else logging.DEBUG, "%s", message)

    def notice(self, message: str) -> None:
        """Always shown. Long API errors are cut short on screen, not in the log."""
        logger.warning("%s", message, extra={"truncate": not self.verbose})

    def start(self, label: str, total: int) -> None:
        if total > 1 or (total and not self.verbose):
            self.users_bar = tqdm(total=total, desc=label, unit="user", position=0,
                                  disable=None)

    def user(self, name: str) -> None:
        self.name = name

    def stage(self, label: str) -> None:
        """Say what is happening to the current user, beside the users bar."""
        if self.users_bar is not None:
            self.users_bar.set_postfix_str(f"{self.name}: {label}")

    def removing(self, total: int) -> None:
        self.stage("removing")
        self.user_bar = tqdm(total=total, desc=f"  {self.name}", unit="perm", leave=False,
                             disable=None, position=1 if self.users_bar is not None else 0)

    def removed(self) -> None:
        if self.user_bar is not None:
            self.user_bar.update()

    def close_user_bar(self) -> None:
        if self.user_bar is not None:
            self.user_bar.close()
            self.user_bar = None

    def end_user(self) -> None:
        self.close_user_bar()
        if self.users_bar is not None:
            self.users_bar.update()

    def finish(self) -> None:
        self.close_user_bar()
        if self.users_bar is not None:
            self.users_bar.close()
            self.users_bar = None


ui = UI()


def source_rels(entry: dict) -> set:
    return {s.get("rel") for s in entry.get("assignmentSources") or []}


def build_app_plan(applications: list, application_sets: list) -> dict:
    """Work out which direct application access to remove."""
    # Application sets call their sources "links"; applications "assignmentSources".
    sets = {a["setId"]: {l.get("rel") for l in a.get("links") or []} for a in application_sets}
    circle = any("circle" in r for r in sets.values()) or any(
        "circle" in source_rels(a) for a in applications
    )
    remove_sets = sorted(i for i, r in sets.items() if circle and "direct" in r)
    going_sets = {i for i in remove_sets if sets[i] == {"direct"}}

    remove_apps, kept, lost, other = [], [], [], []
    for app in applications:
        app_id, rels = app["appId"], source_rels(app)
        if circle and "direct" in rels:
            remove_apps.append(app_id)
        via = {a.get("id") for a in app.get("assignmentSources") or [] if a.get("rel") == "set"}
        goes = circle and (
            rels == {"direct"} or (rels - {"direct"} == {"set"} and via <= going_sets)
        )
        (lost if goes else kept).append(app_id)
        if rels and not rels & {"circle", "direct"}:
            other.append(f"application {app_id} [{', '.join(sorted(map(str, rels)))}]")
    other += [
        f"application set {i} [{', '.join(sorted(map(str, r)))}]"
        for i, r in sets.items() if r and not r & {"circle", "direct"}
    ]
    return {
        "has_circle_app": circle,
        "remove_applications": sorted(remove_apps),
        "remove_application_sets": remove_sets,
        "going_application_sets": going_sets,
        "kept_apps": sorted(kept),
        "lost_apps": sorted(lost),
        "other_app_sources": other,
    }


def build_plan(permissions_roles: list, roles: list,
               applications: list = (), application_sets: list = ()) -> dict:
    """Work out what to remove and which permissions the user ends up with."""
    direct_roles = [r for r in roles if "direct" in source_rels(r)]
    remove_roles = [r for r in direct_roles if r["role"] not in VCC_SYSTEM_ROLES]
    # A role that also has another source (e.g. a circle) survives losing "direct".
    going = {r["role"] for r in remove_roles if source_rels(r) == {"direct"}}

    apps = build_app_plan(applications, application_sets)
    direct, lost, kept = [], [], []
    for p in permissions_roles:
        name = p["permission"]
        if p.get("assignedDirectly"):
            direct.append(name)
        survives = any(
            a.get("applicationSetId") not in apps["going_application_sets"]
            for a in p.get("applicationSets") or []
        ) or any(
            r["role"] not in going for r in p.get("roles") or []
        )
        (kept if survives else lost).append(name)

    return {
        **apps,
        "remove_permissions": sorted(direct, key=lambda n: (n != FULL_ADMIN, n)),
        "vcc_roles_left": sorted(
            r["role"] for r in direct_roles if r["role"] in VCC_SYSTEM_ROLES
        ),
        "remove_roles": remove_roles,
        # Neither circle nor direct (e.g. "set", "user-profile"): left in place.
        "other_source_roles": [
            r for r in roles if not source_rels(r) & {"circle", "direct"}
        ],
        "kept": sorted(kept),
        "lost": sorted(lost),
        "has_circle_role": any("circle" in source_rels(r) for r in roles),
    }


def read_user_circles(path: Path) -> dict:
    """{lowercased username: [circle names]} from the optional "circles" column."""
    with open(path, newline="", encoding="utf-8-sig") as f:
        rows = [r for r in csv.reader(f) if any(c.strip() for c in r)]
    header = [c.strip().lower() for c in rows[0]] if rows else []
    if "username" not in header or "circles" not in header:
        return {}
    user_at, circles_at = header.index("username"), header.index("circles")
    wanted = {}
    for row in rows[1:]:
        if len(row) <= max(user_at, circles_at):
            continue
        names = [n.strip() for n in row[circles_at].split(";") if n.strip()]
        wanted.setdefault(row[user_at].strip().lower(), []).extend(names)
    return wanted


def resolve_circles(client: Five9AdminClient, names: list) -> list:
    """Look up circles by name, along with what each one grants."""
    if not names:
        return []
    all_circles = client.circles.list()
    resolved = []
    for name in dict.fromkeys(n.strip().lower() for n in names):
        matches = [c for c in all_circles if c["name"].lower() == name]
        if len(matches) != 1 or matches[0].get("status") != "ACTIVE":
            available = ", ".join(sorted(c["name"] for c in all_circles))
            logger.error(f"no single active circle named {name!r}. Circles: {available}")
            sys.exit(1)
        circle = matches[0]
        role_sets, application_sets = [], []
        for item in circle.members("roles").list():
            detail = client.role_sets.get(item["id"])
            role_sets.append({
                "id": item["id"], "name": item.get("name"),
                "permissions": [p["permission"] for p in detail.get("permissions") or []],
            })
        for item in circle.members("application-sets").list():
            detail = client.application_sets.get(item["id"])
            application_sets.append({
                "id": item["id"],
                "apps": [a["appId"] for a in detail.get("applications") or []],
                "permissions": [p["permission"] for p in detail.get("permissions") or []],
            })
        resolved.append({"id": circle.id, "name": circle["name"],
                         "role_sets": role_sets, "application_sets": application_sets})
    return resolved


def missing_circles(state: dict, circles: list) -> list:
    member_of = {c["id"] for c in state["circles"]}
    return [c for c in circles if c["id"] not in member_of]


def preview_state(state: dict, circles: list) -> dict:
    """A copy of ``state`` as it should look once the user joins ``circles``."""
    new = json.loads(json.dumps(state))
    roles = {r["role"]: r for r in new["roles"]}
    perms = {p["permission"]: p for p in new["permissions_roles"]}
    app_sets = {a["setId"]: a for a in new["application_sets"]}
    apps = {a["appId"]: a for a in new["applications"]}

    def permission(name):
        return perms.setdefault(name, {"permission": name, "assignedDirectly": False,
                                       "roles": [], "applicationSets": []})

    for circle in circles:
        source = {"rel": "circle", "id": circle["id"]}
        new["circles"].append({"id": circle["id"], "name": circle["name"]})
        for role_set in circle["role_sets"]:
            role = roles.setdefault(role_set["id"], {
                "role": role_set["id"], "name": role_set["name"], "assignmentSources": []})
            role["assignmentSources"] = (role.get("assignmentSources") or []) + [source]
            for name in role_set["permissions"]:
                entry = permission(name)
                entry["roles"] = (entry.get("roles") or []) + [{"role": role_set["id"]}]
        for app_set in circle["application_sets"]:
            entry = app_sets.setdefault(app_set["id"], {"setId": app_set["id"], "links": []})
            entry["links"] = (entry.get("links") or []) + [source]
            for name in app_set["permissions"]:
                item = permission(name)
                item["applicationSets"] = (item.get("applicationSets") or []) + [
                    {"applicationSetId": app_set["id"]}]
            for app_id in app_set["apps"]:
                app = apps.setdefault(app_id, {"appId": app_id, "assignmentSources": []})
                app["assignmentSources"] = (app.get("assignmentSources") or []) + [
                    source, {"rel": "set", "id": app_set["id"]}]

    new.update(roles=list(roles.values()), permissions_roles=list(perms.values()),
               application_sets=list(app_sets.values()), applications=list(apps.values()))
    return new


def add_circles(client: Five9AdminClient, uid: str, circles: list,
                attempts: int = 10, delay: float = 3.0) -> dict:
    """Add the user to ``circles`` and wait until their grants appear."""
    ui.stage("adding circles")
    for circle in circles:
        path = f"/circles/v1/domains/{client.domain_id}/circles/{circle['id']}/users"
        SubResourceManager(client, path).add(uid)
        ui.detail(f"  Added to circle {circle['name']!r}.")

    for attempt in range(attempts):
        ui.stage("waiting for circle grants")
        state = fetch_state(client, uid)
        roles = {r["role"] for r in state["roles"] if "circle" in source_rels(r)}
        sets = {a["setId"] for a in state["application_sets"]
                if "circle" in {l.get("rel") for l in a.get("links") or []}}
        if not missing_circles(state, circles) and all(
            {r["id"] for r in c["role_sets"]} <= roles
            and {a["id"] for a in c["application_sets"]} <= sets
            for c in circles
        ):
            return state
        if attempt < attempts - 1:
            time.sleep(delay)
    raise RuntimeError("added to circle, but its grants never appeared; nothing removed")


def read_usernames(path: Path) -> list:
    """Read usernames from a "username" column, or the only column if unheaded."""
    with open(path, newline="", encoding="utf-8-sig") as f:
        rows = [r for r in csv.reader(f) if any(c.strip() for c in r)]
    if not rows:
        sys.exit(f"ERROR: {path} is empty.")
    header = [c.strip().lower() for c in rows[0]]
    if "username" in header:
        column, rows = header.index("username"), rows[1:]
    elif len(header) == 1:
        column = 0
    else:
        sys.exit(f'ERROR: {path} has several columns but none is named "username".')
    names = [r[column].strip() for r in rows if len(r) > column and r[column].strip()]
    return list({n.lower(): n for n in names}.values())  # de-duplicate, keep order


def resolve_usernames(users: list, names: list) -> tuple:
    """Match usernames (case-insensitively) to UIDs. Returns (found, problems)."""
    index = {}
    for u in users:
        index.setdefault((u.get("username") or "").lower(), []).append(u["userUID"])
    found, problems = [], {}
    for name in names:
        uids = index.get(name.lower(), [])
        if len(uids) == 1:
            found.append((name, uids[0]))
        else:
            problems[name] = "not found" if not uids else f"matches {len(uids)} users"
    return found, problems


def user_profile_name(client: Five9AdminClient, profile_id: str) -> str:
    """The official API has no single-profile GET, so filter the list by ID."""
    page = client.official.users.get_user_profiles(userProfileId=profile_id)
    for profile in page.get("items", []):
        if profile.get("userProfileId") == profile_id:
            return profile.get("name") or profile_id
    return profile_id


def fetch_state(client: Five9AdminClient, uid: str) -> dict:
    user = client.users.get(uid)
    resp = client.session.get(
        client._url(f"/acl/v1/domains/{client.domain_id}/users"),
        params={"userUID": uid},
    )
    check_response(resp)
    records = [r for r in resp.json().get("items", []) if r.get("userUID") == uid]
    if len(records) != 1:
        raise RuntimeError(f"expected one ACL record, got {len(records)}")
    profile_id = (user.get("vcc") or {}).get("userProfileId")
    return {
        "userProfileId": profile_id,
        "userProfileName": (
            user_profile_name(client, profile_id) if profile_id else None
        ),
        "circles": user.circles.list(),
        "permissions_roles": user.permissions_roles,
        "roles": records[0].get("roles") or [],
        "role_sets": user.role_sets.list(),
        "applications": records[0].get("applications") or [],
        "application_sets": user.application_sets.list(),
    }


def plan_for(state: dict) -> dict:
    return build_plan(state["permissions_roles"], state["roles"],
                      state["applications"], state["application_sets"])


def skip_reason(state: dict, plan: dict) -> str | None:
    """Why it is not safe to remove anything from this user, if it isn't."""
    if not state["circles"]:
        return "user is in no circle"
    if not plan["has_circle_role"]:
        return "no role shows a circle source"
    return None


def other_sources(plan: dict) -> str:
    return "; ".join([
        f"{r.get('name')} [{', '.join(sorted(map(str, source_rels(r))))}]"
        for r in plan["other_source_roles"]
    ] + plan["other_app_sources"])


def print_report(state: dict, plan: dict) -> None:
    ui.detail("\nCircles: " + (", ".join(c["name"] for c in state["circles"]) or "(none)"))

    ui.detail(f"User profile: {state['userProfileName'] or '(none)'}")

    ui.detail("\nRoles:")
    for r in state["roles"]:
        ui.detail(f"  {r.get('name')}  [sources: {', '.join(sorted(map(str, source_rels(r))))}]")

    if other_sources(plan):
        ui.detail(f"\nNot from a circle, but NOT removed: {other_sources(plan)}")

    if plan["has_circle_app"]:
        ui.detail("\nApplications kept: " + (", ".join(plan["kept_apps"]) or "(none)"))
        ui.detail("Applications the user would lose: " + (", ".join(plan["lost_apps"]) or "(none)"))
    else:
        ui.detail("\nApplications not modified: the circle grants no application access.")

    if plan["vcc_roles_left"]:
        ui.detail("\nVCC system roles left in place: " + ", ".join(plan["vcc_roles_left"]))

    ui.detail(f"\nPermissions kept after removal ({len(plan['kept'])}):")
    for name in plan["kept"]:
        ui.detail(f"  {name}")
    ui.detail(f"\nPermissions the user would lose ({len(plan['lost'])}):")
    for name in plan["lost"]:
        ui.detail(f"  {name}")
    ui.detail(
        f"\nTo remove: {len(plan['remove_permissions'])} direct permissions, "
        f"{len(plan['remove_roles'])} directly assigned roles, "
        f"{len(plan['remove_applications'])} applications, "
        f"{len(plan['remove_application_sets'])} application sets."
    )


def remove_profile_and_replan(client: Five9AdminClient, uid: str, state: dict) -> dict:
    """Take the user out of their user profile, then plan again from fresh data."""
    ui.stage("removing user profile")
    client.official.users.disassociate_profile(state["userProfileId"], uid)
    ui.detail(f"  Removed from user profile {state['userProfileName']!r}.")
    ui.stage("re-reading permissions")
    fresh = fetch_state(client, uid)
    if fresh["userProfileId"]:
        raise RuntimeError("user still shows a user profile after removing it")
    plan = plan_for(fresh)
    reason = skip_reason(fresh, plan)
    if reason:
        raise RuntimeError(f"profile removed, but permissions left alone: {reason}")
    ui.detail(f"  Re-read permissions: keeps {len(plan['kept'])}, loses {len(plan['lost'])}.")
    return plan


def apply_plan(client: Five9AdminClient, uid: str, plan: dict) -> str:
    """Remove the planned grants, re-read the permissions, and describe the result."""
    user = client.users.get(uid)
    targets = [(user.permissions, p) for p in plan["remove_permissions"]]
    targets += [(user.roles, r["role"]) for r in plan["remove_roles"]]
    targets = [(c.remove, item, item) for c, item in targets]
    for set_id in plan["remove_application_sets"]:
        members = SubResourceManager(
            client, f"/acl/v1/domains/{client.domain_id}/application-sets/{set_id}/users"
        )
        targets.append((members.remove, uid, f"application set {set_id}"))
    targets += [(user.applications.remove, a, a) for a in plan["remove_applications"]]
    failures, already_gone = [], 0
    # The bar counts direct permissions only; they come first in ``targets``.
    permission_count = len(plan["remove_permissions"])
    ui.removing(permission_count)
    for index, (remove, key, item) in enumerate(targets):
        if index == permission_count:
            ui.stage("removing roles and apps")
        try:
            remove(key)
        except Five9APIError as exc:
            # Removing one grant can take others with it; the re-read below confirms.
            if exc.response is not None and exc.response.status_code == 404:
                already_gone += 1
                continue
            failures.append(item)
            ui.detail(f"  FAILED {item}: {exc}")
        except Exception as exc:  # keep going; report every failure at the end
            failures.append(item)
            ui.detail(f"  FAILED {item}: {exc}")
        finally:
            if index < permission_count:
                ui.removed()

    ui.stage("verifying")
    after = {p["permission"] for p in user.permissions_roles}
    missing = sorted(set(plan["kept"]) - after)
    remaining = sorted(set(plan["lost"]) & after)
    removed = len(targets) - len(failures) - already_gone
    ui.detail(f"  Removed {removed} of {len(targets)} grants; {already_gone} were already gone.")
    ui.detail(f"  Expected to keep but missing: {missing or 'none'}")
    ui.detail(f"  Expected to lose but still present: {remaining or 'none'}")
    apps_now = {a["appId"] for a in fetch_state(client, uid)["applications"]}
    apps_missing = sorted(set(plan["kept_apps"]) - apps_now)
    apps_remaining = sorted(set(plan["lost_apps"]) & apps_now)
    ui.detail(f"  Applications expected to keep but missing: {apps_missing or 'none'}")
    ui.detail(f"  Applications expected to lose but still present: {apps_remaining or 'none'}")
    if failures or missing or remaining or apps_missing or apps_remaining:
        return "CHECK: removal incomplete or unexpected"
    return "removed"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("domain_id", nargs="?", help="Required without --login.")
    who = parser.add_mutually_exclusive_group(required=True)
    who.add_argument("--username", help="A single username.")
    who.add_argument("--csv", type=Path, help="CSV file of usernames.")
    parser.add_argument("--add-circle", action="append", default=[], metavar="NAME",
                        help="Add users to this circle first. Repeatable.")
    parser.add_argument("--login", action="store_true", help="Log in instead of using auth.token.")
    parser.add_argument("--api-host", help="API host URL.")
    parser.add_argument("--apply", action="store_true", help="Actually remove grants.")
    args = parser.parse_args()

    if not args.login and not args.domain_id:
        parser.error("domain_id is required when not using --login")
    names = read_usernames(args.csv) if args.csv else [args.username.strip()]

    stamp = f"{datetime.now():%Y%m%d_%H%M%S}"
    log_file = setup_logging("strip_non_circle", stamp)
    log_dir = log_file.parent  # backups and the summary are written here too

    if args.login:
        client = Five9AdminClient.from_credentials(api_host=args.api_host)
    else:
        extra = {"api_url": args.api_host} if args.api_host else {}
        client = Five9AdminClient(domain_id=args.domain_id, **extra)

    per_user = read_user_circles(args.csv) if args.csv else {}
    # Resolve every name up front, so a typo stops the run before any change.
    every_name = args.add_circle + [n for wanted in per_user.values() for n in wanted]
    circles = {c["name"].lower(): c for c in resolve_circles(client, every_name)}

    logger.info(f"Looking up {len(names)} username(s)...")
    found, problems = resolve_usernames(client.users.list(), names)
    # Stripping your own grants could remove the access needed to finish the run.
    me = client.unofficial.whoami()["username"].lower() if args.apply else None

    ui.verbose = bool(args.username)
    results = {name: {"username": name, "status": why} for name, why in problems.items()}
    for name, why in problems.items():
        ui.notice(f"SKIP {name}: {why}")

    summary = log_dir / f"strip_non_circle_summary_{stamp}.csv"

    def write_summary():
        with open(summary, "w", newline="", encoding="utf-8") as f:
            fields = ["username", "userUID", "status", "circles", "circles_to_add",
                      "user_profile", "userProfileId", "kept", "lost", "lost_permissions",
                      "other_source_roles", "apps_kept", "apps_lost"]
            writer = csv.DictWriter(f, fieldnames=fields)
            writer.writeheader()
            writer.writerows(results[n] for n in names if n in results)

    ready = []
    ui.start("Checking users", len(found))
    for name, uid in found:
        row = results[name] = {"username": name, "userUID": uid}
        ui.user(name)
        try:
            ui.stage("reading")
            state = fetch_state(client, uid)
            wanted = dict.fromkeys(
                n.strip().lower() for n in args.add_circle + per_user.get(name.lower(), [])
            )
            joining = missing_circles(state, [circles[n] for n in wanted])
            expected_state = preview_state(state, joining) if joining else state
            plan = plan_for(expected_state)
            backup = log_dir / f"permissions_{uid}_{stamp}.json"
            backup.write_text(json.dumps(state, indent=2))
        except Exception as exc:
            row["status"] = f"error: {exc}"
            ui.notice(f"SKIP {name}: {row['status']}")
            ui.end_user()
            continue
        ui.end_user()

        reason = skip_reason(expected_state, plan)
        if name.lower() == me:
            reason = "this is the account you are logged in as"
        row.update(
            circles="; ".join(c["name"] for c in state["circles"]),
            circles_to_add="; ".join(c["name"] for c in joining),
            user_profile=state["userProfileName"] or "",
            userProfileId=state["userProfileId"] or "",
            kept=len(plan["kept"]),
            lost=len(plan["lost"]),
            lost_permissions="; ".join(plan["lost"]),
            other_source_roles=other_sources(plan),
            apps_kept="; ".join(plan["kept_apps"]),
            apps_lost="; ".join(plan["lost_apps"]),
            status=f"skip: {reason}" if reason else "report only",
        )
        if args.username:
            if joining:
                ui.detail("\nPreview, as if added to: " + ", ".join(c["name"] for c in joining))
            print_report(expected_state, plan)
            ui.detail(f"\nCurrent state saved to {backup}")
        apps_note = (
            f"keeps {len(plan['kept_apps'])} apps, loses {len(plan['lost_apps'])}"
            if plan["has_circle_app"] else "apps unchanged (circle grants none)"
        )
        ui.detail(
            f"{name}: keeps {row['kept']} permissions, loses {row['lost']}; {apps_note}"
            + (
                f" (in user profile {state['userProfileName']!r}, which is removed first;"
                " counts are re-checked then)" if state["userProfileId"] else ""
            )
            + (f" (will not be changed: {reason})" if reason else "")
        )
        if other_sources(plan):
            ui.detail(f"  Not from a circle, but not removed: {other_sources(plan)}")
        if joining and not args.username:
            ui.detail(f"  Would first be added to: {row['circles_to_add']}")
        if not reason:
            ready.append((name, uid, state, plan, joining))

    ui.finish()
    write_summary()

    if not args.username:
        logger.info(f"\n{len(ready)} of {len(names)} user(s) can be changed. "
              f"Review before applying: {summary}")

    if args.apply and ready:
        expected = args.username or f"REMOVE {len(ready)}"
        action = "add circles and " if any(r[4] for r in ready) else ""
        if input(f"\nType '{expected}' to {action}remove grants from {len(ready)} user(s): ") == expected:
            ui.start("Updating users", len(ready))
            try:
                for name, uid, state, plan, joining in ready:
                    ui.user(name)
                    ui.detail(f"\n{name}:")
                    try:
                        in_profile = state["userProfileId"]
                        if joining:
                            state = add_circles(client, uid, joining)
                        if in_profile:
                            plan = remove_profile_and_replan(client, uid, state)
                        elif joining:
                            plan = plan_for(state)
                            reason = skip_reason(state, plan)
                            if reason:
                                raise RuntimeError(f"added to circle, nothing removed: {reason}")
                        if joining or in_profile:
                            results[name].update(
                                kept=len(plan["kept"]), lost=len(plan["lost"]),
                                lost_permissions="; ".join(plan["lost"]),
                                other_source_roles=other_sources(plan),
                                apps_kept="; ".join(plan["kept_apps"]),
                                apps_lost="; ".join(plan["lost_apps"]),
                            )
                        results[name]["status"] = apply_plan(client, uid, plan)
                        if results[name]["status"] != "removed":
                            ui.notice(f"{name}: {results[name]['status']}")
                    except Exception as exc:
                        results[name]["status"] = f"CHECK: error during removal: {exc}"
                        ui.notice(f"{name}: {results[name]['status']}")
                    ui.end_user()
            finally:  # keep a record even if the run is interrupted
                ui.finish()
                write_summary()
        else:
            logger.info("Aborted. Nothing was removed.")

    if not args.username:
        tally = Counter(r["status"].split(":")[0] for r in results.values())
        logger.info("\n" + ", ".join(f"{status}: {count}" for status, count in sorted(tally.items())))
        logger.info(f"Detail log: {log_file}")
    logger.info(f"\nSummary written to {summary}")
    if not args.apply:
        logger.info("Report only. Re-run with --apply to remove.")


if __name__ == "__main__":
    main()
