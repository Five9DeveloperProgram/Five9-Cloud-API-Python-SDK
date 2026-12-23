"""Read-only wrappers added from HAR captures."""

import unittest

from test_official_api import is_official, recording_client


class UnofficialReadTests(unittest.TestCase):
    def test_paths_and_queries(self):
        client, calls = recording_client()
        api = client.unofficial
        cases = [
            (lambda: api.prompts(), "/prompts/v1/domains/42/prompts"),
            (lambda: api.verint_packages(),
             "/wfo-verint-config/v1/domains/42/verint-packages"),
            (lambda: api.users.security_events("U"), "/users/v1/domains/42/security-events"),
            (lambda: api.users.mfa_policy(), "/users/v1/domains/42/mfa/policy"),
            (lambda: api.users.skill_sets("U"), "/skills/v1/domains/42/users/U/skill-sets"),
            (lambda: api.users.media_type_sets("U"),
             "/skills/v1/domains/42/users/U/media-type-sets"),
            (lambda: api.users.voicemail_greeting("U"),
             "/prompts/v1/domains/42/users/U/voicemail-greeting"),
            (lambda: api.users.digital_settings("U"),
             "/digital-config-svc/v1/domains/42/users/U"),
            (lambda: api.skills.media_type_sets(), "/skills/v1/domains/42/media-type-sets"),
            (lambda: api.skills.skill_sets(), "/skills/v1/domains/42/skill-sets"),
            (lambda: api.skills.skill_set_skills("S", pageLimit=50),
             "/skills/v1/domains/42/skill-sets/S/skills"),
        ]
        for call, path in cases:
            with self.subTest(path=path):
                call()
                method, url, _ = calls[-1]
                self.assertEqual((method, url), ("GET", f"https://api.test{path}"))
                self.assertFalse(is_official(method, url), "belongs in the official API")

        api.users.security_events("U")
        self.assertEqual(calls[-1][2]["params"], {"userUID": "U"})


if __name__ == "__main__":
    unittest.main()
