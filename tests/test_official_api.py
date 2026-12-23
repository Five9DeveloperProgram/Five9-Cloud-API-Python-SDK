"""The client's three surfaces stay consistent with ``official_documentation/``."""

import re
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import generate_official_api as generator  # noqa: E402

from five9.client import Five9AdminClient  # noqa: E402


def _operations():
    for spec_file in [*generator.SPECS.glob("*.yaml"), *generator.SPECS.glob("*.yml")]:
        spec = yaml.safe_load(spec_file.read_text(encoding="utf-8"))
        service = generator.service_name(spec_file)
        for op in generator.operations(spec):
            yield service, op


OPERATIONS = list(_operations())
PATTERNS = [
    (op["method"], re.compile(re.sub(r"\\\{\w+\\\}", "[^/:]+", re.escape(op["path"])) + "$"))
    for _, op in OPERATIONS
]


def is_official(method, url):
    path = url.removeprefix("https://api.test").split("?")[0]
    return any(m == method and pattern.match(path) for m, pattern in PATTERNS)


def recording_client():
    client = Five9AdminClient("42", "Bearer t", api_url="https://api.test")
    calls = []

    def request(method, url, **kwargs):
        calls.append((method.upper(), url, kwargs))
        resp = Mock(status_code=200, content=b"{}", headers={"Content-Type": "application/json"})
        resp.json.return_value = {}
        return resp

    client.session = Mock()
    client.session.request.side_effect = request
    for verb in ("get", "post", "put", "patch", "delete"):
        getattr(client.session, verb).side_effect = (
            lambda url, *a, _verb=verb, **kw: request(_verb, url, **kw)
        )
    return client, calls


class GeneratedApiTests(unittest.TestCase):
    def test_generated_files_match_the_specs(self):
        files = generator.render()
        on_disk = {
            p.name: p.read_text(encoding="utf-8")
            for p in generator.OUTPUT.glob("*.py") if p.name != "base.py"
        }
        self.assertEqual(sorted(files), sorted(on_disk))
        stale = [name for name in files if files[name] != on_disk[name]]
        self.assertEqual(stale, [], "rerun tools/generate_official_api.py")

    def test_every_operation_sends_its_documented_request(self):
        client, calls = recording_client()
        for service, op in OPERATIONS:
            with self.subTest(service=service, operation=op["name"]):
                args = ["x"] * len(op["path_args"])
                if op["body"]:
                    args.append({"a": 1})
                getattr(getattr(client.official, service), op["name"])(*args)
                method, url, _ = calls[-1]
                expected = op["path"].replace("{domainId}", "42")
                expected = re.sub(r"\{\w+\}", "x", expected)
                self.assertEqual((method, url), (op["method"], f"https://api.test{expected}"))

    def test_query_headers_and_escaping(self):
        client, calls = recording_client()
        client.official.agent_groups.list_groups(pageLimit=5)
        self.assertEqual(calls[-1][2], {"params": {"pageLimit": 5}})
        client.official.agent_groups.update_group("a/b", {"n": 1}, if_match="v1")
        self.assertTrue(calls[-1][1].endswith("/agent-groups/a%2Fb"))
        self.assertEqual(calls[-1][2]["headers"], {"If-Match": "v1"})


class ResourceLayerTests(unittest.TestCase):
    """Every call the resource layer makes is a documented operation."""

    def test_resource_methods_are_official(self):
        client, calls = recording_client()
        campaign = client.campaigns._wrap({"campaignId": "1"})
        user = client.users._wrap({"userUID": "U"})
        chat = client.chats._wrap({"chatId": "C"})
        call_list = client.lists._wrap({"listId": "L"})
        table = client.data_tables._wrap({"dataTableId": "T"})
        pool = client.station_pools._wrap({"stationPoolId": "P"})
        connection = client.connections._wrap({"connectionId": "K"})
        queue = client.queues._wrap({"queueId": "Q"})
        profile = client.campaign_profiles._wrap({"campaignProfileId": "9"})

        for name in ("start", "stop", "force_stop", "reset", "reset_dispositions",
                     "reset_dialing_list_positions", "reset_abandoned_call_rate",
                     "start_ivr_debugger", "restore_default_css"):
            getattr(campaign, name)()
        campaign.fast_update_dispositions({})
        campaign.update_dispositions_remote({})
        campaign.tags, campaign.connectors, campaign.visual_ivr_info
        campaign.skills.add("S"), campaign.skills.remove("S"), campaign.numbers.list()
        campaign.dispositions.list()
        campaign.agent_script.update({})
        client.campaigns.map_number("555")
        client.campaigns.dialing_restrictions_enabled()
        client.campaigns.get_operation("o")

        for name in ("activate", "deactivate", "unlock", "reset_password"):
            getattr(user, name)()
        user.duplicate({})
        user.skills.add("S"), user.agent_groups.list(), user.reason_codes
        user.permissions_roles, user.roles.add("r"), user.roles.action("copy", payload={})
        user.circles.list(), user.idp_policies.remove("i")
        client.users.list_by_uids(["U"])
        client.users.patch([])
        client.users.bulk_remove_from_migration_group("g", {})

        for name in ("fast_upload", "fast_delete", "upload_remote", "delete_remote",
                     "add_contacts", "delete_contacts"):
            getattr(call_list, name)({})
        call_list.clear()
        call_list.schedules.item_action("s", "enable")
        client.lists.get_operation("o")
        client.contact_uploads.fast_upload({})
        client.contact_uploads.upload_remote({})
        client.contact_uploads.delete_remote({})
        client.contact_uploads.get_operation("o")
        client.dnc.list(), client.dnc.add({}), client.dnc.remove({})
        client.dnc.remove_time_range({})

        chat.typing(), chat.terminate(), chat.acknowledge("m", "read")
        chat.attachment_uris("a")
        client.chats.start("d", {})
        client.optin_entries.history("h")
        client.optin_entries.channel("sms").list()
        client.optin_entries.channel_history("sms", "h")

        table.execute_query("q"), table.rows.list()
        pool.station_ranges.merge({}), pool.station_ranges.split("r", {})
        pool.station_ranges.move("r", {})
        for name in ("status", "enable", "disable", "check_eligibility"):
            getattr(client.automated_station_assignment, name)()
        for name in ("activate", "deactivate", "deploy", "undeploy", "check_health",
                     "setup_web_auth_prompt"):
            getattr(connection, name)()
        queue.set_routing_rule({}), queue.users.add("U")
        client.routing_tasks.dequeue()
        task = client.tasks._wrap({"taskId": "t"})
        task.cancel(), task.complete(), task.in_progress()
        client.circles.for_resource("users", "U")
        client.circles._wrap({"id": "c"}).members("users").add("U")
        client.transcripts.create("i"), client.transcripts.uris("i", "t")
        client.transcripts.download("i", "t")
        profile.dialing_config.get(), profile.dial_asap.get()

        undocumented = sorted({(m, u) for m, u, _ in calls if not is_official(m, u)})
        self.assertEqual(undocumented, [])

    def test_undocumented_operations_are_refused(self):
        client, _ = recording_client()
        with self.assertRaises(NotImplementedError):
            client.user_profiles.get("1")
        campaign = client.campaigns._wrap({"campaignId": "1"})
        disposition = campaign.dispositions._wrap({"dispositionId": "2", "uri": "/d/2"})
        with self.assertRaises(NotImplementedError):
            disposition.behavior.update({})


if __name__ == "__main__":
    unittest.main()
