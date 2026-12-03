
import sqlite3
import unittest
from datetime import UTC, datetime, timedelta
from unittest.mock import Mock, patch

from ocaml_agent import user_alerts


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


if __name__ == "__main__":
    unittest.main()
