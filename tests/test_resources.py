import unittest
from unittest.mock import Mock

import requests

from five9.client import Five9AdminClient
from five9.models import AgentGroup, Campaign, Variable
from five9.resources import Five9APIError, check_response


def response(json=None, status=200, headers=None, content=b"x"):
    resp = Mock()
    resp.status_code = status
    resp.headers = headers or {}
    resp.content = content if json is not None or status != 204 else b""
    resp.json.return_value = json
    if status >= 400:
        resp.raise_for_status.side_effect = requests.HTTPError("boom", response=resp)
    else:
        resp.raise_for_status.return_value = None
    return resp


def make_client():
    client = Five9AdminClient("42", "Bearer test", min_request_interval=0)
    client.session = Mock()
    return client


class ErrorTests(unittest.TestCase):
    def test_error_carries_trace_id_and_details(self):
        resp = response({"traceId": "abc123", "details": [{"message": "bad"}]}, status=400)
        with self.assertRaises(Five9APIError) as ctx:
            check_response(resp)
        self.assertEqual(ctx.exception.trace_id, "abc123")
        self.assertEqual(ctx.exception.details, [{"message": "bad"}])
        self.assertIn("abc123", str(ctx.exception))
        self.assertIsInstance(ctx.exception, requests.HTTPError)

    def test_error_without_json_body(self):
        resp = response(None, status=500)
        resp.json.side_effect = ValueError
        with self.assertRaises(Five9APIError) as ctx:
            check_response(resp)
        self.assertIsNone(ctx.exception.trace_id)


class PaginationTests(unittest.TestCase):
    def test_follows_absolute_and_relative_next_links(self):
        client = make_client()
        client.session.get.side_effect = [
            response({"items": [{"skillId": 1}],
                      "paging": {"next": "https://other.host/skills/v1/p2?pageCursor=a"}}),
            response({"items": [{"skillId": 2}], "paging": {"next": "/skills/v1/p3"}}),
            response({"items": [{"skillId": 3}], "paging": {}}),
        ]
        skills = client.skills.list(page_limit=1, filter="name==x")
        self.assertEqual([s.id for s in skills], [1, 2, 3])
        urls = [c.args[0] for c in client.session.get.call_args_list]
        self.assertEqual(urls[1], "https://other.host/skills/v1/p2?pageCursor=a")
        self.assertEqual(urls[2], f"{client.api_url}/skills/v1/p3")
        self.assertEqual(
            client.session.get.call_args_list[0].kwargs["params"],
            {"pageLimit": 1, "filter": "name==x"},
        )

    def test_resource_specific_list_key(self):
        client = make_client()
        client.session.get.return_value = response({"chatMessages": [{"a": 1}], "paging": {}})
        chat = client.chats._wrap({"chatId": "C"})
        self.assertEqual(chat.messages.list(), [{"a": 1}])


class EtagAndActionTests(unittest.TestCase):
    def test_save_sends_if_match_from_get(self):
        client = make_client()
        client.session.get.return_value = response({"skillId": 7, "name": "a"}, headers={"ETag": '"v1"'})
        client.session.put.return_value = response({"skillId": 7, "name": "b"}, headers={"ETag": '"v2"'})
        skill = client.skills.get(7)
        skill["name"] = "b"
        skill.save()
        _, kwargs = client.session.put.call_args
        self.assertEqual(kwargs["headers"], {"If-Match": '"v1"'})
        self.assertEqual(skill._etag, '"v2"')

    def test_single_accessor_reuses_etag(self):
        client = make_client()
        client.session.get.return_value = response({"a": 1}, headers={"ETag": "E1"})
        client.session.put.return_value = response({"a": 2}, status=200)
        accessor = client.settings.email_notifications
        accessor.get()
        accessor.update({"a": 2})
        self.assertEqual(client.session.put.call_args.kwargs["headers"], {"If-Match": "E1"})

    def test_campaign_actions_use_colon_verbs(self):
        client = make_client()
        client.session.request.return_value = response(None, status=204)
        Campaign(client, {"campaignId": 5}).force_stop()
        method, url = client.session.request.call_args.args
        self.assertEqual(method, "PUT")
        self.assertTrue(url.endswith("/campaigns/v1/domains/42/campaigns/5:force-stop"))

    def test_collection_action_and_delete_without_body(self):
        client = make_client()
        client.session.request.return_value = response(None, status=204)
        self.assertIsNone(client.routing_tasks.dequeue())
        self.assertEqual(client.session.request.call_args.args[0], "DELETE")


class SubCollectionTests(unittest.TestCase):
    def test_paths_and_parent_data_fields(self):
        client = make_client()
        user = client.users._wrap({"userUID": "U1"})
        self.assertEqual(user.roles._path, "/acl/v1/domains/42/users/U1/roles")
        query = client.data_tables._wrap({"dataTableId": "T"}).queries._wrap(
            {"queryId": "Q", "dataTableId": "T"}
        )
        self.assertEqual(query.id, "Q")

    def test_sub_manager_add_remove_update(self):
        client = make_client()
        client.session.post.return_value = response(None, status=204)
        client.session.put.return_value = response(None, status=204)
        client.session.delete.return_value = response(None, status=204)
        group = AgentGroup(client, {"groupId": "G"})
        self.assertEqual(group.id, "G")
        group.users.add("U", {"role": "manager"})
        group.users.update("U", {"role": "member"})
        group.users.remove("U")
        self.assertTrue(client.session.post.call_args.args[0].endswith("/agent-groups/G/users/U"))

    def test_id_aliases(self):
        self.assertEqual(Variable(None, {"variableTypeId": 9}).id, 9)

    def test_all_new_managers_wired(self):
        client = make_client()
        for name in ("reason_codes", "station_pools", "queues", "lists", "dnc",
                     "keywords", "chats", "connections", "circles", "data_tables",
                     "transcripts", "settings", "roles", "user_profiles"):
            self.assertTrue(hasattr(client, name), name)


if __name__ == "__main__":
    unittest.main()
