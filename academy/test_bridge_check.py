import unittest
from unittest.mock import patch

from .bridge_check import run


class ProbeTest(unittest.TestCase):
    @patch("academy.bridge_check.time.time", return_value=1800000000)
    @patch("academy.bridge_check.mail.dispatch", return_value="ready")
    def test_scope(self, dispatch, clock):
        url = "https://script.google.com/macros/s/TEST/exec"
        secret = "x" * 32
        for mode, expiry in (("production","1800000010"), ("preview","1800000010"),
                             ("smoke",""), ("smoke","1799999999"), ("smoke","1800001000")):
            self.assertIsNone(run(mode, url, secret, expiry))
        self.assertEqual(run("smoke", url, "", "1800000010"), "configuration")
        self.assertEqual(run("smoke", url+"/bad", secret, "1800000010"), "configuration")
        dispatch.assert_not_called()
        self.assertEqual(run("smoke", url, secret, "1800000010"), "ready")
        self.assertEqual(dispatch.call_args.kwargs["kind"], "probe")
        self.assertEqual(dispatch.call_args.kwargs["email"], "")
        self.assertEqual(dispatch.call_args.kwargs["body"], "")
        dispatch.side_effect = TimeoutError
        self.assertEqual(run("smoke", url, secret, "1800000010"), "unavailable")
