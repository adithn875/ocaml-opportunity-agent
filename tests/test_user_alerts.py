
import sqlite3
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, patch

from ocaml_agent import db, notifications, user_alerts


class UserAlertTests(unittest.TestCase):

    def test_due_frequency_respects_daily_and_weekly_preferences(self):
        current_time = datetime(2026, 11, 20, 12, tzinfo=UTC)
        yesterday = (current_time - timedelta(days=1, minutes=1)).isoformat()
        recent = (current_time - timedelta(hours=1)).isoformat()

        self.assertTrue(
            user_alerts.is_due(
                {"last_checked_at": yesterday}, "daily", current_time
            )
        )
        self.assertFalse(
            user_alerts.is_due(
                {"last_checked_at": recent}, "daily", current_time
            )
        )
        self.assertFalse(
            user_alerts.is_due(
                {"last_checked_at": yesterday}, "weekly", current_time
            )
        )

    def test_profile_matching_uses_score_skills_location_and_remote_preference(self):
        job = {
            "id": 1,
            "title": "OCaml Compiler Engineer",
            "description": "Work on compiler infrastructure.",
            "location": "Remote Europe",
            "remote": "remote-worldwide",
            "final_score": 86,
        }
        profile = {
            "skills": ["OCaml", "compiler"],
            "locations": ["Europe"],
            "remote_preference": "remote",
            "minimum_score": 80,
        }

        self.assertTrue(user_alerts.matches_profile(job, profile, 70))
        self.assertFalse(user_alerts.matches_profile(job, profile, 90))
        self.assertFalse(
            user_alerts.matches_profile(
                job, {**profile, "skills": ["Rust"]}, 70
            )
        )

    def test_build_alert_lists_the_original_job_url(self):
        message = user_alerts.build_alert([
            {
                "title": "OCaml Engineer",
                "company": "Example",
                "location": "Remote",
                "final_score": 88,
                "source_url": "https://example.com/jobs/1",
            }
        ])

        self.assertIn("OCaml Engineer", message)
        self.assertIn("https://example.com/jobs/1", message)

    def test_required_environment_reports_missing_variable_names_only(self):
        with patch.dict(user_alerts.os.environ, {}, clear=True):
            with self.assertRaisesRegex(
                RuntimeError,
                "Missing required environment variables: SUPABASE_URL",
            ):
                user_alerts.required_environment("SUPABASE_URL")

    def create_telegram_connection(self):
        connection = sqlite3.connect(":memory:")
        connection.execute("""
            CREATE TABLE telegram_update_cursor (
                id INTEGER PRIMARY KEY,
                last_update_id INTEGER NOT NULL
            )
        """)
        return connection

    def test_valid_telegram_token_uses_consume_rpc(self):
        connection = self.create_telegram_connection()
        supabase = Mock()
        supabase.rpc.return_value = True

        token = "12345678-1234-5678-1234-567812345678"

        updates = [{
            "update_id": 10,
            "message": {
                "text": f"/start ocamljobs_{token}",
                "chat": {"id": 12345},
            },
        }]

        with patch.object(
            user_alerts, "telegram_updates", return_value=updates
        ):
            linked = user_alerts.process_link_updates(
                connection, supabase, "bot-token"
            )

        self.assertEqual(linked, 1)
        supabase.rpc.assert_called_once_with(
            "consume_telegram_link_token",
            {
                "p_token": token,
                "p_chat_id": 12345,
            },
        )

        connection.close()

    def test_invalid_telegram_token_does_not_call_rpc(self):
        connection = self.create_telegram_connection()
        supabase = Mock()

        updates = [{
            "update_id": 11,
            "message": {
                "text": "/start ocamljobs_not-a-valid-uuid",
                "chat": {"id": 12345},
            },
        }]

        with patch.object(
            user_alerts, "telegram_updates", return_value=updates
        ):
            linked = user_alerts.process_link_updates(
                connection, supabase, "bot-token"
            )

        self.assertEqual(linked, 0)
        supabase.rpc.assert_not_called()

        connection.close()

    def test_missing_telegram_chat_id_does_not_call_rpc(self):
        connection = self.create_telegram_connection()
        supabase = Mock()

        token = "12345678-1234-5678-1234-567812345678"

        updates = [{
            "update_id": 12,
            "message": {
                "text": f"/start ocamljobs_{token}",
                "chat": {},
            },
        }]

        with patch.object(
            user_alerts, "telegram_updates", return_value=updates
        ):
            linked = user_alerts.process_link_updates(
                connection, supabase, "bot-token"
            )

        self.assertEqual(linked, 0)
        supabase.rpc.assert_not_called()

        connection.close()

    def test_unconsumed_telegram_token_does_not_count_as_linked(self):
        connection = self.create_telegram_connection()
        supabase = Mock()
        supabase.rpc.return_value = False

        token = "12345678-1234-5678-1234-567812345678"

        updates = [{
            "update_id": 13,
            "message": {
                "text": f"/start ocamljobs_{token}",
                "chat": {"id": 12345},
            },
        }]

        with patch.object(
            user_alerts, "telegram_updates", return_value=updates
        ):
            linked = user_alerts.process_link_updates(
                connection, supabase, "bot-token"
            )

        self.assertEqual(linked, 0)
        supabase.rpc.assert_called_once()

        connection.close()
    def test_send_due_alerts_delivers_matching_job_to_telegram_chat(self):
        current_time = datetime(2026, 12, 3, 12, tzinfo=UTC)

        subscription = {
            "user_id": "user-123",
            "chat_id": 12345,
            "enabled": True,
            "last_checked_at": None,
        }

        preference = {
            "user_id": "user-123",
            "frequency": "daily",
            "minimum_score": 70,
        }

        profile = {
            "user_id": "user-123",
            "skills": ["OCaml"],
            "locations": ["Europe"],
            "remote_preference": "remote",
            "minimum_score": 70,
        }

        job = {
            "id": 1,
            "tags": ["OCaml"],
            "title": "OCaml Compiler Engineer",
            "company": "Example",
            "description": "Build OCaml compiler infrastructure.",
            "location": "Remote Europe",
            "remote": "remote-worldwide",
            "final_score": 88,
            "source_url": "https://example.com/jobs/1",
            "first_seen": (
                current_time - timedelta(hours=1)
            ).isoformat(),
        }

        supabase = Mock()

        tables = {
            "telegram_subscriptions": [subscription],
            "alert_preferences": [preference],
            "user_profiles": [profile],
            "jobs": [job],
            "telegram_job_deliveries": [],
        }

        supabase.select.side_effect = (
            lambda table, query: tables[table]
        )

        with patch.object(
            user_alerts,
            "send_long_message_to_chat",
        ) as send_message:
            delivered = user_alerts.send_due_alerts(
                supabase,
                current_time,
            )

        self.assertEqual(delivered, 1)

        send_message.assert_called_once()
        args = send_message.call_args.args

        self.assertEqual(args[0], 12345)
        self.assertIn("OCaml Compiler Engineer", args[1])
        self.assertIn("https://example.com/jobs/1", args[1])

        supabase.upsert.assert_called_once_with(
            "telegram_job_deliveries",
            {
                "user_id": "user-123",
                "job_id": 1,
                "delivered_at": current_time.isoformat(),
            },
        )

        supabase.update.assert_called_once_with(
            "telegram_subscriptions",
            {"user_id": "eq.user-123"},
            {
                "last_checked_at": current_time.isoformat(),
                "last_sent_at": current_time.isoformat(),
            },
        )

    def test_test_message_uses_the_sole_enabled_subscription(self):
        supabase = Mock()
        supabase.select.return_value = [{"chat_id": 12345}]

        with patch.object(
            user_alerts,
            "send_long_message_to_chat",
        ) as send_message:
            user_alerts.send_linked_test_message(supabase)

        supabase.select.assert_called_once_with(
            "telegram_subscriptions",
            {"select": "chat_id", "enabled": "eq.true"},
        )
        send_message.assert_called_once_with(
            12345,
            user_alerts.TELEGRAM_TEST_MESSAGE,
        )

    def test_test_message_refuses_multiple_enabled_subscriptions(self):
        supabase = Mock()
        supabase.select.return_value = [
            {"chat_id": 12345},
            {"chat_id": 67890},
        ]

        with patch.object(
            user_alerts,
            "send_long_message_to_chat",
        ) as send_message:
            with self.assertRaisesRegex(
                RuntimeError,
                "Expected exactly one enabled Telegram subscription",
            ):
                user_alerts.send_linked_test_message(supabase)

        send_message.assert_not_called()

    def test_not_due_subscription_does_not_send_or_advance_timestamps(self):
        current_time = datetime(2026, 12, 4, 12, tzinfo=UTC)
        subscription = {
            "user_id": "user-123",
            "chat_id": 12345,
            "last_checked_at": (current_time - timedelta(hours=2)).isoformat(),
        }
        supabase = Mock()
        supabase.select.side_effect = lambda table, query: {
            "telegram_subscriptions": [subscription],
            "alert_preferences": [{"user_id": "user-123", "frequency": "daily"}],
            "user_profiles": [],
            "jobs": [],
            "telegram_job_deliveries": [],
        }[table]

        with patch.object(user_alerts, "send_long_message_to_chat") as send_message:
            delivered = user_alerts.send_due_alerts(supabase, current_time)

        self.assertEqual(delivered, 0)
        send_message.assert_not_called()
        supabase.update.assert_not_called()

    def test_empty_matches_advance_checked_time_without_marking_sent(self):
        current_time = datetime(2026, 12, 4, 12, tzinfo=UTC)
        subscription = {"user_id": "user-123", "chat_id": 12345, "last_checked_at": None}
        supabase = Mock()
        supabase.select.side_effect = lambda table, query: {
            "telegram_subscriptions": [subscription],
            "alert_preferences": [],
            "user_profiles": [],
            "jobs": [],
            "telegram_job_deliveries": [],
        }[table]

        with patch.object(user_alerts, "send_long_message_to_chat") as send_message:
            delivered = user_alerts.send_due_alerts(supabase, current_time)

        self.assertEqual(delivered, 0)
        send_message.assert_not_called()
        supabase.update.assert_called_once_with(
            "telegram_subscriptions",
            {"user_id": "eq.user-123"},
            {"last_checked_at": current_time.isoformat()},
        )

    def test_delivered_jobs_are_not_sent_twice(self):
        current_time = datetime(2026, 12, 4, 12, tzinfo=UTC)
        subscription = {"user_id": "user-123", "chat_id": 12345, "last_checked_at": None}
        job = {
            "id": 7,
            "title": "OCaml Engineer",
            "tags": ["OCaml"],
            "final_score": 90,
            "source_url": "https://example.com/jobs/7",
            "first_seen": current_time.isoformat(),
        }
        supabase = Mock()
        supabase.select.side_effect = lambda table, query: {
            "telegram_subscriptions": [subscription],
            "alert_preferences": [],
            "user_profiles": [],
            "jobs": [job],
            "telegram_job_deliveries": [{"user_id": "user-123", "job_id": 7}],
        }[table]

        with patch.object(user_alerts, "send_long_message_to_chat") as send_message:
            delivered = user_alerts.send_due_alerts(supabase, current_time)

        self.assertEqual(delivered, 0)
        send_message.assert_not_called()
        supabase.upsert.assert_not_called()

    def test_a_slightly_early_run_is_still_due(self):
        current_time = datetime(2026, 12, 29, 1, tzinfo=UTC)

        def due(frequency, hours):
            checked = (current_time - timedelta(hours=hours)).isoformat()
            return user_alerts.is_due({"last_checked_at": checked}, frequency, current_time)

        self.assertTrue(due("daily", 16))
        self.assertFalse(due("daily", 11))
        self.assertTrue(due("weekly", 7 * 24 - 8))
        self.assertFalse(due("weekly", 6 * 24))

    def test_only_jobs_listed_on_the_website_are_sent(self):
        listed = {
            "source": "Inria", "final_score": 60, "llm_score": 35,
            "description": "Compilers", "closed_at": None, "tags": ["Haskell"],
        }
        examples = (
            (True, {}),
            (True, {"llm_score": 0, "description": None}),
            (False, {"llm_score": 34}),
            (False, {"tags": []}),
            (False, {"tags": None}),
            (True, {"tags": [], "source": "Suggested"}),
            (False, {"final_score": None, "llm_score": None}),
            (False, {"closed_at": "2026-12-30T08:00:00+00:00"}),
            (False, {"source": "agent-search:hn"}),
        )
        for expected, changes in examples:
            with self.subTest(changes=changes):
                self.assertEqual(user_alerts.is_listed({**listed, **changes}), expected)

    def test_unscored_jobs_are_not_sent(self):
        current_time = datetime(2026, 12, 4, 12, tzinfo=UTC)
        supabase = Mock()
        supabase.select.side_effect = lambda table, query: {
            "telegram_subscriptions": [{"user_id": "user-123", "chat_id": 12345}],
            "jobs": [{"id": 1, "title": "Architecte cloud", "final_score": None}],
        }.get(table, [])
        with patch.object(user_alerts, "send_long_message_to_chat") as send_message:
            self.assertEqual(user_alerts.send_due_alerts(supabase, current_time), 0)
        send_message.assert_not_called()

    def test_old_roles_of_a_new_source_are_not_sent(self):
        current_time = datetime(2026, 12, 31, 12, tzinfo=UTC)
        jobs = [
            {
                "id": number, "title": "Haskell Engineer", "tags": ["Haskell"], "final_score": 90,
                "source_url": f"https://example.com/jobs/{number}",
                "first_seen": current_time.isoformat(),
            }
            for number in (1, 2)
        ]
        supabase = Mock()
        supabase.select.side_effect = lambda table, query: {
            "telegram_subscriptions": [{"user_id": "user-123", "chat_id": 12345}],
            "jobs": jobs,
        }.get(table, [])
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "agent.db"
            with db.connect(path) as connection:
                connection.executemany(
                    "INSERT INTO seen_items (canonical_url, title, emailed) VALUES (?, 'x', ?)",
                    [("https://example.com/jobs/1", 2), ("https://example.com/jobs/2", 0)],
                )
            backlog = user_alerts.backlog_urls(path)
            self.assertEqual(user_alerts.backlog_urls(Path(directory) / "missing.db"), set())
        with patch.object(user_alerts, "send_long_message_to_chat") as send_message:
            user_alerts.send_due_alerts(supabase, current_time, backlog)
        (_, text), _ = send_message.call_args
        self.assertIn("https://example.com/jobs/2", text)
        self.assertNotIn("https://example.com/jobs/1", text)
        self.assertEqual([
            job["id"] for job in notifications.notification_candidates(
                jobs, current_time - timedelta(days=1), {}, 0, backlog
            )
        ], [2])

    def test_a_failed_delivery_record_does_not_cause_a_second_message(self):
        current_time = datetime(2026, 12, 4, 12, tzinfo=UTC)
        supabase = Mock()
        supabase.select.side_effect = lambda table, query: {
            "telegram_subscriptions": [{"user_id": "user-123", "chat_id": 12345}],
            "jobs": [{
                "id": 1, "title": "OCaml Engineer", "tags": ["OCaml"], "final_score": 90,
                "source_url": "https://example.com/jobs/1",
            }],
        }.get(table, [])
        supabase.upsert.side_effect = RuntimeError("offline")
        with patch.object(user_alerts, "send_long_message_to_chat") as send_message:
            self.assertEqual(user_alerts.send_due_alerts(supabase, current_time), 1)
        send_message.assert_called_once()
        self.assertEqual(
            supabase.update.call_args.args[2]["last_checked_at"], current_time.isoformat()
        )

    def test_failed_delivery_preserves_timestamp_and_continues_to_next_user(self):
        current_time = datetime(2026, 12, 4, 12, tzinfo=UTC)
        subscriptions = [
            {"user_id": "user-a", "chat_id": 100, "last_checked_at": None},
            {"user_id": "user-b", "chat_id": 200, "last_checked_at": None},
        ]
        job = {
            "id": 9,
            "title": "OCaml Engineer",
            "tags": ["OCaml"],
            "final_score": 90,
            "source_url": "https://example.com/jobs/9",
            "first_seen": current_time.isoformat(),
        }
        supabase = Mock()
        supabase.select.side_effect = lambda table, query: {
            "telegram_subscriptions": subscriptions,
            "alert_preferences": [],
            "user_profiles": [],
            "jobs": [job],
            "telegram_job_deliveries": [],
        }[table]

        with (
            patch.object(
                user_alerts,
                "send_long_message_to_chat",
                side_effect=[RuntimeError("network failure"), None],
            ) as send_message,
            patch.object(user_alerts, "report_delivery_failure") as report_failure,
        ):
            delivered = user_alerts.send_due_alerts(supabase, current_time)

        self.assertEqual(delivered, 1)
        self.assertEqual(send_message.call_count, 2)
        report_failure.assert_called_once()
        self.assertEqual(supabase.update.call_count, 1)
        self.assertEqual(
            supabase.update.call_args.args[1],
            {"user_id": "eq.user-b"},
        )
        self.assertEqual(supabase.upsert.call_count, 1)
        self.assertEqual(supabase.upsert.call_args.args[1]["user_id"], "user-b")

    def test_multiple_users_receive_independent_delivery_records(self):
        current_time = datetime(2026, 12, 4, 12, tzinfo=UTC)
        subscriptions = [
            {"user_id": "user-a", "chat_id": 100, "last_checked_at": None},
            {"user_id": "user-b", "chat_id": 200, "last_checked_at": None},
        ]
        job = {
            "id": 10,
            "title": "OCaml Engineer",
            "tags": ["OCaml"],
            "final_score": 90,
            "source_url": "https://example.com/jobs/10",
            "first_seen": current_time.isoformat(),
        }
        supabase = Mock()
        supabase.select.side_effect = lambda table, query: {
            "telegram_subscriptions": subscriptions,
            "alert_preferences": [],
            "user_profiles": [],
            "jobs": [job],
            "telegram_job_deliveries": [],
        }[table]

        with patch.object(user_alerts, "send_long_message_to_chat") as send_message:
            delivered = user_alerts.send_due_alerts(supabase, current_time)

        self.assertEqual(delivered, 2)
        self.assertEqual(send_message.call_count, 2)
        self.assertEqual(
            {call.args[0] for call in send_message.call_args_list},
            {100, 200},
        )
        self.assertEqual(
            {call.args[1]["user_id"] for call in supabase.upsert.call_args_list},
            {"user-a", "user-b"},
        )


if __name__ == "__main__":
    unittest.main()
