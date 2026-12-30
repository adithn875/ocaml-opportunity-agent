
"""Python adapter for the OCaml candidate eligibility evaluator."""

import json
import subprocess
from pathlib import Path
from typing import Any, Mapping


OCAML_EVALUATOR = (
    Path(__file__).resolve().parents[2]
    / "ocaml-scoring"
    / "ocaml_scoring"
    / "_build"
    / "default"
    / "bin"
    / "main.exe"
)


def evaluate_candidate(job: Mapping[str, Any]) -> dict[str, Any]:
    """Evaluate one job using OCaml and return its JSON decision."""

    title = job.get("title")
    if title is None:
        title = ""
    elif not isinstance(title, str):
        raise ValueError("candidate title must be a string or null")

    description = job.get("description")
    if description is not None and not isinstance(description, str):
        raise ValueError("candidate description must be a string or null")

    source = job.get("source")
    if source is not None and not isinstance(source, str):
        raise ValueError("candidate source must be a string or null")

    payload = {
        "title": title,
        "description": description,
        "source": source,
    }

    try:
        result = subprocess.run(
            [str(OCAML_EVALUATOR), "--evaluate-candidate"],
            input=json.dumps(payload) + "\n",
            text=True,
            capture_output=True,
            check=True,
        )
        decision = json.loads(result.stdout)
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError) as exc:
        raise RuntimeError(
            f"OCaml candidate evaluator failed or returned invalid JSON: {exc}"
        ) from exc

    if not isinstance(decision, dict):
        raise RuntimeError("OCaml evaluator returned a non-object JSON value")

    if not isinstance(decision.get("accepted"), bool):
        raise RuntimeError("OCaml evaluator returned an invalid 'accepted' value")

    if not isinstance(decision.get("reason"), str):
        raise RuntimeError("OCaml evaluator returned an invalid 'reason' value")

    languages = decision.get("languages")
    if not isinstance(languages, list) or not all(
        isinstance(language, str) for language in languages
    ):
        raise RuntimeError("OCaml evaluator returned invalid 'languages'")

    return decision
