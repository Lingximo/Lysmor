"""http_retry 行为测试。"""
from __future__ import annotations

import sys
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

LK = Path(__file__).resolve().parents[1] / "runtime" / "fish_runtime" / "lifekernel"
if str(LK) not in sys.path:
    sys.path.insert(0, str(LK))

from http_retry import open_with_retry  # noqa: E402

URL = "https://example.invalid/v1/chat/completions"


def http_error(code):
    return urllib.error.HTTPError(URL, code, "err", {}, None)


class RetryTests(unittest.TestCase):
    def test_retries_429_then_returns_response(self):
        response = object()
        urlopen = mock.Mock(side_effect=[http_error(429), response])
        sleeps = []
        req = object()
        out = open_with_retry(urlopen, req, timeout=5, retries=2,
                              backoff=1.0, sleep=sleeps.append)
        self.assertIs(out, response)
        self.assertEqual(urlopen.call_count, 2)
        self.assertEqual(sleeps, [1.0])

    def test_non_retry_status_raises_immediately(self):
        urlopen = mock.Mock(side_effect=[http_error(400)])
        with self.assertRaises(urllib.error.HTTPError):
            open_with_retry(urlopen, object(), retries=3, sleep=lambda _: None)
        self.assertEqual(urlopen.call_count, 1)

    def test_exhausted_429_raises(self):
        urlopen = mock.Mock(side_effect=[http_error(429), http_error(429), http_error(429)])
        with self.assertRaises(urllib.error.HTTPError):
            open_with_retry(urlopen, object(), retries=2, sleep=lambda _: None)
        self.assertEqual(urlopen.call_count, 3)

    def test_retries_network_error(self):
        response = object()
        urlopen = mock.Mock(side_effect=[urllib.error.URLError("reset"), response])
        self.assertIs(open_with_retry(urlopen, object(), retries=1,
                                      sleep=lambda _: None), response)
        self.assertEqual(urlopen.call_count, 2)

    def test_backoff_doubles(self):
        sleeps = []
        urlopen = mock.Mock(side_effect=[http_error(502), http_error(503), object()])
        open_with_retry(urlopen, object(), retries=2, backoff=0.5, sleep=sleeps.append)
        self.assertEqual(sleeps, [0.5, 1.0])


if __name__ == "__main__":
    unittest.main()
