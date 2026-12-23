import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import requests

from five9.client import Five9AdminClient
from test_official_api import recording_client

# The script imports its neighbour by bare name, as it does when run directly.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "utilities"))
from update_profile_fields import template_layout  # noqa: E402


class SafetyGuardTests(unittest.TestCase):
    def test_template_without_a_custom_layout_is_refused(self):
        for template in ({}, {"fields": [1]},
                         {"fieldViewMode": "APPLY_CUSTOM_CAMPAIGN_SETTINGS", "fields": []}):
            with self.assertRaises(ValueError):
                template_layout(template)

    def test_listed_profile_summary_cannot_be_saved(self):
        client, calls = recording_client()
        manager = client.unofficial.campaign_profiles
        summary = {"items": [{"campaignProfileId": "1", "name": "p"}]}
        with patch("five9.resources._paginate", return_value=iter(summary["items"])):
            listed = manager.list()[0]
        with self.assertRaises(RuntimeError):
            listed.save()
        self.assertEqual(calls, [])

    @patch.object(Five9AdminClient, "login")
    def test_rejected_relogin_is_not_repeated(self, login):
        login.side_effect = requests.HTTPError(response=Mock(status_code=401))
        client = Five9AdminClient("1", "Bearer t", min_request_interval=0)
        client._reauth_username = client._reauth_password = client._reauth_api_host = "x"
        for _ in range(3):
            with self.assertRaises(requests.HTTPError):
                client._reauthenticate()
        login.assert_called_once()


if __name__ == "__main__":
    unittest.main()
