import io
import json
import sqlite3
import sys
import tempfile
import unittest
import urllib.error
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

    def test_daily_limit_stops_scoring_and_keeps_earlier_scores(self):
        limit = llm_score.DailyLimitReached("asked to wait 900s")
        for results in ([SCORES, limit], [SCORES, ValueError("bad JSON"), limit]):
            output = self.run_scoring([self.ELIGIBLE] * 3, side_effect=results)
            self.assertIn("Daily limit reached (asked to wait 900s)", output)
            self.assertIn("Scored: 1", output)
            self.assertIn("Failed: 2", output)

    def test_the_daily_run_waits_as_long_as_the_provider_asks(self):
        busy = urllib.error.HTTPError("https://example.com", 429, "Busy", {"Retry-After": "41"}, None)
        answer = {"choices": [{"message": {"content": json.dumps({
            "technical_score": 90, "practicality_score": 80, "classification": "Target",
            "technical_reason": "OCaml", "practicality_reason": "Suitable",
        })}}]}
        job = dict.fromkeys(("title", "company", "location", "description"), "x")
        with (
            patch.object(llm_score, "request_completion", side_effect=[busy, busy, busy, answer]),
            patch.object(llm_score.time, "sleep") as sleep,
        ):
            self.assertEqual(llm_score.score_job(job), SCORES)
        self.assertEqual([call.args[0] for call in sleep.call_args_list], [41, 41, 41])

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
