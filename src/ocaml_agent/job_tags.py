"""The functional languages each listing is about.

The list of languages and the rules for finding them are in the OCaml scorer
(ocaml-scoring/ocaml_scoring/lib). Tags, filters, alerts and the website use its answer.
"""

import json
import subprocess

from .ocaml_candidates import OCAML_EVALUATOR


def find_languages(jobs):
    """Return {"languages": [names], "clear": bool} for each job.

    The most important language comes first. "Clear" is false when every language is
    only an example or a bonus. A job is a mapping with a title, description and source.
    """
    lines = [
        json.dumps({field: job.get(field) or "" for field in ("title", "description", "source")})
        for job in jobs
    ]
    if not lines:
        return []
    result = subprocess.run(
        [str(OCAML_EVALUATOR), "--languages"],
        input="\n".join(lines) + "\n",
        text=True,
        capture_output=True,
        check=True,
    )
    answers = [json.loads(line) for line in result.stdout.splitlines()]
    if len(answers) != len(lines):
        raise RuntimeError("the OCaml scorer did not answer for every job")
    return answers


def language_tags(jobs):
    """Return the list of language names of each job."""
    return [answer["languages"] for answer in find_languages(jobs)]


def derive_tags(title, description="", source=""):
    """Return the language names of one listing."""
    return language_tags([{"title": title, "description": description, "source": source}])[0]
