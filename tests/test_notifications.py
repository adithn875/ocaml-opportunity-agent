
import unittest

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock, patch

from ocaml_agent import notifications


class NotificationTests(unittest.TestCase):

    def test_candidates_only_include_new_profile_matches(self):
        current_time = datetime(2026, 11, 20, 12, tzinfo=UTC)

        jobs = [
            {
                "id": 1,
                "title": "OCaml Compiler Engineer",
                "tags": ["OCaml"],
                "description": "Compiler tooling",
                "remote": "remote-worldwide",
                "final_score": 90,
                "first_seen": (
                    current_time - timedelta(minutes=5)
                ).isoformat(),
            },
            {
                "id": 2,
                "title": "Old OCaml role",
                "tags": ["OCaml"],
                "description": "OCaml",
                "remote": "remote-worldwide",
                "final_score": 90,
                "first_seen": (
                    current_time - timedelta(days=2)
                ).isoformat(),
            },
        ]

        profile = {
            "skills": ["OCaml"],
            "locations": [],
            "remote_preference": "remote",
            "minimum_score": 70,
        }

        matches = notifications.notification_candidates(
            jobs, current_time - timedelta(hours=1), profile, 70
        )

        self.assertEqual([job["id"] for job in matches], [1])

    def test_web_push_failure_leaves_notifications_pending_without_retrying(self):
        class FakeWebPushException(Exception):
            pass

        failure = FakeWebPushException("temporary failure")
        failure.response = SimpleNamespace(status_code=500)
        webpush = Mock(side_effect=failure)

        supabase = Mock()

        tables = {
            "web_push_subscriptions": [
                {
                    "endpoint": "https://push.example/one",
                    "user_id": "user-123",
                    "subscription": {
                        "endpoint": "https://push.example/one"
                    },
                }
            ],
            "user_notifications": [
                {"id": 1, "user_id": "user-123", "job_id": 7}
            ],
            "jobs": [
                {
                    "id": 7,
                    "title": "OCaml Engineer",
                    "company": "Example",
                }
            ],
        }

        supabase.select.side_effect = (
            lambda table, query: tables[table]
        )

        with (
            patch.dict(
                notifications.os.environ,
                {
                    "VAPID_PRIVATE_KEY": "private",
                    "VAPID_SUBJECT": "mailto:test@example.com",
                },
                clear=True,
            ),
            patch.dict(
                "sys.modules",
                {
                    "pywebpush": SimpleNamespace(
                        WebPushException=FakeWebPushException,
                        webpush=webpush,
                    )
                },
            ),
        ):
            delivered = notifications.send_web_push(supabase)

        self.assertEqual(delivered, 0)
        self.assertEqual(webpush.call_count, 1)
        supabase.update.assert_not_called()

    def test_expired_push_subscription_is_removed_without_marking_sent(self):
        class FakeWebPushException(Exception):
            pass

        failure = FakeWebPushException("gone")
        failure.response = SimpleNamespace(status_code=410)
        webpush = Mock(side_effect=failure)

        supabase = Mock()

        tables = {
            "web_push_subscriptions": [
                {
                    "endpoint": "https://push.example/expired",
                    "user_id": "user-123",
                    "subscription": {
                        "endpoint": "https://push.example/expired"
                    },
                }
            ],
            "user_notifications": [
                {"id": 1, "user_id": "user-123", "job_id": 7}
            ],
            "jobs": [
                {
                    "id": 7,
                    "title": "OCaml Engineer",
                    "company": "Example",
                }
            ],
        }

        supabase.select.side_effect = (
            lambda table, query: tables[table]
        )

        with (
            patch.dict(
                notifications.os.environ,
                {
                    "VAPID_PRIVATE_KEY": "private",
                    "VAPID_SUBJECT": "mailto:test@example.com",
                },
                clear=True,
            ),
            patch.dict(
                "sys.modules",
                {
                    "pywebpush": SimpleNamespace(
                        WebPushException=FakeWebPushException,
                        webpush=webpush,
                    )
                },
            ),
        ):
            delivered = notifications.send_web_push(supabase)

        self.assertEqual(delivered, 0)

        supabase.delete.assert_called_once_with(
            "web_push_subscriptions",
            {
                "endpoint": "eq.https://push.example/expired"
            },
        )

        supabase.update.assert_not_called()

    def test_expired_subscription_cleanup_failure_does_not_crash(self):
        class FakeWebPushException(Exception):
            pass

        failure = FakeWebPushException("gone")
        failure.response = SimpleNamespace(status_code=410)
        webpush = Mock(side_effect=failure)

        supabase = Mock()

        tables = {
            "web_push_subscriptions": [
                {
                    "endpoint": "https://push.example/expired",
                    "user_id": "user-123",
                    "subscription": {
                        "endpoint": "https://push.example/expired"
                    },
                }
            ],
            "user_notifications": [
                {"id": 1, "user_id": "user-123", "job_id": 7}
            ],
            "jobs": [
                {
                    "id": 7,
                    "title": "OCaml Engineer",
                    "company": "Example",
                }
            ],
        }

        supabase.select.side_effect = (
            lambda table, query: tables[table]
        )

        supabase.delete.side_effect = RuntimeError(
            "Database unavailable"
        )

        with (
            patch.dict(
                notifications.os.environ,
                {
                    "VAPID_PRIVATE_KEY": "private",
                    "VAPID_SUBJECT": "mailto:test@example.com",
                },
                clear=True,
            ),
            patch.dict(
                "sys.modules",
                {
                    "pywebpush": SimpleNamespace(
                        WebPushException=FakeWebPushException,
                        webpush=webpush,
                    )
                },
            ),
        ):
            delivered = notifications.send_web_push(supabase)

        self.assertEqual(delivered, 0)
        supabase.delete.assert_called_once()
        supabase.update.assert_not_called()

    def test_successful_push_marks_each_pending_notification_once(self):
        class FakeWebPushException(Exception):
            pass

        webpush = Mock()
        supabase = Mock()

        tables = {
            "web_push_subscriptions": [
                {
                    "endpoint": "https://push.example/one",
                    "user_id": "user-123",
                    "subscription": {
                        "endpoint": "https://push.example/one"
                    },
                }
            ],
            "user_notifications": [
                {"id": 1, "user_id": "user-123", "job_id": 7},
                {"id": 2, "user_id": "user-123", "job_id": 8},
            ],
            "jobs": [
                {
                    "id": 7,
                    "title": "OCaml Engineer",
                    "company": "Example",
                },
                {
                    "id": 8,
                    "title": "OCaml Intern",
                    "company": "Example",
                },
            ],
        }

        supabase.select.side_effect = (
            lambda table, query: tables[table]
        )

        with (
            patch.dict(
                notifications.os.environ,
                {
                    "VAPID_PRIVATE_KEY": "private",
                    "VAPID_SUBJECT": "mailto:test@example.com",
                },
                clear=True,
            ),
            patch.dict(
                "sys.modules",
                {
                    "pywebpush": SimpleNamespace(
                        WebPushException=FakeWebPushException,
                        webpush=webpush,
                    )
                },
            ),
        ):
            delivered = notifications.send_web_push(supabase)

        self.assertEqual(delivered, 2)
        webpush.assert_called_once()
        self.assertEqual(supabase.update.call_count, 2)

    def test_notification_update_failure_leaves_remaining_notifications_pending(self):
        class FakeWebPushException(Exception):
            pass

        webpush = Mock()
        supabase = Mock()

        tables = {
            "web_push_subscriptions": [
                {
                    "endpoint": "https://push.example/one",
                    "user_id": "user-123",
                    "subscription": {
                        "endpoint": "https://push.example/one"
                    },
                }
            ],
            "user_notifications": [
                {"id": 1, "user_id": "user-123", "job_id": 7},
                {"id": 2, "user_id": "user-123", "job_id": 8},
                {"id": 3, "user_id": "user-123", "job_id": 9},
            ],
            "jobs": [
                {
                    "id": 7,
                    "title": "OCaml Engineer",
                    "company": "Example",
                },
                {
                    "id": 8,
                    "title": "OCaml Intern",
                    "company": "Example",
                },
                {
                    "id": 9,
                    "title": "OCaml Developer",
                    "company": "Example",
                },
            ],
        }

        supabase.select.side_effect = (
            lambda table, query: tables[table]
        )

        supabase.update.side_effect = [
            None,
            RuntimeError("Database unavailable"),
        ]

        with (
            patch.dict(
                notifications.os.environ,
                {
                    "VAPID_PRIVATE_KEY": "private",
                    "VAPID_SUBJECT": "mailto:test@example.com",
                },
                clear=True,
            ),
            patch.dict(
                "sys.modules",
                {
                    "pywebpush": SimpleNamespace(
                        WebPushException=FakeWebPushException,
                        webpush=webpush,
                    )
                },
            ),
        ):
            delivered = notifications.send_web_push(supabase)

        self.assertEqual(delivered, 0)
        webpush.assert_called_once()
        self.assertEqual(supabase.update.call_count, 2)


if __name__ == "__main__":
    unittest.main()
