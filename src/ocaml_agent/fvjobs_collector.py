"""Collect roles that use a functional language from FVjobs, a community board for formal verification.

Its job data is in the public domain (CC0), and it publishes one file for reuse:
https://github.com/typetheoryforall/FVjobs/blob/main/DATA-LICENSE.md
"""

import re
import sqlite3
from datetime import date, timedelta
from pathlib import Path

import requests

from .job_tags import language_tags

SOURCE = "FVjobs"
DATA_URL = "https://jobs.typetheoryforall.com/jobs.json"
USER_AGENT = "job-list-reader/1.0"

DB_PATH = Path("data/agent.db")

# FVjobs keeps an entry until somebody reports it, so ignore the neglected ones.
MAX_CHECK_AGE = timedelta(days=30)
MAX_POST_AGE = timedelta(days=2 * 365)
# Its notes give closing dates in one form: "Apply by 2027-01-14."
DEADLINE = re.compile(
    r"\b(?:apply by|deadline|(?:applications|posting) closes?) (20\d\d-\d\d-\d\d)\b", re.IGNORECASE
)


def url_key(url):
    """Return the same key for different links to one job.

    Employers use several addresses for a job, such as /fr/ and /en/ pages, but
    the last part is usually its number. Without a number, compare the whole link.
    """
    path = url.lower().split("?")[0].split("#")[0].rstrip("/")
    last = path.rsplit("/", 1)[-1]
    return last if len(last) >= 7 and re.search(r"\d", last) else url.lower().rstrip("/")


def fetch_entries():
    response = requests.get(DATA_URL, headers={"User-Agent": USER_AGENT}, timeout=30)
    response.raise_for_status()
    return response.json()["jobs"]


def find_deadline(notes):
    """Return the closing date the notes state, or None."""
    match = DEADLINE.search(notes or "")
    try:
        return date.fromisoformat(match[1]).isoformat() if match else None
    except ValueError:
        return None


def is_fresh(entry, today):
    """Keep roles that somebody has checked recently."""
    posted = entry.get("posted")
    return (
        entry["url"].startswith("https://")
        and today - date.fromisoformat(entry["last_verified"]) <= MAX_CHECK_AGE
        and (not posted or today - date.fromisoformat(posted) <= MAX_POST_AGE)
    )


def parse_entry(entry):
    """Convert one entry to the columns stored in SQLite."""
    return {
        "url": entry["url"],
        "title": " ".join(entry["role"].split()),
        "company": entry["company"],
        "source": SOURCE,
        "location": entry["location"],
        "remote": entry["remote"],
        "posted_date": entry.get("posted"),
        "deadline": find_deadline(entry.get("notes")),
        "description": "\n\n".join(filter(None, (
            entry.get("notes"),
            f"Tools and topics: {', '.join(entry['stack'])}.",
            "Summary by FVjobs. Read the original listing for the full description.",
        ))),
    }


def collect_jobs(today):
    entries = fetch_entries()
    if not entries:
        raise RuntimeError("the FVjobs file has no jobs")
    jobs = [parse_entry(entry) for entry in entries if is_fresh(entry, today)]
    for job, tags in zip(jobs, language_tags(jobs)):
        job["is_relevant"] = bool(tags)
    return jobs


def save_jobs(jobs):
    """Insert new roles and refresh known ones. A role from another source is left alone."""
    con = sqlite3.connect(DB_PATH)
    # Also refresh roles the current rules would not add, or they would look closed.
    con.executemany(
        """
        UPDATE seen_items
        SET deadline = :deadline, description = :description, last_seen = CURRENT_TIMESTAMP
        WHERE canonical_url = :url AND source = 'FVjobs'
        """,
        jobs,
    )
    jobs = [job for job in jobs if job["is_relevant"]]
    known = {
        url_key(url) for (url,) in con.execute(
            "SELECT canonical_url FROM seen_items WHERE source != ?", (SOURCE,)
        )
    }
    new_to_us = [job for job in jobs if url_key(job["url"]) not in known]
    con.executemany(
        """
        INSERT INTO seen_items (
            canonical_url, title, company, location, remote, posted_date, deadline, source,
            description
        )
        VALUES (:url, :title, :company, :location, :remote, :posted_date, :deadline, 'FVjobs',
            :description)
        ON CONFLICT(canonical_url) DO NOTHING
        """,
        new_to_us,
    )
    con.commit()
    con.close()
    print(f"FVjobs: {len(jobs)} relevant roles, {len(jobs) - len(new_to_us)} already listed elsewhere")


def main():
    save_jobs(collect_jobs(date.today()))


if __name__ == "__main__":
    main()
