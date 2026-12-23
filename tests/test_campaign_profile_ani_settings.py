import unittest
from unittest.mock import Mock

from five9.unofficial import AniSettingsAccessor, CampaignProfileDetail

# Captured from add-ani-to-campaign-profile.har
GET_BEFORE = {
    "outboundCalls": {
        "agentDidNumber": False,
        "defaultAni": "+15555550100",
        "defaultAniOwned": True,
    },
    "transfersAndConferences": {
        "defaultAniForTransfersOwned": False,
        "defaultAniForConferencesOwned": False,
    },
    "queueCallbacks": {
        "aniSelection": "USE_INBOUND_CAMPAIGN_DNIS",
        "defaultAniOwned": False,
    },
}
GET_AFTER = {
    "outboundCalls": {
        "aniGroup": {"aniGroupId": "11", "applyToManualCalls": True},
        "agentDidNumber": False,
        "defaultAni": "+15555550100",
    },
    "transfersAndConferences": {
        "aniGroup": {"aniGroupId": "11"},
        "defaultAniForTransfers": "+15555550100",
        "defaultAniForConferences": "+15555550100",
    },
    "queueCallbacks": {"aniSelection": "USE_INBOUND_CAMPAIGN_DNIS", "defaultAniOwned": False},
}


def make_accessor(current):
    client = Mock()
    client._url.side_effect = lambda p: f"https://x{p}"
    client.session.get.return_value.json.return_value = current
    client.session.put.return_value.json.return_value = {}
    return AniSettingsAccessor(client, "/ani-settings"), client


class AniSettingsTests(unittest.TestCase):
    def test_to_update_payload_flattens_get_shape(self):
        self.assertEqual(
            AniSettingsAccessor.to_update_payload(GET_AFTER),
            {
                "outboundCalls": {
                    "aniGroupId": "11",
                    "applyAniGroupToManualCalls": True,
                    "agentDidNumber": False,
                    "defaultAni": "+15555550100",
                },
                "transfersAndConferences": {
                    "aniGroupId": "11",
                    "defaultAniForTransfers": "+15555550100",
                    "defaultAniForConferences": "+15555550100",
                },
                "queueCallbacks": {"aniSelection": "USE_INBOUND_CAMPAIGN_DNIS"},
            },
        )

    def test_update_settings_matches_har_request(self):
        accessor, client = make_accessor(GET_BEFORE)
        accessor.update_settings(
            ani_group_id="11",
            default_ani="+15555550100",
            apply_ani_group_to_manual_calls=True,
            apply_contact_field_to_manual_calls=False,
        )
        self.assertEqual(
            client.session.put.call_args.kwargs["json"],
            {
                "outboundCalls": {
                    "aniGroupId": "11",
                    "applyContactFieldToManualCalls": False,
                    "applyAniGroupToManualCalls": True,
                    "agentDidNumber": False,
                    "defaultAni": "+15555550100",
                },
                "transfersAndConferences": {
                    "aniGroupId": "11",
                    "defaultAniForTransfers": "+15555550100",
                    "defaultAniForConferences": "+15555550100",
                },
                "queueCallbacks": {"aniSelection": "USE_INBOUND_CAMPAIGN_DNIS"},
            },
        )

    def test_partial_update_preserves_existing_values(self):
        accessor, client = make_accessor(GET_AFTER)
        accessor.update_settings(default_ani_for_conferences="+15555550199")
        body = client.session.put.call_args.kwargs["json"]
        self.assertEqual(body["outboundCalls"]["aniGroupId"], "11")
        self.assertEqual(body["transfersAndConferences"]["defaultAniForConferences"], "+15555550199")
        self.assertEqual(body["transfersAndConferences"]["defaultAniForTransfers"], "+15555550100")

    def test_profile_paths(self):
        client = Mock(domain_id="123456")
        profile = CampaignProfileDetail(client, {"campaignProfileId": "456789"})
        self.assertEqual(
            profile.ani_settings._path,
            "/routes/v1/domains/123456/campaign-profiles/456789/ani-settings",
        )
        self.assertEqual(
            profile.dialing_config._path,
            "/dialer/v1/domains/123456/campaign-profiles/456789/dialing-config",
        )


if __name__ == "__main__":
    unittest.main()
