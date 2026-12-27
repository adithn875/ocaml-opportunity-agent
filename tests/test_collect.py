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
