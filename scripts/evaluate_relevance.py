"""Compare the candidate rules with the hand-labelled jobs.

Usage: PYTHONPATH=src python scripts/evaluate_relevance.py jobs.json

jobs.json is the public jobs API response. Its IDs are the ones in the labels;
agent.db numbers some of the same jobs differently. Labels without an ID hold
their own text, and tests/test_relevance_labels.py checks them.
"""

import json
import sys
from pathlib import Path

from ocaml_agent.llm_score import rejection_reason
from ocaml_agent.score_jobs import score_job

LABELS = Path("tests/data/relevance_labels.json")


def main():
    jobs = {job["id"]: job for job in json.loads(Path(sys.argv[1]).read_text())}
    missed, wrongly_accepted = [], []
    labels = [label for label in json.loads(LABELS.read_text()) if label.get("id") in jobs]
    for label in labels:
        job = dict(jobs[label["id"]])
        job["score"] = score_job(job)
        accepted = rejection_reason(job) is None
        relevant = label["label"] == "relevant"
        if relevant and not accepted:
            missed.append((label, job["score"]))
        elif accepted and not relevant:
            wrongly_accepted.append((label, job["score"]))

    print(f"Labelled jobs: {len(labels)}")
    for name, rows in (("Relevant but missed", missed), ("Wrongly accepted", wrongly_accepted)):
        print(f"\n{name}: {len(rows)}")
        for label, score in rows:
            print(f'  {label["id"]} [{label["source"]}] score {score}: {label["title"][:80]}')


if __name__ == "__main__":
    main()
