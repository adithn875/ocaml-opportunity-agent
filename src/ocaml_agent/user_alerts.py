"""Link Telegram users and send them newly matched opportunities."""

import argparse
import json
import os
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib import parse, request
from uuid import UUID

from .job_tags import derive_tags
from .telegram import send_long_message_to_chat
from .telemetry import configure_error_tracking


DB_PATH = Path("data/agent.db")
MAX_ALERT_JOBS = 10
MIN_RELEVANCE = 35
BOT_START_PREFIX = "ocamljobs_"
TELEGRAM_TEST_MESSAGE = (
    "🧪 OCaml Opportunity Agent test\n\n"
    "Your Telegram connection is working. This is a one-time test message; "
    "your alert schedule and subscription timestamps were not changed."
)


def now() -> datetime:
    return datetime.now(UTC)


def required_environment(*names: str) -> dict[str, str]:
    """Return required environment variables without exposing their values."""

    missing = [name for name in names if not os.environ.get(name)]
    if missing:
        raise RuntimeError(
            "Missing required environment variables: " + ", ".join(missing)
        )

    return {name: os.environ[name] for name in names}


def parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def fetch_json(url: str, headers: dict[str, str], method: str = "GET", body=None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    api_request = request.Request(url, data=data, headers=headers, method=method)

    with request.urlopen(api_request, timeout=30) as response:
        content = response.read().decode("utf-8")

    return json.loads(content) if content else None


class Supabase:
    def __init__(self, base_url: str, service_role_key: str):
        self.base_url = base_url.rstrip("/") + "/rest/v1"
        self.headers = {
            "apikey": service_role_key,
            "Authorization": f"Bearer {service_role_key}",
            "Content-Type": "application/json",
        }

    def select(self, table: str, query: dict[str, str]):
        return fetch_json(
            f"{self.base_url}/{table}?{parse.urlencode(query)}",
            self.headers,
        )

    def upsert(self, table: str, row: dict):
        headers = {
            **self.headers,
            "Prefer": "resolution=merge-duplicates,return=minimal",
        }
        return fetch_json(
            f"{self.base_url}/{table}",
            headers,
            "POST",
            row,
        )

    def delete(self, table: str, query: dict[str, str]):
        return fetch_json(
            f"{self.base_url}/{table}?{parse.urlencode(query)}",
            self.headers,
            "DELETE",
        )

    def update(self, table: str, query: dict[str, str], row: dict):
        return fetch_json(
            f"{self.base_url}/{table}?{parse.urlencode(query)}",
            self.headers,
            "PATCH",
            row,
        )

    def rpc(self, function: str, params: dict):
        """Call a PostgreSQL function through the Supabase REST API."""
        return fetch_json(
            f"{self.base_url}/rpc/{function}",
            self.headers,
            "POST",
            params,
        )


def current_update_id(connection: sqlite3.Connection) -> int:
    row = connection.execute(
        "SELECT last_update_id FROM telegram_update_cursor WHERE id = 1"
    ).fetchone()

    return row[0] if row else 0


def save_update_id(connection: sqlite3.Connection, update_id: int) -> None:
    connection.execute(
        """
        INSERT INTO telegram_update_cursor (id, last_update_id)
        VALUES (1, ?)
        ON CONFLICT(id)
        DO UPDATE SET last_update_id = excluded.last_update_id
        """,
        (update_id,),
    )
    connection.commit()


def telegram_updates(token: str, offset: int) -> list[dict]:
    url = (
        f"https://api.telegram.org/bot{token}/getUpdates"
        f"?offset={offset}&timeout=0"
    )

    result = fetch_json(url, {})

    if not result.get("ok"):
        raise RuntimeError(f"Telegram API error: {result}")

    return result["result"]


def process_link_updates(
    connection: sqlite3.Connection,
    supabase: Supabase,
    token: str,
) -> int:
    """Convert valid /start link commands into private user subscriptions."""

    updates = telegram_updates(token, current_update_id(connection) + 1)
    newest_update_id = current_update_id(connection)
    linked = 0

    for update in updates:
        newest_update_id = max(newest_update_id, update["update_id"])

        message = update.get("message") or {}
        message_text = message.get("text", "")

        if not message_text.startswith(f"/start {BOT_START_PREFIX}"):
            continue

        raw_link_token = message_text.removeprefix(
            f"/start {BOT_START_PREFIX}"
        ).strip()

        # Reject malformed tokens before making a database request.
        try:
            link_token = str(UUID(raw_link_token))
        except (ValueError, AttributeError):
            continue

        chat_id = message.get("chat", {}).get("id")

        if chat_id is None:
            continue

        # The database function validates expiry, consumes the token,
        # and creates the subscription atomically.
        consumed = supabase.rpc(
            "consume_telegram_link_token",
            {
                "p_token": link_token,
                "p_chat_id": chat_id,
            },
        )

        if consumed is True:
            linked += 1

    if newest_update_id > current_update_id(connection):
        save_update_id(connection, newest_update_id)

    return linked


def is_due(
    subscription: dict,
    frequency: str,
    current_time: datetime,
) -> bool:
    last_checked = parse_time(subscription.get("last_checked_at"))

    if not last_checked:
        return True

    interval = timedelta(days=7 if frequency == "weekly" else 1)

    # Daily runs start at uneven times, so a slightly early one still counts.
    return current_time >= last_checked + interval - timedelta(hours=12)


def has_ended(job: dict, current_time: datetime) -> bool:
    """Tell whether a job's closing date or an event's last day is over."""
    end = parse_time(job.get("deadline"))
    return end is not None and current_time >= end.replace(tzinfo=UTC) + timedelta(days=1)


def is_listed(job: dict, current_time: datetime | None = None) -> bool:
    """Tell whether the website lists this job. Keep in step with web/job-status.js."""
    if has_ended(job, current_time or now()):
        return False
    if job.get("final_score") is None or job.get("closed_at"):
        return False
    if (job.get("source") or "").startswith("agent-search:"):
        return False
    if job.get("source") == "Suggested":
        return True
    if job.get("employment_type") == "event" and derive_tags(job.get("title")):
        return True
    if not job.get("tags"):
        return False
    relevance = job.get("llm_score")
    has_description = bool((job.get("description") or "").strip())
    return relevance is None or relevance >= MIN_RELEVANCE or not has_description


def backlog_urls(database_path=DB_PATH) -> set[str]:
    """Return roles a new source already had when it was added. They are not news."""
    if not Path(database_path).exists():
        return set()
    with sqlite3.connect(database_path) as connection:
        return {
            url for (url,) in connection.execute(
                "SELECT canonical_url FROM seen_items WHERE emailed = 2"
            )
        }


def matches_profile(
    job: dict,
    profile: dict | None,
    minimum_score: float,
) -> bool:
    try:
        score = float(job.get("final_score") or 0)
    except (TypeError, ValueError):
        score = 0

    profile = profile or {}

    if score < max(
        minimum_score,
        float(profile.get("minimum_score") or 0),
    ):
        return False

    text = " ".join(
        str(job.get(field) or "")
        for field in (
            "title",
            "company",
            "description",
            "location",
            "source",
        )
    ).lower()

    skills = [
        skill.lower()
        for skill in profile.get("skills", [])
        if skill
    ]

    if skills and not any(skill in text for skill in skills):
        return False

    remote_preference = profile.get("remote_preference", "any")
    remote = str(job.get("remote") or "").lower()

    if remote_preference == "remote" and "remote" not in remote:
        return False

    if remote_preference == "onsite" and "remote" in remote:
        return False

    locations = [
        location.lower()
        for location in profile.get("locations", [])
        if location
    ]

    return not locations or any(location in text for location in locations)


def build_alert(jobs: list[dict]) -> str:
    lines = ["🔔 New functional programming jobs", ""]

    for job in jobs:
        lines.append(f"• {job['title']}")

        details = " · ".join(
            str(value)
            for value in (job.get("company"), job.get("location"))
            if value
        )

        if details:
            lines.append(details)

        lines.append(
            f"Match score: {float(job.get('final_score') or 0):.0f}"
        )
        lines.append(job["source_url"])
        lines.append("")

    return "\n".join(lines).strip()


def report_delivery_failure(channel: str, error: Exception) -> None:
    """Emit a safe GitHub Actions warning without exposing recipient details."""

    print(
        f"::warning::{channel} delivery failed "
        f"({type(error).__name__}); it remains eligible for a later run."
    )


def send_due_alerts(
    supabase: Supabase,
    current_time: datetime | None = None,
    backlog: set[str] = frozenset(),
) -> int:
    """Send due subscriptions only jobs found since their last check."""

    current_time = current_time or now()

    subscriptions = supabase.select(
        "telegram_subscriptions",
        {"select": "*", "enabled": "eq.true"},
    )

    preferences = {
        row["user_id"]: row
        for row in supabase.select(
            "alert_preferences",
            {"select": "*"},
        )
    }

    profiles = {
        row["user_id"]: row
        for row in supabase.select(
            "user_profiles",
            {"select": "*"},
        )
    }

    jobs = supabase.select(
        "jobs",
        {
            "select": "*",
            "order": "first_seen.desc",
            "limit": "500",
        },
    )
    delivered_jobs = {
        (row["user_id"], row["job_id"])
        for row in supabase.select(
            "telegram_job_deliveries",
            {
                "select": "user_id,job_id",
                "order": "delivered_at.desc",
                "limit": "1000",
            },
        )
    }

    delivered = 0

    for subscription in subscriptions:
        preference = preferences.get(subscription["user_id"], {})

        if not is_due(
            subscription,
            preference.get("frequency", "daily"),
            current_time,
        ):
            continue

        last_checked = parse_time(subscription.get("last_checked_at"))

        matches = [
            job
            for job in jobs
            if (
                not last_checked
                or (
                    parse_time(job.get("first_seen")) or current_time
                ) > last_checked
            )
            and job.get("source_url") not in backlog
            and is_listed(job, current_time)
            and matches_profile(
                job,
                profiles.get(subscription["user_id"]),
                float(preference.get("minimum_score") or 0),
            )
            and (subscription["user_id"], job["id"]) not in delivered_jobs
        ][:MAX_ALERT_JOBS]

        if matches:
            try:
                send_long_message_to_chat(
                    subscription["chat_id"],
                    build_alert(matches),
                )
            except Exception as error:
                report_delivery_failure("Telegram", error)
                continue

            delivered += 1

            # The message is out, so a failure here must not send it again.
            try:
                for job in matches:
                    supabase.upsert(
                        "telegram_job_deliveries",
                        {
                            "user_id": subscription["user_id"],
                            "job_id": job["id"],
                            "delivered_at": current_time.isoformat(),
                        },
                    )
            except Exception as error:
                print(f"::warning::Telegram delivery record failed ({type(error).__name__}).")

        try:
            supabase.update(
                "telegram_subscriptions",
                {"user_id": f"eq.{subscription['user_id']}"},
                {
                    "last_checked_at": current_time.isoformat(),
                    **(
                        {"last_sent_at": current_time.isoformat()}
                        if matches
                        else {}
                    ),
                },
            )
        except Exception as error:
            print(f"::warning::Telegram state update failed ({type(error).__name__}).")

    return delivered


def send_linked_test_message(supabase: Supabase) -> None:
    """Send one labelled test message to the sole enabled subscription.

    This deliberately refuses to choose among multiple subscriptions, which
    prevents a local test from accidentally delivering to another user.
    """

    subscriptions = supabase.select(
        "telegram_subscriptions",
        {"select": "chat_id", "enabled": "eq.true"},
    )

    if len(subscriptions) != 1:
        raise RuntimeError(
            "Expected exactly one enabled Telegram subscription; "
            f"found {len(subscriptions)}. No test message was sent."
        )

    chat_id = subscriptions[0].get("chat_id")
    if chat_id is None:
        raise RuntimeError(
            "Enabled Telegram subscription has no chat ID. "
            "No test message was sent."
        )

    send_long_message_to_chat(chat_id, TELEGRAM_TEST_MESSAGE)


def main() -> None:
    configure_error_tracking()

    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--send-test-message",
        action="store_true",
        help="Send one labelled test message to the sole enabled subscription.",
    )
    args = parser.parse_args()

    environment = required_environment(
        "SUPABASE_URL",
        "SUPABASE_SERVICE_ROLE_KEY",
    )

    supabase = Supabase(
        environment["SUPABASE_URL"],
        environment["SUPABASE_SERVICE_ROLE_KEY"],
    )

    if args.send_test_message:
        send_linked_test_message(supabase)
        print("Telegram test message sent.")
        return

    telegram_token = required_environment("TELEGRAM_BOT_TOKEN")[
        "TELEGRAM_BOT_TOKEN"
    ]

    with sqlite3.connect(DB_PATH) as connection:
        linked = process_link_updates(
            connection,
            supabase,
            telegram_token,
        )

    delivered = send_due_alerts(supabase, backlog=backlog_urls(DB_PATH))

    print(
        f"Telegram alerts: {linked} linked, {delivered} delivered."
    )


if __name__ == "__main__":
    main()
