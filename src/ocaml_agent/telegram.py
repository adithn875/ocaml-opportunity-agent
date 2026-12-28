import json
import os
import urllib.parse
import urllib.request
from urllib import error


TELEGRAM_API = "https://api.telegram.org"


class TelegramDeliveryError(RuntimeError):
    """A Telegram failure with no token, chat ID, or response body attached."""


def send_message_to_chat(chat_id: str | int, text: str) -> None:
    token = os.environ["TELEGRAM_BOT_TOKEN"]

    url = f"{TELEGRAM_API}/bot{token}/sendMessage"
    data = urllib.parse.urlencode({
        "chat_id": chat_id,
        "text": text,
        "disable_web_page_preview": "true",
    }).encode()

    request = urllib.request.Request(url, data=data, method="POST")

    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            result = json.loads(response.read().decode())
    except error.HTTPError as exc:
        raise TelegramDeliveryError(
            f"Telegram request failed with HTTP {exc.code}."
        ) from exc
    except (error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        raise TelegramDeliveryError("Telegram request failed before confirmation.") from exc

    if not result.get("ok"):
        status = result.get("error_code")
        suffix = f" (error {status})" if status else ""
        raise TelegramDeliveryError(f"Telegram API rejected the message{suffix}.")


def send_message(text: str) -> None:
    send_message_to_chat(os.environ["TELEGRAM_CHAT_ID"], text)


def send_long_message(text: str, max_length: int = 4000) -> None:
    if len(text) <= max_length:
        send_message(text)
        return

    chunks = []
    current = ""

    for line in text.splitlines():
        addition = line if not current else "\n" + line

        if len(current) + len(addition) <= max_length:
            current += addition
        else:
            if current:
                chunks.append(current)
            current = line

    if current:
        chunks.append(current)

    for chunk in chunks:
        send_message(chunk)


def send_long_message_to_chat(chat_id: str | int, text: str, max_length: int = 4000) -> None:
    """Deliver a long message to one opted-in user without sharing their chat ID."""
    if len(text) <= max_length:
        send_message_to_chat(chat_id, text)
        return

    current = ""
    for line in text.splitlines():
        addition = line if not current else "\n" + line
        if len(current) + len(addition) > max_length:
            if current:
                send_message_to_chat(chat_id, current)
            current = line
        else:
            current += addition
    if current:
        send_message_to_chat(chat_id, current)
