import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ocaml_agent import db, jane_street_collector
from ocaml_agent.jane_street_collector import discover_jobs, is_ocaml_job


def job(position=None, overview=None, **extra):
    """Build a realistic Jane Street main.json record for filter tests."""

    record = {"id": 1001, "position": position, "overview": overview}
    record.update(extra)
    return record


class JaneStreetFilterTests(unittest.TestCase):
    def test_strong_title_signals_are_accepted(self):
        titles = (
            "OCaml Engineer",
            "OxCaml Educator",
            "Compiler Engineer",
            "Programming Language Engineer",
            "Type Systems Researcher",
            "Formal Methods Engineer",
            "Functional Programming Instructor",
        )

        for title in titles:
            with self.subTest(title=title):
                self.assertTrue(is_ocaml_job(job(position=title)))

    def test_static_analysis_title_needs_programming_context(self):
        self.assertTrue(
            is_ocaml_job(
                job(
                    position="Static Analysis Engineer",
                    overview="Build static analysis tools for source code.",
                )
            )
        )
        self.assertFalse(
            is_ocaml_job(
                job(
                    position="Static Analysis Engineer",
                    overview="Analyze semiconductor timing and physical design.",
                )
            )
        )

    def test_substantive_overview_signals_are_accepted(self):
        examples = (
            job(
                position="Software Engineer",
                overview="Develop OxCaml compiler optimizations and infrastructure.",
            ),
            job(
                position="Research Engineer",
                overview="Research programming-language implementation and type inference.",
            ),
            job(
                position="R&D Engineer",
                overview="Build compiler tooling and language infrastructure.",
            ),
            job(
                position="Verification Engineer",
                overview="Apply formal verification to programs and compiler passes.",
            ),
            job(
                position="Software Engineer",
                overview="Build and maintain OCaml software systems for developers.",
            ),
        )

        for record in examples:
            with self.subTest(record=record):
                self.assertTrue(is_ocaml_job(record))

    def test_incidental_or_unrelated_roles_are_rejected(self):
        examples = (
            job(
                position="ASIC Engineer",
                overview=(
                    "Design ASICs. Our hardware toolchain is embedded in OCaml, "
                    "but this role focuses on physical design."
                ),
            ),
            job(
                position="Hardware Engineer",
                overview="Design FPGA systems and verify hardware components.",
            ),
            job(
                position="Network Engineer",
                overview="Operate low-latency network infrastructure.",
            ),
            job(
                position="Quantitative Trader",
                overview=(
                    "Develop trading strategies and manage risk. Jane Street "
                    "uses OCaml as its primary development language."
                ),
            ),
            job(
                position="Windows Engineer",
                overview="Support Windows hosts; the company also uses OCaml.",
            ),
            job(
                position="Windows Engineer",
                overview=(
                    "You'll also learn how we use OCaml (our primary development "
                    "language), F#, and PowerShell in our day-to-day work."
                ),
            ),
            job(
                position="Linux Engineer",
                overview="Have a willingness to learn OCaml, our language of choice.",
            ),
            job(
                position="Trading Desk Operations Engineer",
                overview="Our curriculum covers languages from Bash to OCaml.",
            ),
            job(
                position="Software Engineer",
                overview="Build reliable internal web services in Python.",
            ),
        )

        for record in examples:
            with self.subTest(record=record):
                self.assertFalse(is_ocaml_job(record))

    def test_roles_that_write_ocaml_are_accepted(self):
        examples = (
            job(
                position="Software Engineer",
                overview=(
                    "We are big believers in functional programming and use OCaml, "
                    "a statically typed functional programming language, as our "
                    "primary tool."
                ),
            ),
            job(
                position="Software Engineer",
                overview="Learn how we use OCaml (our primary development language).",
            ),
            job(
                position="Production Engineer",
                overview=(
                    "We split our time between OCaml software development project "
                    "work and a support rotation."
                ),
            ),
            job(
                position="Hardware Engineer (FPGA/ASIC)",
                overview="Your work will predominantly involve OCaml & Hardcaml.",
            ),
            job(
                position="Low-Latency Engineer",
                overview="We build systems primarily in OCaml with some C.",
            ),
            job(
                position="Data Engineer",
                overview="You’ll write Python, SQL, and OCaml.",
            ),
        )

        for record in examples:
            with self.subTest(record=record):
                self.assertTrue(is_ocaml_job(record))

    def test_overview_text_keeps_nested_text(self):
        self.assertEqual(
            jane_street_collector.overview_text(
                job(overview="<p><span>Uses <b>OCaml</b>, daily.<br></span></p><li>R&amp;D</li>")
            ),
            "Uses OCaml, daily. R&D",
        )
        self.assertEqual(jane_street_collector.overview_text(job()), "")

    def test_explicit_programming_language_work_overrides_a_broad_title(self):
        self.assertTrue(
            is_ocaml_job(
                job(
                    position="Hardware Engineer",
                    overview="Implement compiler infrastructure for OxCaml.",
                )
            )
        )

    def test_metadata_is_not_used_as_a_relevance_signal(self):
        self.assertFalse(
            is_ocaml_job(
                job(
                    position="Operations Analyst",
                    overview="Coordinate daily accounting processes.",
                    team="OCaml Platform",
                    category="OCaml-related metadata",
                )
            )
        )

    def test_missing_or_malformed_optional_fields_are_handled_safely(self):
        malformed_records = (
            job(position="", overview=""),
            job(position=["OCaml Engineer"], overview="Build compilers."),
            job(position="Engineer", overview={"text": "OCaml"}),
            {"position": "Engineer", "overview": None},
            None,
        )

        for record in malformed_records:
            with self.subTest(record=record):
                self.assertFalse(is_ocaml_job(record))

        self.assertTrue(
            is_ocaml_job(
                job(position=None, overview="Build compiler infrastructure.")
            )
        )
        self.assertTrue(is_ocaml_job(job(position="Compiler Engineer")))

    def test_optional_description_is_supported_without_metadata_scanning(self):
        self.assertTrue(
            is_ocaml_job(
                job(
                    position="Engineer",
                    overview=None,
                    description="Implement OCaml software systems for developers.",
                )
            )
        )

    def test_matching_is_case_insensitive(self):
        self.assertTrue(
            is_ocaml_job(
                job(
                    position="engineer",
                    overview="BUILD OXCAML COMPILER INFRASTRUCTURE.",
                )
            )
        )


