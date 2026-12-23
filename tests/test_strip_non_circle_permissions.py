import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "examples"))

from strip_non_circle_permissions import build_plan, plan_for, preview_state, read_user_circles, read_usernames, resolve_usernames


def role(role_id, *rels):
    return {"role": role_id, "assignmentSources": [{"rel": r} for r in rels]}


def perm(name, direct=False, roles=()):
    return {"permission": name, "assignedDirectly": direct,
            "applicationSets": [], "roles": [{"role": r} for r in roles]}


def test_keeps_only_grants_with_a_non_direct_source():
    plan = build_plan(
        [
            perm("direct.only", direct=True),
            perm("direct.role", roles=["a"]),
            perm("circle.role", roles=["b"]),
            perm("both", direct=True, roles=["c"]),
        ],
        [role("a", "direct"), role("b", "circle"), role("c", "direct", "circle")],
    )
    assert plan["lost"] == ["direct.only", "direct.role"]
    assert plan["kept"] == ["both", "circle.role"]
    assert plan["remove_permissions"] == ["both", "direct.only"]
    assert [r["role"] for r in plan["remove_roles"]] == ["a", "c"]
    assert plan["has_circle_role"]


def test_all_direct_is_flagged():
    plan = build_plan([perm("x", roles=["a"])], [role("a", "direct")])
    assert not plan["has_circle_role"]


def test_csv_with_or_without_header(tmp_path):
    f = tmp_path / "u.csv"
    f.write_text("\ufeffname,Username\nA, a@x \nB,A@X\n\nC,c@x\n", encoding="utf-8")
    assert read_usernames(f) == ["A@X", "c@x"]
    f.write_text("a@x\nb@x\n", encoding="utf-8")
    assert read_usernames(f) == ["a@x", "b@x"]


def test_resolve_usernames():
    users = [{"username": "A@x", "userUID": "1"}, {"username": "d@x", "userUID": "2"},
             {"username": "d@x", "userUID": "3"}]
    found, problems = resolve_usernames(users, ["a@x", "d@x", "z@x"])
    assert found == [("a@x", "1")]
    assert problems == {"d@x": "matches 2 users", "z@x": "not found"}


def app(app_id, *rels):
    return {"appId": app_id, "assignmentSources": [{"rel": r} for r in rels]}


def test_removes_direct_apps_when_circle_grants_one():
    plan = build_plan(
        [], [], [app("a", "direct"), app("b", "direct", "circle")],
        [{"setId": "s1", "links": [{"rel": "direct"}]}, {"setId": "s2", "links": [{"rel": "circle"}]}],
    )
    assert plan["lost_apps"] == ["a"]
    assert plan["kept_apps"] == ["b"]
    assert plan["remove_applications"] == ["a", "b"]
    assert plan["remove_application_sets"] == ["s1"]


def test_leaves_apps_alone_when_circle_grants_none():
    plan = build_plan([], [], [app("a", "direct")], [])
    assert not plan["remove_applications"] and plan["kept_apps"] == ["a"]


def test_leaves_vcc_system_roles_and_removes_full_admin_first():
    plan = build_plan(
        [perm("vcc.domainadmin.access-ip-range", direct=True),
         perm("vcc.domainadmin.full-permissions", direct=True)],
        [role("Agent", "direct"), role("custom", "direct")],
    )
    assert plan["remove_permissions"][0] == "vcc.domainadmin.full-permissions"
    assert [r["role"] for r in plan["remove_roles"]] == ["custom"]
    assert plan["vcc_roles_left"] == ["Agent"]


def test_preview_keeps_what_the_new_circle_grants():
    state = {
        "circles": [], "roles": [role("old", "direct")], "application_sets": [],
        "applications": [app("x", "direct"), app("y", "direct")],
        "permissions_roles": [perm("a", direct=True), perm("b", direct=True)],
    }
    circle = {"id": "c1", "name": "C", "role_sets": [{"id": "rs", "name": "R", "permissions": ["a", "new"]}],
              "application_sets": [{"id": "as", "apps": ["y"], "permissions": []}]}
    plan = plan_for(preview_state(state, [circle]))
    assert plan["kept"] == ["a", "new"] and plan["lost"] == ["b"]
    assert plan["kept_apps"] == ["y"] and plan["lost_apps"] == ["x"]
    assert state["circles"] == []


def test_per_user_circles_column(tmp_path):
    f = tmp_path / "u.csv"
    f.write_text("username,Circles\nA@x,One; Two\nb@x,\nc@x\n", encoding="utf-8")
    assert read_user_circles(f) == {"a@x": ["One", "Two"], "b@x": []}
    f.write_text("username\na@x\n", encoding="utf-8")
    assert read_user_circles(f) == {}
