
import json
import os
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from ocaml_agent.ocaml_candidates import OCAML_EVALUATOR, evaluate_candidate


class EvaluateCandidateTests(unittest.TestCase):
    @patch("ocaml_agent.ocaml_candidates.subprocess.run")
    def test_returns_valid_candidate_decision(self, mock_run):
        mock_run.return_value = subprocess.CompletedProcess(
            args=["main.exe", "--evaluate-candidate"],
            returncode=0,
            stdout=json.dumps(
                {
                    "accepted": True,
                    "reason": "names a functional language: OCaml",
                    "languages": ["OCaml"],
                }
            ),
            stderr="",
        )

        result = evaluate_candidate(
            {
                "title": "OCaml Compiler Engineer",
                "score": 25,
                "description": "Build compiler tooling.",
                "source": None,
            }
        )

        self.assertTrue(result["accepted"])
        self.assertEqual(result["languages"], ["OCaml"])
        self.assertEqual(
            mock_run.call_args.args[0][-1],
            "--evaluate-candidate",
        )
        sent_payload = json.loads(mock_run.call_args.kwargs["input"])
        self.assertEqual(sent_payload["title"], "OCaml Compiler Engineer")

    @patch("ocaml_agent.ocaml_candidates.subprocess.run")
    def test_rejects_malformed_input_before_starting_the_evaluator(self, mock_run):
        invalid_jobs = (
            {"title": ["Engineer"]},
            {"title": "Engineer", "description": 42},
            {"title": "Engineer", "source": 42},
        )

        for job in invalid_jobs:
            with self.subTest(job=job):
                with self.assertRaises(ValueError):
                    evaluate_candidate(job)

        mock_run.assert_not_called()

    @patch("ocaml_agent.ocaml_candidates.subprocess.run")
    def test_rejects_invalid_json(self, mock_run):
        mock_run.return_value = subprocess.CompletedProcess(
            args=["main.exe"],
            returncode=0,
            stdout="not JSON",
            stderr="",
        )

        with self.assertRaisesRegex(RuntimeError, "invalid JSON"):
            evaluate_candidate({"title": "Engineer"})

    @patch("ocaml_agent.ocaml_candidates.subprocess.run")
    def test_rejects_invalid_decision_shape(self, mock_run):
        mock_run.return_value = subprocess.CompletedProcess(
            args=["main.exe"],
            returncode=0,
            stdout=json.dumps({"accepted": "yes"}),
            stderr="",
        )

        with self.assertRaisesRegex(RuntimeError, "invalid 'accepted'"):
            evaluate_candidate({"title": "Engineer"})

    @patch("ocaml_agent.ocaml_candidates.subprocess.run")
    def test_reports_subprocess_failure(self, mock_run):
        mock_run.side_effect = subprocess.CalledProcessError(
            1, ["main.exe"], stderr="OCaml process failed"
        )

        with self.assertRaisesRegex(RuntimeError, "evaluator failed"):
            evaluate_candidate({"title": "Engineer"})

    @patch("ocaml_agent.ocaml_candidates.subprocess.run")
    def test_reports_missing_executable(self, mock_run):
        mock_run.side_effect = FileNotFoundError("main.exe not found")

        with self.assertRaisesRegex(RuntimeError, "main.exe not found"):
            evaluate_candidate({"title": "Engineer"})

    @unittest.skipUnless(OCAML_EVALUATOR.is_file(), "run dune build first")
    def test_evaluator_path_is_independent_of_current_directory(self):
        original_directory = os.getcwd()
        with tempfile.TemporaryDirectory() as temporary_directory:
            try:
                os.chdir(temporary_directory)
                decision = evaluate_candidate(
                    {"title": "OCaml Compiler Engineer", "score": 0}
                )
            finally:
                os.chdir(original_directory)

        self.assertTrue(decision["accepted"])
        self.assertEqual(decision["languages"], ["OCaml"])

    @unittest.skipUnless(OCAML_EVALUATOR.is_file(), "run dune build first")
    def test_cli_rejects_invalid_json_and_wrong_field_types(self):
        for payload, expected_message in (
            ("{not JSON}\n", "invalid JSON"),
            ('{"title":["Engineer"]}\n', "candidate title"),
        ):
            with self.subTest(payload=payload):
                result = subprocess.run(
                    [str(OCAML_EVALUATOR), "--evaluate-candidate"],
                    input=payload,
                    text=True,
                    capture_output=True,
                    check=False,
                )

                self.assertEqual(result.returncode, 2)
                self.assertIn(expected_message, result.stderr)
                self.assertEqual(result.stdout, "")

    @unittest.skipUnless(OCAML_EVALUATOR.is_file(), "run dune build first")
    def test_json_scoring_mode(self):
        result = subprocess.run(
            [str(OCAML_EVALUATOR), "--json"],
            input="OCaml Compiler Engineer\n\n\nWork on the OCaml compiler.\n",
            text=True,
            capture_output=True,
            check=True,
        )

        self.assertEqual(
            json.loads(result.stdout),
            {
                "title": "OCaml Compiler Engineer",
                "score": 50,
                "signals": [
                    {"name": "OCaml", "weight": 50},
                ],
            },
        )


if __name__ == "__main__":
    unittest.main()
