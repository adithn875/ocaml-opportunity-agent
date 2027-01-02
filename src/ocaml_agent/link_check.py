"""Check whether the pages behind older job listings still exist.

A page that is gone twice, at least a day apart, marks its job as closed. A page
that loads proves only that the page is online, not that the job is open.
"""
import argparse
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import requests

from . import db

USER_AGENT = "job-link-check/1.0"
TIMEOUT_SECONDS = 15
DELAY_SECONDS = 3
MAX_HOSTS_AT_ONCE = 8
CONFIRM_AFTER = timedelta(days=1)
TIME_FORMAT = "%Y-%m-%d %H:%M:%S"

# Threads here stay online for years, whether or not the job is still open.
FORUM_HOSTS = {
    "discuss.ocaml.org", "forum.elixirforum.com", "discourse.haskell.org",
    "news.ycombinator.com", "lists.seas.upenn.edu",
}

# Inria answers "200 OK" for a removed offer.
REMOVED_PHRASES = (
    "the page that you want to access cannot be found",
    "la page que vous cherchez à atteindre ne peut pas être trouvée",
)


def select_jobs(connection):
    """Return (id, url) of scored jobs that no collector has just confirmed.

    FVjobs keeps an entry until somebody reports it, so being listed there proves nothing.
    """
    rows = connection.execute(
        """
        SELECT id, canonical_url FROM seen_items
        WHERE final_score IS NOT NULL
          AND source NOT LIKE 'agent-search:%'
          AND (source IN ('OCaml Discuss Jobs', 'OCaml.org jobs', 'FVjobs')
               OR last_seen < datetime('now', '-2 days'))
        ORDER BY id
        """
    ).fetchall()
    return [(job_id, url) for job_id, url in rows if urlsplit(url).netloc not in FORUM_HOSTS]


def is_parent_page(url, final_url):
    """Tell whether a job page redirected to the job list above it."""
    page = urlsplit(url).path.rstrip("/")
    final = urlsplit(final_url).path.rstrip("/")
    return page != final and page.startswith(f"{final}/")


def classify(url, response):
    """Return "ok", "gone", or "unknown" when the answer proves nothing."""
    if response.status_code in (404, 410):
        return "gone"
    if response.status_code != 200:
        return "unknown"
    if is_parent_page(url, response.url):
        return "gone"
    text = response.text.lower() if "html" in response.headers.get("Content-Type", "") else ""
    return "gone" if any(phrase in text for phrase in REMOVED_PHRASES) else "ok"


def fetch(url):
    return requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=TIMEOUT_SECONDS)


def load_robots(url):
    """Return the site's robots rules, or None when they cannot be read."""
    parts = urlsplit(url)
    response = fetch(f"{parts.scheme}://{parts.netloc}/robots.txt")
    if response.status_code >= 500:
        return None
    robots = RobotFileParser()
    robots.parse(response.text.splitlines() if response.status_code == 200 else [])
    return robots


def check_host(jobs):
    """Check one site's pages, one at a time with a pause before each."""
    try:
        robots = load_robots(jobs[0][1])
    except requests.RequestException:
        robots = None

    results = []
    for job_id, url in jobs:
        status = "unknown"
        if robots and robots.can_fetch(USER_AGENT, url):
            time.sleep(DELAY_SECONDS)
            try:
                status = classify(url, fetch(url))
            except requests.RequestException:
                pass
        results.append((job_id, url, status))
    return results


def check_jobs(jobs):
    hosts = {}
    for job in jobs:
        hosts.setdefault(urlsplit(job[1]).netloc, []).append(job)
    with ThreadPoolExecutor(MAX_HOSTS_AT_ONCE) as pool:
        return [result for group in pool.map(check_host, hosts.values()) for result in group]


def save_result(connection, job_id, status, now):
    """Store one result. An "unknown" result changes nothing."""
    time_text = now.strftime(TIME_FORMAT)
    if status == "ok":
        connection.execute(
            "UPDATE seen_items SET link_ok_at = ?, gone_since = NULL, closed_at = NULL WHERE id = ?",
            (time_text, job_id),
        )
    elif status == "gone":
        connection.execute(
            """
            UPDATE seen_items
            SET closed_at = CASE WHEN gone_since <= ? THEN COALESCE(closed_at, ?) ELSE closed_at END,
                gone_since = COALESCE(gone_since, ?)
            WHERE id = ?
            """,
            ((now - CONFIRM_AFTER).strftime(TIME_FORMAT), time_text, time_text, job_id),
        )


def main():
    parser = argparse.ArgumentParser(description="Check whether older job pages still exist.")
    parser.add_argument("--db", type=Path, default=db.DB_PATH)
    args = parser.parse_args()

    connection = db.connect(args.db)
    results = check_jobs(select_jobs(connection))
    now = datetime.now(timezone.utc)
    for job_id, url, status in results:
        save_result(connection, job_id, status, now)
        print(f"{status:<8}{job_id}: {url}")
    connection.commit()

    counts = {name: sum(status == name for _, _, status in results) for name in ("ok", "gone", "unknown")}
    closed = connection.execute("SELECT COUNT(*) FROM seen_items WHERE closed_at IS NOT NULL").fetchone()[0]
    connection.close()
    print(f"Online: {counts['ok']}. Gone: {counts['gone']}. Unknown: {counts['unknown']}. Closed jobs: {closed}.")


if __name__ == "__main__":
    main()
