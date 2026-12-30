import json
import subprocess
import unittest
from unittest.mock import patch

from ocaml_agent.score_jobs import score_job


class ScoreJobsTests(unittest.TestCase):
    @patch("ocaml_agent.score_jobs.subprocess.run")
    def test_score_job_reads_score_from_json(self, mock_run):
        mock_run.return_value = subprocess.CompletedProcess(
            args=["ocaml-scorer", "--json"],
            returncode=0,
            stdout=json.dumps(
                {
                    "title": "OCaml Compiler Engineer",
                    "score": 70,
                    "signals": [
                        {"name": "OCaml", "weight": 30},
                        {"name": "Compiler", "weight": 25},
                        {"name": "Functional programming", "weight": 15},
                    ],
                }
            ),
            stderr="",
        )

        job = {
            "title": "OCaml Compiler Engineer",
            "company": "Example Company",
            "location": "Remote",
            "description": "Work on OCaml compiler tools.",
        }

        score = score_job(job)

        self.assertEqual(score, 70)
        self.assertIn("--json", mock_run.call_args.args[0])

    def test_every_description_line_reaches_the_real_scorer(self):
        score = score_job(
            {
                "title": "Software Engineer",
                "company": "Example Company",
                "location": "Paris",
                "description": "Join our team.\nWork on an OCaml compiler.",
            }
        )

        self.assertEqual(score, 30)

    def test_line_break_in_title_does_not_shift_other_fields(self):
        job = {
            "title": "Software\r\n   Engineer",
            "company": None,
            "location": "Paris",
            "description": "Work on an OCaml compiler.",
        }

        self.assertEqual(score_job(job), 30)
        self.assertEqual(
            score_job(job), score_job({**job, "title": "Software Engineer"})
        )


if __name__ == "__main__":
    unittest.main()
