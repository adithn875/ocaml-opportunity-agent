import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import requests

from ocaml_agent import db, link_check

NOW = datetime(2026, 12, 28, 8, 0, tzinfo=timezone.utc)
JOB_URL = "https://example.com/careers/jobs/123"


def page(status=200, url=JOB_URL, text="Software Engineer", content_type="text/html"):
    return SimpleNamespace(
        status_code=status, url=url, text=text, headers={"Content-Type": content_type}
    )


class ClassifyTests(unittest.TestCase):
    def test_pages(self):
        inria = "<h4>Désolé, la page que vous cherchez à atteindre ne peut pas être trouvée.</h4>"
        examples = (
            ("ok", page()),
            ("ok", page(url="https://www.example.com/careers/jobs/123/")),
            ("ok", page(text="%PDF", content_type="application/pdf")),
            ("gone", page(404)),
            ("gone", page(410)),
            ("gone", page(text=inria)),
            ("gone", page(url="https://example.com/careers/jobs?error=true")),
            ("gone", page(url="https://example.com/")),
            ("unknown", page(403)),
            ("unknown", page(429)),
            ("unknown", page(503)),
        )
        for expected, response in examples:
            with self.subTest(expected=expected, response=response):
                self.assertEqual(link_check.classify(JOB_URL, response), expected)


class CheckHostTests(unittest.TestCase):
    def check(self, *responses):
        with (
            patch.object(link_check, "fetch", side_effect=responses) as fetch,
            patch.object(link_check.time, "sleep") as sleep,
        ):
            results = link_check.check_host([(1, JOB_URL)])
        return results[0][2], fetch.call_count, sleep.call_count

    def test_robots_rules_are_followed(self):
        rules = "User-agent: *\nDisallow: /careers/"
        self.assertEqual(self.check(page(text=rules)), ("unknown", 1, 0))
        self.assertEqual(self.check(page(404), page()), ("ok", 2, 1))
        self.assertEqual(self.check(page(503)), ("unknown", 1, 0))

    def test_connection_failures_prove_nothing(self):
        failure = requests.ConnectionError("offline")
        self.assertEqual(self.check(failure), ("unknown", 1, 0))
        self.assertEqual(self.check(page(404), failure), ("unknown", 2, 1))


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.connection = db.connect(Path(directory.name) / "agent.db")
        self.addCleanup(self.connection.close)

    def add(self, url=JOB_URL, source="OCaml.org jobs", final_score=50, age_days=0):
        return self.connection.execute(
            """
            INSERT INTO seen_items (canonical_url, title, source, final_score, last_seen)
            VALUES (?, 'Engineer', ?, ?, datetime('now', ?))
            """,
            (url, source, final_score, f"-{age_days} days"),
        ).lastrowid

    def state(self, job_id):
        return self.connection.execute(
            "SELECT link_ok_at IS NOT NULL, gone_since IS NOT NULL, closed_at IS NOT NULL"
            " FROM seen_items WHERE id = ?",
            (job_id,),
        ).fetchone()

    def test_only_unconfirmed_scored_jobs_are_selected(self):
        feed = self.add()
        dropped = self.add("https://example.com/2", "Inria", age_days=5)
        board = self.add("https://example.com/7", "FVjobs")
        self.add("https://example.com/3", "Inria")
        self.add("https://example.com/4", final_score=None)
        self.add("https://example.com/5", "agent-search:web", age_days=5)
        self.add("https://discuss.ocaml.org/t/6", "OCaml Discuss Jobs")
        self.assertEqual([job_id for job_id, _ in link_check.select_jobs(self.connection)], [feed, dropped, board])

    def test_a_job_closes_only_after_two_failures_a_day_apart(self):
        job_id = self.add()

        def save(status, hours):
            link_check.save_result(self.connection, job_id, status, NOW + timedelta(hours=hours))
            return self.state(job_id)

        self.assertEqual(save("gone", 0), (0, 1, 0))
        self.assertEqual(save("gone", 23), (0, 1, 0))
        self.assertEqual(save("unknown", 24), (0, 1, 0))
        self.assertEqual(save("gone", 24), (0, 1, 1))
        self.assertEqual(save("unknown", 48), (0, 1, 1))
        # A page that comes back reopens the job and restarts the count.
        self.assertEqual(save("ok", 72), (1, 0, 0))
        self.assertEqual(save("gone", 96), (1, 1, 0))


if __name__ == "__main__":
    unittest.main()
