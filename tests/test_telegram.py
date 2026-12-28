import json
import unittest
from io import BytesIO
from urllib.error import HTTPError
from unittest.mock import patch

from ocaml_agent import telegram


class TelegramTransportTests(unittest.TestCase):
    def test_http_failure_is_sanitized_and_not_retried(self):
        response = HTTPError(
            "https://api.telegram.org/botsecret/sendMessage",
            503,
            "unavailable",
            None,
            BytesIO(b"temporary failure"),
        )

        with patch.dict(telegram.os.environ, {"TELEGRAM_BOT_TOKEN": "secret"}):
            with patch.object(telegram.urllib.request, "urlopen", side_effect=response) as urlopen:
                with self.assertRaisesRegex(
                    telegram.TelegramDeliveryError,
                    "HTTP 503",
                ) as raised:
                    telegram.send_message_to_chat(12345, "test")

        self.assertNotIn("secret", str(raised.exception))
        self.assertEqual(urlopen.call_count, 1)

    def test_telegram_api_rejection_does_not_include_response_contents(self):
        class Response:
            def read(self):
                return json.dumps({"ok": False, "error_code": 429, "description": "secret detail"}).encode()

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        with patch.dict(telegram.os.environ, {"TELEGRAM_BOT_TOKEN": "secret"}):
            with patch.object(telegram.urllib.request, "urlopen", return_value=Response()):
                with self.assertRaisesRegex(
                    telegram.TelegramDeliveryError,
                    "error 429",
                ) as raised:
                    telegram.send_message_to_chat(12345, "test")

        self.assertNotIn("secret detail", str(raised.exception))