class JaneStreetDiscoveryTests(unittest.TestCase):
    @patch("ocaml_agent.jane_street_collector.fetch_json")
    def test_discover_jobs_uses_active_position_ids(self, mock_fetch_json):
        mock_fetch_json.side_effect = [
            [
                job(position="Compiler Engineer", id=1),
                job(position="Network Engineer", id=2),
            ],
            [1],
        ]

        active_jobs = discover_jobs()

        self.assertEqual([record["id"] for record in active_jobs], [1])


class JaneStreetRefreshTests(unittest.TestCase):
    OLD = "2026-10-01 00:00:00"
    POSITION_URL = "https://www.janestreet.com/join-jane-street/position/{}/"

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.database_path = Path(directory.name) / "agent.db"

        for target, replacement in (
            ("DB_PATH", self.database_path),
            ("fetch_position", lambda url: None),
        ):
            patcher = patch.object(jane_street_collector, target, replacement)
            patcher.start()
            self.addCleanup(patcher.stop)

        # 10 is stored and open, 100 is stored and closed. Neither passes the
        # OCaml filter. The last row shares an ID but has another source.
        self.store(self.POSITION_URL.format(10), "Jane Street")
        self.store(self.POSITION_URL.format(100), "Jane Street")
        self.store("https://example.com/position/10/", "Other")

    def store(self, url, source):
        connection = db.connect(self.database_path)
        connection.execute(
            """
            INSERT INTO seen_items (
                canonical_url, title, source, description, score, llm_score,
                final_score, first_seen, last_seen
            )
            VALUES (?, 'Network Engineer', ?, 'Stored text', 61, 42, 55, ?, ?)
            """,
            (url, source, self.OLD, self.OLD),
        )
        connection.commit()
        connection.close()

    def rows(self):
        connection = db.connect(self.database_path)
        connection.row_factory = db.sqlite3.Row
        rows = [
            dict(row)
            for row in connection.execute("SELECT * FROM seen_items ORDER BY id")
        ]
        connection.close()
        return rows

    def collect(self, *responses):
        with patch.object(
            jane_street_collector, "fetch_json", side_effect=responses
        ):
            return jane_street_collector.collect_ocaml_jobs()

    def test_only_open_jane_street_roles_are_refreshed(self):
        before = self.rows()

        # 11 is open but neither stored nor OCaml-related.
        network = "Network Engineer"
        collected = self.collect(
            [job(network, id=10), job(network, id=11), job(network, id=100)],
            [10, 11],
        )

        after = self.rows()
        self.assertEqual(collected, [])
        self.assertEqual(len(after), len(before))
        self.assertGreater(after[0]["last_seen"], self.OLD)
        self.assertEqual(after[1]["last_seen"], self.OLD)
        self.assertEqual(after[2]["last_seen"], self.OLD)

    def test_refresh_changes_only_last_seen(self):
        before = self.rows()[0]

        self.collect([job("Network Engineer", id=10)], [10])

        after = self.rows()[0]
        self.assertNotEqual(after.pop("last_seen"), before.pop("last_seen"))
        self.assertEqual(after, before)

    def test_save_updates_the_description_and_keeps_the_scores(self):
        parsed = {
            "url": self.POSITION_URL.format(10), "title": "Production Engineer",
            "company": "Jane Street", "location": "NYC", "source": "Jane Street",
            "description": "Cut",
        }
        overview = "<p><span>OCaml software development</span> work</p>"
        with patch.object(jane_street_collector, "fetch_position", return_value=parsed):
            collected = self.collect([job("Production Engineer", overview, id=10)], [10])
        jane_street_collector.save_jobs(collected)

        after = self.rows()[0]
        self.assertEqual(after["description"], "OCaml software development work")
        self.assertEqual((after["score"], after["llm_score"], after["final_score"]), (61, 42, 55))

        # An empty description never replaces a stored one.
        jane_street_collector.save_jobs([{**parsed, "description": ""}])
        self.assertEqual(self.rows()[0]["description"], after["description"])

    def test_failed_or_empty_discovery_refreshes_nothing(self):
        before = self.rows()
        active = [job("Network Engineer", id=10)]

        for responses in (([], []), (active, [])):
            with self.subTest(responses=responses):
                self.collect(*responses)
                self.assertEqual(self.rows(), before)

        failure = RuntimeError("HTTP 503")
        for responses in ((failure,), (active, failure)):
            with self.subTest(responses=responses):
                with self.assertRaises(RuntimeError):
                    self.collect(*responses)
                self.assertEqual(self.rows(), before)


if __name__ == "__main__":
    unittest.main()
