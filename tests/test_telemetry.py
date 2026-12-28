import os
import sys
import unittest
from unittest.mock import Mock, patch

from ocaml_agent import telemetry


class TelemetryTests(unittest.TestCase):
    def test_tracking_is_disabled_without_a_dsn(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertFalse(telemetry.configure_error_tracking())

    def test_tracking_uses_safe_sentry_defaults(self):
        sentry_sdk = Mock()

        with (
            patch.dict(
                os.environ,
                {
                    "SENTRY_DSN": "https://public@example.invalid/1",
                    "SENTRY_ENVIRONMENT": "test",
                },
                clear=True,
            ),
            patch.dict(sys.modules, {"sentry_sdk": sentry_sdk}),
        ):
            self.assertTrue(telemetry.configure_error_tracking())

        sentry_sdk.init.assert_called_once_with(
            dsn="https://public@example.invalid/1",
            environment="test",
            send_default_pii=False,
            include_local_variables=False,
            traces_sample_rate=0.0,
        )
