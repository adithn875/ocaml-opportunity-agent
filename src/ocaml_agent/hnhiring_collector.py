"""Collect functional programming jobs from the latest Hacker News "Who is hiring?" thread.

Uses the public Algolia API for Hacker News. Older threads are never read.
"""

import re
import sqlite3
import time
from html import unescape
from pathlib import Path

import requests

from .job_tags import find_languages

THREADS_URL = "https://hn.algolia.com/api/v1/search_by_date"
COMMENTS_URL = "https://hn.algolia.com/api/v1/search"
THREAD_TITLE = "Ask HN: Who is hiring?"
MAX_TITLE_LENGTH = 150
ATTEMPTS = 3
RETRY_DELAY_SECONDS = 5
SEARCHES = (
    "ocaml", "haskell", "rust", "scala", "elixir", "erlang", "F#", "lean", "rocq", "coq",
    "agda", "idris", "purescript", "clojure", "functional programming",
)

DB_PATH = Path("data/agent.db")


def fetch_hits(url, **params):
    """Return the search results for one Algolia query."""
    # One slow answer among the many searches must not lose the whole source.
    for attempt in range(1, ATTEMPTS + 1):
        try:
            response = requests.get(url, params=params, timeout=30)
            break
        except (requests.Timeout, requests.ConnectionError):
            if attempt == ATTEMPTS:
                raise
            time.sleep(RETRY_DELAY_SECONDS)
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
    """Convert one top-level comment to a job."""
    text = plain_text(comment["comment_text"])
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
    """Return the posts that name a functional language, and whether they clearly use it."""
    thread_id = latest_thread_id()
    # One post can match several searches. Its ID keeps it once.
    comments = {
        comment["objectID"]: comment
        for query in SEARCHES
        for comment in fetch_hits(
            COMMENTS_URL,
            query=query,
            tags=f"comment,story_{thread_id}",
            typoTolerance="false",
            hitsPerPage=1000,
        )
        if str(comment["parent_id"]) == str(thread_id)
    }
    posts = [parse_comment(comment) for comment in comments.values()]
    for post, found in zip(posts, find_languages(posts)):
        post["is_relevant"] = found["clear"]
    relevant = sum(post["is_relevant"] for post in posts)
    print(f"Thread {thread_id}: {relevant} jobs in {len(posts)} matching posts")
    return posts


def save_jobs(jobs):
    """Insert new relevant jobs. A repeat sighting only refreshes last_seen."""
    con = sqlite3.connect(DB_PATH)
    # Also refresh jobs the current rules would not add, or they would look closed.
    con.executemany(
        "UPDATE seen_items SET last_seen = CURRENT_TIMESTAMP WHERE canonical_url = :url", jobs
    )
    con.executemany(
        """
        INSERT INTO seen_items (
            canonical_url, title, company, posted_date, source, description
        )
        VALUES (:url, :title, :company, :posted_date, 'HN Who''s Hiring', :description)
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
