import io
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from ocaml_agent import collect, db


class CollectorListTests(unittest.TestCase):
    @patch.object(collect, "record_run")
    @patch.object(collect, "database_count", return_value=0)
    @patch.object(collect, "run_collector", return_value=True)
    def test_agent_search_is_not_collected(self, run_collector, *_):
        collect.main()

        names = [call.args[0] for call in run_collector.call_args_list]
        self.assertIn("Jane Street", names)
        self.assertNotIn("Agent Search", names)

    @patch.object(collect, "record_run")
    @patch.object(collect, "database_count", return_value=0)
    @patch.object(collect, "record_source_run")
    @patch.object(collect, "run_with_timeout", side_effect=RuntimeError("HTTP 503"))
    def test_failed_sources_do_not_stop_the_run(self, run, record_source, _, record):
        collect.main()

        self.assertGreater(run.call_count, 1)
        self.assertEqual(record_source.call_count, run.call_count)
        self.assertEqual(record.call_args.kwargs["sources_failed"], run.call_count)


class CollectorRunTests(unittest.TestCase):
    def test_timeout_stops_a_slow_collector(self):
        with self.assertRaisesRegex(collect.CollectorTimeoutError, "time limit"):
            collect.run_with_timeout(lambda: time.sleep(0.05), timeout_seconds=0.01)

    def test_successful_collector_records_source_health(self):
        with tempfile.TemporaryDirectory() as directory:
            database_path = Path(directory) / "agent.db"

            def collect_one_job():
                with db.connect(database_path) as connection:
                    connection.execute(
                        """
                        INSERT INTO seen_items (canonical_url, title)
                        VALUES (?, ?)
                        """,
                        ("https://example.com/jobs/1", "OCaml Engineer"),
                    )

            with patch.object(collect, "DB_PATH", database_path):
                self.assertTrue(collect.run_collector("Example", collect_one_job))

            with db.connect(database_path) as connection:
                row = connection.execute(
                    """
                    SELECT source, status, new_items, error
                    FROM source_runs
                    """
                ).fetchone()

        self.assertEqual(row, ("Example", "ok", 1, None))

    def test_failed_collector_records_error(self):
        output = io.StringIO()
        with tempfile.TemporaryDirectory() as directory:
            database_path = Path(directory) / "agent.db"

            def fail_collection():
                raise RuntimeError("source unavailable")

            with (
                patch.object(collect, "DB_PATH", database_path),
                redirect_stdout(output),
            ):
                self.assertFalse(collect.run_collector("Example", fail_collection))

            with db.connect(database_path) as connection:
                row = connection.execute(
                    """
                    SELECT source, status, new_items, error
                    FROM source_runs
                    """
                ).fetchone()

        self.assertEqual(row, ("Example", "failed", 0, "source unavailable"))
        self.assertIn(
            "\n::warning::Example collection failed: source unavailable\n",
            output.getvalue(),
        )


class BacklogTests(unittest.TestCase):
    """The first roles of a new source are old, so they must not cause alerts."""

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "agent.db"
        patcher = patch.object(collect, "DB_PATH", self.path)
        patcher.start()
        self.addCleanup(patcher.stop)

    def collect(self, name, *jobs, fail=False):
        def save():
            with db.connect(self.path) as connection:
                connection.executemany(
                    "INSERT INTO seen_items (canonical_url, title, source) VALUES (?, 'x', ?)", jobs
                )
            if fail:
                raise RuntimeError("offline")

        with redirect_stdout(io.StringIO()):
            collect.run_collector(name, save)

    def emailed(self):
        with db.connect(self.path) as connection:
            return dict(connection.execute("SELECT canonical_url, emailed FROM seen_items"))

    def test_only_roles_found_after_the_first_run_are_news(self):
        self.collect("Feeds", ("old", "A"))
        self.collect("Feeds", ("new", "A"))
        self.assertEqual(self.emailed(), {"old": 2, "new": 0})

    def test_an_employer_added_to_a_known_collector_has_a_backlog_too(self):
        self.collect("Feeds", ("a1", "A"))
        self.collect("Feeds", ("a2", "A"), ("b1", "B"))
        self.collect("Feeds", ("b2", "B"))
        self.assertEqual(self.emailed(), {"a1": 2, "a2": 0, "b1": 2, "b2": 0})

    def test_a_failed_first_run_does_not_use_up_the_first_run(self):
        self.collect("Feeds", ("a1", "A"), fail=True)
        self.collect("Feeds", ("a2", "A"))
        self.assertEqual(self.emailed(), {"a1": 2, "a2": 2})

    def test_a_collector_that_reads_more_languages_has_a_backlog(self):
        with db.connect(self.path) as connection:
            connection.execute(
                "INSERT INTO seen_items (canonical_url, title, source) VALUES ('ocaml', 'x', 'HN')"
            )
            connection.execute(
                "INSERT INTO source_runs (source, started_at, finished_at, status, duration_seconds)"
                " VALUES ('HN Who''s Hiring', '2026-12-01', '2026-12-01', 'ok', 1)"
            )
        self.collect("Hacker News", ("rust", "HN"))
        self.assertEqual(self.emailed(), {"ocaml": 0, "rust": 2})
