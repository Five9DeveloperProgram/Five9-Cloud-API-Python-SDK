import unittest
from unittest.mock import Mock, patch

import requests

from five9.auth import ClientCredentials
from five9.client import Five9AdminClient


def token(value, expires_in=3600, status=200):
    resp = Mock(status_code=status)
    resp.json.return_value = {
        "access_token": value, "token_type": "Bearer", "expires_in": expires_in,
    }
    if status >= 400:
        resp.raise_for_status.side_effect = requests.HTTPError("no", response=resp)
    return resp


class ClientCredentialsTests(unittest.TestCase):
    @patch("five9.auth.time.monotonic")
    @patch("five9.auth.requests.post")
    def test_reuses_token_until_five_minutes_before_expiry(self, post, now):
        post.side_effect = [token("a"), token("b")]
        now.return_value = 1000.0
        creds = ClientCredentials("key", "secret", "https://api.test/")
        self.assertEqual(creds.header(), "Bearer a")
        now.return_value = 1000.0 + 3299
        self.assertEqual(creds.header(), "Bearer a")
        now.return_value = 1000.0 + 3300
        self.assertEqual(creds.header(), "Bearer b")

        args, kwargs = post.call_args
        self.assertEqual(args[0], "https://api.test/oauth2/v1/token")
        self.assertEqual(kwargs["data"], {"grant_type": "client_credentials"})
        self.assertEqual(kwargs["auth"], ("key", "secret"))
        self.assertNotIn("secret", repr(creds))

    @patch("five9.auth.requests.post")
    def test_stale_token_is_replaced_once(self, post):
        post.side_effect = [token("a"), token("b")]
        creds = ClientCredentials("key", "secret", "https://api.test")
        first = creds.header()
        self.assertEqual(creds.header(stale=first), "Bearer b")
        self.assertEqual(creds.header(stale=first), "Bearer b")
        self.assertEqual(post.call_count, 2)

    @patch("five9.auth.requests.post")
    def test_rejected_credentials_are_not_retried(self, post):
        post.return_value = token("x", status=401)
        creds = ClientCredentials("key", "bad", "https://api.test")
        for _ in range(3):
            with self.assertRaises(requests.HTTPError):
                creds.header()
        self.assertEqual(post.call_count, 1)

    @patch.object(requests.Session, "request")
    @patch("five9.auth.requests.post")
    def test_client_sends_token_and_refreshes_on_401(self, post, send):
        post.side_effect = [token("a"), token("b")]
        sent = []
        replies = [Mock(status_code=401), Mock(status_code=200)]

        def capture(method, url, **kwargs):
            sent.append((url, client.session.headers["Authorization"]))
            return replies.pop(0)

        send.side_effect = capture
        client = Five9AdminClient.from_client_credentials(
            "key", "secret", domain_id="7", base_url="uk", min_request_interval=0
        )
        self.assertEqual(client.session.get(client._url("/x")).status_code, 200)
        self.assertEqual(sent, [
            ("https://api.prod.uk.five9.net/x", "Bearer a"),
            ("https://api.prod.uk.five9.net/x", "Bearer b"),
        ])

    @patch.dict("os.environ", {}, clear=True)
    def test_domain_id_is_required(self):
        with self.assertRaisesRegex(ValueError, "domain_id"):
            Five9AdminClient.from_client_credentials("key", "secret")


if __name__ == "__main__":
    unittest.main()
