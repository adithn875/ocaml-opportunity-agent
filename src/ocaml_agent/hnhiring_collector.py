"""Collect OCaml jobs from the latest Hacker News "Who is hiring?" thread.

Uses the public Algolia API for Hacker News. Older threads are never read.
"""

import re
import sqlite3
from html import unescape
from pathlib import Path

import requests


THREADS_URL = "https://hn.algolia.com/api/v1/search_by_date"
COMMENTS_URL = "https://hn.algolia.com/api/v1/search"
THREAD_TITLE = "Ask HN: Who is hiring?"
MAX_TITLE_LENGTH = 150

DB_PATH = Path("data/agent.db")


def fetch_hits(url, **params):
    """Return the search results for one Algolia query."""
    response = requests.get(url, params=params, timeout=30)
    response.raise_for_status()
    return response.json()["hits"]


def latest_thread_id():
    """Return the ID of the newest "Who is hiring?" thread."""
    # Results are newest first and include "Who wants to be hired?" threads.
    for story in fetch_hits(THREADS_URL, tags="story,author_whoishiring"):
        if story["title"].startswith(THREAD_TITLE):
            return story["objectID"]

    raise RuntimeError(f"no '{THREAD_TITLE}' thread found")


def plain_text(html):
    """Convert a comment to text. Hacker News escapes everything but its own tags."""
    text = re.sub(r"<p>", "\n", html)
    return unescape(re.sub(r"<[^>]+>", "", text)).strip()


def parse_comment(comment):
    """Convert one top-level comment to a job, or None if it is not about OCaml."""
    text = plain_text(comment["comment_text"])

    if not re.search(r"\bocaml\b", text, re.IGNORECASE):
        return None

    first_line = " ".join(text.split("\n", 1)[0].split())
    company, separator, _ = first_line.partition("|")

    return {
        "url": f"https://news.ycombinator.com/item?id={comment['objectID']}",
        "title": first_line[:MAX_TITLE_LENGTH].rstrip(),
        "company": company.strip() if separator else None,
        "posted_date": comment["created_at"],
        "description": text,
    }


def collect_jobs():
    """Return the OCaml jobs in the latest thread."""
    thread_id = latest_thread_id()
    comments = fetch_hits(
        COMMENTS_URL,
        query="ocaml",
        tags=f"comment,story_{thread_id}",
        typoTolerance="false",
        hitsPerPage=1000,
    )

    jobs = [
        job
        for comment in comments
        if str(comment["parent_id"]) == str(thread_id)
        and (job := parse_comment(comment))
    ]
    print(f"Thread {thread_id}: {len(jobs)} OCaml jobs in {len(comments)} matches")
    return jobs


def save_jobs(jobs):
    """Insert new jobs. A repeat sighting only refreshes last_seen."""
    con = sqlite3.connect(DB_PATH)
    con.executemany(
        """
        INSERT INTO seen_items (
            canonical_url, title, company, posted_date, source, description
        )
        VALUES (:url, :title, :company, :posted_date, 'HN Who''s Hiring', :description)
        ON CONFLICT(canonical_url) DO UPDATE SET last_seen = CURRENT_TIMESTAMP
        """,
        jobs,
    )
    con.commit()
    con.close()


def main():
    save_jobs(collect_jobs())


if __name__ == "__main__":
    main()
