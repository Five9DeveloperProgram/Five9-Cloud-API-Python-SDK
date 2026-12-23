import argparse
import unittest
from unittest.mock import Mock

import requests

from five9.models import CampaignDispositionManager, Disposition
from scripts.examples.update_campaign_disposition_behaviors import (
    build_do_not_dial_payload,
    has_desired_behavior,
    is_unauthorized,
    positive_int,
    select_campaigns,
)


class CampaignDispositionManagerTests(unittest.TestCase):
    def test_find_by_names_resolves_campaign_assignments(self):
        response = Mock()
        response.json.return_value = {
            "items": [
                {"dispositionId": "10", "uri": "/campaigns/1/dispositions/10"},
                {"dispositionId": "20", "uri": "/campaigns/1/dispositions/20"},
            ]
        }
        response.raise_for_status.return_value = None

        client = Mock()
        client._url.side_effect = lambda path: f"https://example.test{path}"
        client.session.get.return_value = response
        client.dispositions.list.return_value = [
            Disposition(client, {"dispositionId": "10", "name": "Contacted"}),
            Disposition(client, {"dispositionId": "20", "name": "Other"}),
        ]

        manager = CampaignDispositionManager(client, "/campaigns/1/dispositions")
        matches = manager.find_by_names({"Contacted"})

        self.assertEqual([match.id for match in matches], ["10"])
        self.assertEqual(matches[0].get("name"), "Contacted")
        client.dispositions.list.assert_called_once_with(
            filter="dispositionId=in=(10,20)"
        )


class DispositionBehaviorPayloadTests(unittest.TestCase):
    def test_builds_do_not_dial_payload_without_reactivation_timer(self):
        current = {
            "dispositionId": "10",
            "type": "REDIAL_DISPOSITION",
            "doNotDialDisposition": None,
            "redialDisposition": {"numberReactivationTimer": {"reactivateAfter": "PT9M"}},
            "digitalInteractionState": "CLOSE",
        }

        payload = build_do_not_dial_payload(current)

        self.assertEqual(payload["type"], "DO_NOT_DIAL_DISPOSITION")
        self.assertEqual(
            payload["doNotDialDisposition"],
            {"applyToAllNumbersInContactRecord": True},
        )
        self.assertNotIn("redialDisposition", payload)
        self.assertFalse(has_desired_behavior(current))
        self.assertTrue(
            has_desired_behavior(
                {
                    "type": "DO_NOT_DIAL_DISPOSITION",
                    "doNotDialDisposition": {
                        "applyToAllNumbersInContactRecord": True,
                        "numberReactivationTimer": None,
                    },
                }
            )
        )


class ArgumentTests(unittest.TestCase):
    def test_positive_int_accepts_batch_limit(self):
        self.assertEqual(positive_int("5"), 5)

    def test_positive_int_rejects_zero(self):
        with self.assertRaisesRegex(argparse.ArgumentTypeError, "greater than zero"):
            positive_int("0")

    def test_identifies_unauthorized_response(self):
        response = Mock(status_code=401)
        self.assertTrue(is_unauthorized(requests.HTTPError(response=response)))

    def test_select_campaigns_resumes_before_applying_limit(self):
        campaigns = [
            {"name": "Alpha"},
            {"name": "Bravo"},
            {"name": "Charlie"},
        ]

        selected = select_campaigns(campaigns, start_at="Bravo", limit=2)

        self.assertEqual([campaign["name"] for campaign in selected], ["Bravo", "Charlie"])

    def test_select_campaigns_rejects_unknown_resume_name(self):
        with self.assertRaisesRegex(ValueError, "campaign not found: Missing"):
            select_campaigns([{"name": "Alpha"}], start_at="Missing", limit=None)


if __name__ == "__main__":
    unittest.main()