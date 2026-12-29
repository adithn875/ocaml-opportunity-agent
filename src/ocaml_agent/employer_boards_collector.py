"""Collect relevant roles from the official job feeds of chosen employers.

Greenhouse and Ashby publish these feeds for reading, and they need no key.
To follow another employer, add its board to BOARDS.
"""

import re
import sqlite3
from html import unescape
from pathlib import Path

import requests

USER_AGENT = "job-list-reader/1.0"
FEED_URLS = {
    "ashby": "https://api.ashbyhq.com/posting-api/job-board/{}",
    "greenhouse": "https://boards-api.greenhouse.io/v1/boards/{}/jobs?content=true",
}
# These employers have hired for OCaml, or build proof tools.
BOARDS = (
    ("Harmonic", "ashby", "harmonic"),
    ("Axiom Math", "ashby", "axiommath"),
    ("Semgrep", "ashby", "semgrep"),
    ("Trilitech", "ashby", "trilitech"),
    ("Tweag", "greenhouse", "tweag"),
    ("Ahrefs", "greenhouse", "ahrefsjobs"),
    ("Kronus", "ashby", "kronus"),
    ("Obsidian Systems", "ashby", "obsidiansystems"),
)

DB_PATH = Path("data/agent.db")

RELEVANT_TEXT = re.compile(r"\b(?:ocaml|rocq|coq)\b", re.IGNORECASE)
RELEVANT_TITLE = re.compile(
    r"\b(?:compilers?|formal (?:methods|verification)|program analysis"
    r"|static analysis|programming languages?|theorem prov\w+)\b",
    re.IGNORECASE,
)


def fetch_board(platform, slug):
    response = requests.get(
        FEED_URLS[platform].format(slug), headers={"User-Agent": USER_AGENT}, timeout=30
    )
    response.raise_for_status()
    return response.json()["jobs"]


def parse_job(company, platform, job):
    """Convert one feed entry to the columns stored in SQLite."""
    if platform == "ashby":
        url, location = job["jobUrl"], job.get("location")
        posted, description = job.get("publishedAt"), job.get("descriptionPlain")
    else:
        url, location = job["absolute_url"], (job.get("location") or {}).get("name")
        posted, description = job.get("first_published"), unescape(job.get("content") or "")
    return {
        "url": url,
        "title": " ".join(job["title"].split()),
        "company": company,
        "location": location,
        "posted_date": (posted or "")[:10] or None,
        "description": description or "",
    }


def is_relevant(job):
    return bool(RELEVANT_TITLE.search(job["title"])) or bool(
        RELEVANT_TEXT.search(f"{job['title']} {job['description']}")
    )


def collect_jobs():
    """Return relevant roles. One failing board does not stop the others."""
    jobs = []
    failures = []
    for company, platform, slug in BOARDS:
        try:
            entries = [
                job for job in fetch_board(platform, slug) if job.get("isListed", True)
            ]
            relevant = [
                job for job in (parse_job(company, platform, entry) for entry in entries)
                if is_relevant(job)
            ]
        except (requests.RequestException, KeyError, ValueError) as error:
            print(f"::warning::{company} job feed failed ({type(error).__name__}).")
            failures.append(company)
            continue
        print(f"{company}: {len(relevant)} relevant of {len(entries)} roles")
        jobs += relevant
    if len(failures) == len(BOARDS):
        raise RuntimeError("every employer job feed failed")
    return jobs


def save_jobs(jobs):
    """Insert new roles, and refresh roles that are still listed."""
    con = sqlite3.connect(DB_PATH)
    con.executemany(
        """
        INSERT INTO seen_items (
            canonical_url, title, company, location, posted_date, source, description
        )
        VALUES (:url, :title, :company, :location, :posted_date, :company, :description)
        ON CONFLICT(canonical_url) DO UPDATE SET
            description = excluded.description,
            last_seen = CURRENT_TIMESTAMP
        """,
        jobs,
    )
    con.commit()
    con.close()


def main():
    save_jobs(collect_jobs())


if __name__ == "__main__":
    main()
