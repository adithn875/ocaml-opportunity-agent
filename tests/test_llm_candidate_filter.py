import io
import sqlite3
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from ocaml_agent import db, llm_score


SCORES = (90, 80, "Target", "OCaml", "Suitable")


class LlmSummaryTests(unittest.TestCase):
    ELIGIBLE = ("OCaml Engineer", 0, "Build compilers")
    REJECTED = (
        ("Web Developer", 15, "Build sites"),
        ("Data Engineer", 25, "Build pipelines"),
        ("Accountant", 0, "Keep books"),
    )

    def run_scoring(self, jobs, **score_job):
        with tempfile.TemporaryDirectory() as directory:
            database_path = Path(directory) / "agent.db"
            with db.connect(database_path) as connection:
                connection.executemany(
                    """
                    INSERT INTO seen_items (canonical_url, title, score, description)
                    VALUES (?, ?, ?, ?)
                    """,
                    [(f"https://example.com/{i}", *job) for i, job in enumerate(jobs)],
                )

            output = io.StringIO()
            with (
                patch.object(llm_score, "DB_PATH", database_path),
                patch.object(llm_score, "score_job", **score_job),
                patch.object(sys, "argv", ["llm_score.py"]),
                redirect_stdout(output),
            ):
                llm_score.main()
        return output.getvalue()

    def test_summary_counts_jobs_and_groups_reasons(self):
        output = self.run_scoring(
            [self.ELIGIBLE, self.ELIGIBLE, *self.REJECTED],
            side_effect=[SCORES, OSError("offline")],
        )

        for line in (
            "Unscored: 5",
            "Eligible: 2",
            "Scored: 1",
            "Failed: 1",
            "Rejected: 2 - score N is below the 30-point threshold "
            "without an explicit title signal",
            "Rejected: 1 - no deterministic OCaml-relevance evidence",
        ):
            self.assertIn(line + "\n", output)
        self.assertNotIn("::warning::", output)

    def test_warns_when_every_eligible_job_fails(self):
        output = self.run_scoring([self.ELIGIBLE], side_effect=OSError("offline"))

        self.assertIn("\n::warning::LLM scoring failed for all 1", output)

    def test_no_eligible_jobs_is_not_a_warning(self):
        output = self.run_scoring(self.REJECTED, return_value=SCORES)

        self.assertIn("Eligible: 0\n", output)
        self.assertNotIn("::warning::", output)


class LlmCandidateFilterTests(unittest.TestCase):
    def test_rejected_candidates_do_not_reach_the_llm(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            database_path = Path(temporary_directory) / "agent.db"
            connection = sqlite3.connect(database_path)
            try:
                connection.execute(
                    """
                    CREATE TABLE seen_items (
                        id INTEGER PRIMARY KEY,
                        title TEXT,
                        company TEXT,
                        location TEXT,
                        description TEXT,
                        score REAL,
                        source TEXT,
                        llm_score INTEGER,
                        llm_reason TEXT,
                        llm_model TEXT,
                        practicality_score INTEGER,
                        opportunity_class TEXT,
                        practicality_reason TEXT
                    )
                    """
                )
                connection.executemany(
                    """
                    INSERT INTO seen_items
                        (id, title, company, location, description, score, source)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        (1, "[ANN] OCaml release", None, None, "Announcement", 100, None),
                        (2, "OCaml Engineer", None, None, "Build compilers", 0, None),
                        (
                            3,
                            "Offering One-on-One OCaml Tutoring",
                            None,
                            None,
                            "Learn OCaml",
                            30,
                            "agent-search:rss",
                        ),
                    ],
                )
                connection.commit()
            finally:
                connection.close()

            with (
                patch.object(llm_score, "DB_PATH", database_path),
                patch.object(
                    llm_score,
                    "score_job",
                    return_value=(90, 80, "Target", "OCaml", "Suitable"),
                ) as score_job,
                patch.object(sys, "argv", ["llm_score.py"]),
                redirect_stdout(io.StringIO()),
            ):
                llm_score.main()

        self.assertEqual(score_job.call_count, 1)
        self.assertEqual(score_job.call_args.args[0]["id"], 2)
