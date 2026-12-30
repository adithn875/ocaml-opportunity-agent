"""Collect relevant roles from the official job feeds of chosen employers.

Greenhouse, Ashby and Lever publish these feeds for reading, and they need no key.
To follow another employer, add its board to BOARDS.
"""

import sqlite3
from datetime import datetime, timezone
from html import unescape
from pathlib import Path

import requests

from .job_tags import find_languages

USER_AGENT = "job-list-reader/1.0"
FEED_URLS = {
    "ashby": "https://api.ashbyhq.com/posting-api/job-board/{}",
    "greenhouse": "https://boards-api.greenhouse.io/v1/boards/{}/jobs?content=true",
    "lever": "https://api.lever.co/v0/postings/{}?mode=json",
}
# These employers have hired for a functional language, or build proof tools.
BOARDS = (
    ("Harmonic", "ashby", "harmonic"),
    ("Axiom Math", "ashby", "axiommath"),
    ("Semgrep", "ashby", "semgrep"),
    ("Trilitech", "ashby", "trilitech"),
    ("Tweag", "greenhouse", "tweag"),
    ("Ahrefs", "greenhouse", "ahrefsjobs"),
    ("Kronus", "ashby", "kronus"),
    ("Obsidian Systems", "ashby", "obsidiansystems"),
    ("Mercury", "greenhouse", "mercury"),
    ("Supabase", "ashby", "supabase"),
    ("Artificial", "ashby", "artificial"),
    ("Nubank", "ashby", "nubank"),
    ("MatX", "ashby", "matx"),
    ("Kpler", "lever", "kpler"),
    ("Tubi", "greenhouse", "tubitv"),
    ("Metabase", "lever", "metabase"),
    ("PagerDuty", "greenhouse", "pagerduty"),
    ("Ledger", "ashby", "ledger"),
    ("Latacora", "ashby", "latacora"),
    ("Griffin", "ashby", "griffin"),
    ("Co–Star", "greenhouse", "costar"),
    ("SmartRent", "greenhouse", "smartrent"),
    ("Mux", "ashby", "mux"),
    ("Duffel", "ashby", "duffel"),
)

DB_PATH = Path("data/agent.db")


def fetch_board(platform, slug):
    response = requests.get(
        FEED_URLS[platform].format(slug), headers={"User-Agent": USER_AGENT}, timeout=30
    )
    response.raise_for_status()
    return response.json() if platform == "lever" else response.json()["jobs"]


def parse_job(company, platform, job):
    """Convert one feed entry to the columns stored in SQLite."""
    if platform == "ashby":
        url, location = job["jobUrl"], job.get("location")
        posted, description = job.get("publishedAt"), job.get("descriptionPlain")
    elif platform == "lever":
        url, location = job["hostedUrl"], (job.get("categories") or {}).get("location")
        created = datetime.fromtimestamp(job["createdAt"] / 1000, timezone.utc)
        posted = created.isoformat()
        lists = [f"<p>{item['text']}</p>{item['content']}" for item in job.get("lists") or []]
        description = "\n".join([job.get("description") or "", *lists, job.get("additional") or ""])
        job = {**job, "title": job["text"]}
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


def collect_jobs():
    """Return every listed role. One failing board does not stop the others."""
    jobs = []
    failures = []
    for company, platform, slug in BOARDS:
        try:
            board = [
                parse_job(company, platform, entry)
                for entry in fetch_board(platform, slug)
                if entry.get("isListed", True)
            ]
        except (requests.RequestException, KeyError, ValueError) as error:
            print(f"::warning::{company} job feed failed ({type(error).__name__}).")
            failures.append(company)
            continue
        for job, found in zip(board, find_languages(board)):
            job["is_relevant"] = found["clear"]
        print(f"{company}: {sum(job['is_relevant'] for job in board)} relevant of {len(board)} roles")
        jobs += board
    if len(failures) == len(BOARDS):
        raise RuntimeError("every employer job feed failed")
    return jobs


def save_jobs(jobs):
    """Insert new relevant roles, and refresh every stored role that is still listed."""
    con = sqlite3.connect(DB_PATH)
    # Also refresh roles the current rules would not add, or they would look closed.
    con.executemany(
        "UPDATE seen_items SET description = :description, last_seen = CURRENT_TIMESTAMP"
        " WHERE canonical_url = :url",
        jobs,
    )
    con.executemany(
        """
        INSERT INTO seen_items (
            canonical_url, title, company, location, posted_date, source, description
        )
        VALUES (:url, :title, :company, :location, :posted_date, :company, :description)
        ON CONFLICT(canonical_url) DO NOTHING
        """,
        [job for job in jobs if job["is_relevant"]],
    )
    con.commit()
    con.close()


def main():
    save_jobs(collect_jobs())


if __name__ == "__main__":
    main()
