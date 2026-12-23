import unittest
from unittest.mock import Mock, patch

import requests

from five9.client import RateLimitedSession


class RateLimitedSessionTests(unittest.TestCase):
    @patch("five9.client.time.sleep")
    @patch("five9.client.time.monotonic", side_effect=[10.0, 10.1, 10.3])
    @patch.object(requests.Session, "request")
    def test_enforces_minimum_request_interval(self, request, monotonic, sleep):
        request.return_value = Mock(status_code=200)
        RateLimitedSession._last_request_monotonic = 0.0
        session = RateLimitedSession(min_request_interval=0.3)

        session.get("https://example.test/first")
        session.get("https://example.test/second")

        sleep.assert_called_once()
        self.assertAlmostEqual(sleep.call_args.args[0], 0.2)
        self.assertEqual(request.call_count, 2)

    @patch.object(requests.Session, "request")
    def test_reauthenticates_and_retries_once_after_401(self, request):
        unauthorized = Mock(status_code=401)
        success = Mock(status_code=200)
        request.side_effect = [unauthorized, success]

        session = RateLimitedSession(min_request_interval=0)
        session.headers["Authorization"] = "Bearer expired"
        session.reauthenticate = Mock(return_value="Bearer refreshed")

        response = session.get("https://example.test/resource")

        self.assertIs(response, success)
        self.assertEqual(request.call_count, 2)
        self.assertEqual(session.headers["Authorization"], "Bearer refreshed")
        session.reauthenticate.assert_called_once_with()
        unauthorized.close.assert_called_once_with()

    @patch.object(requests.Session, "request")
    def test_does_not_retry_a_second_401(self, request):
        first = Mock(status_code=401)
        second = Mock(status_code=401)
        request.side_effect = [first, second]

        session = RateLimitedSession(min_request_interval=0)
        session.reauthenticate = Mock(return_value="Bearer refreshed")

        response = session.get("https://example.test/resource")

        self.assertIs(response, second)
        self.assertEqual(request.call_count, 2)
        session.reauthenticate.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()