"""Collect job posts from the public archive of the TYPES/announce mailing list.

The list also carries calls for papers and event notices, so only posts whose
subject looks like a job are opened. Posts are read once and never changed.
"""

import re
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from html import unescape
from pathlib import Path

import requests

ARCHIVE_URL = "https://lists.seas.upenn.edu/pipermail/types-announce"
SOURCE = "TYPES/announce"
USER_AGENT = "job-list-reader/1.0"
MAX_AGE = timedelta(days=60)
DELAY_SECONDS = 1.5

DB_PATH = Path("data/agent.db")

JOB_SUBJECT = re.compile(
    r"\b(?:ph\.?\s?d\w*|post-?\s?doc\w*|(?:post-)?doctoral|positions?|openings?|intern(?:ship)?s?"
    r"|jobs?|hiring|engineers?|faculty|lecturers?|professors?|fellow(?:ship)?s?"
    r"|scholarships?|studentships?|tenure)\b",
    re.IGNORECASE,
)
OTHER_SUBJECT = re.compile(
    r"\bcall for\b|\bcf[pt]\b|\b(?:conference|workshop|school|symposium|seminar|dissertation|award)s?\b",
    re.IGNORECASE,
)


def fetch(url):
    """Return a page's text, or None if it does not exist."""
    response = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=30)
    if response.status_code == 404:
        return None
    response.raise_for_status()
    return response.content.decode("utf-8", errors="replace")


def plain_text(html):
    return unescape(re.sub(r"<[^>]+>", "", html)).strip()


def clean_subject(subject):
    text = " ".join(plain_text(subject).split())
    return re.sub(r"^(?:\[TYPES/announce\]\s*|(?:re|fwd?):\s*)+", "", text, flags=re.IGNORECASE)


def is_job_subject(subject):
    return bool(JOB_SUBJECT.search(subject)) and not OTHER_SUBJECT.search(subject)


def list_posts(index_html):
    """Return (number, subject) for every post in a year's index, newest first."""
    rows = re.findall(r'<LI><A HREF="(\d+)\.html">(.*?)</A>', index_html, re.IGNORECASE | re.DOTALL)
    return [(number, clean_subject(subject)) for number, subject in reversed(rows)]


def parse_post(page):
    """Return (date, description) from one archived post."""
    date = re.search(r"<I>\w{3} (\w{3} +\d+ [\d:]+) \w+ (\d{4})</I>", page)
    body = re.search(r"<!--beginarticle-->(.*?)<!--endarticle-->", page, re.DOTALL)
    if not date or not body:
        raise RuntimeError("the TYPES/announce page format has changed")
    posted = datetime.strptime(f"{date[1]} {date[2]}", "%b %d %H:%M:%S %Y")
    # The list wraps every link in a long redirect address.
    text = re.sub(r"https://urldefense\.com/v3/__(.*?)__;[^\s$]*\$", r"\1", plain_text(body[1]))
    text = text.split("-------------- next part --------------")[0].strip()
    return posted.replace(tzinfo=timezone.utc), text


def collect_jobs(known_urls, now=None):
    """Return job posts from the last 60 days that are not stored yet."""
    now = now or datetime.now(timezone.utc)
    jobs = []
    indexes = 0

    for year in (now.year, now.year - 1):
        index = fetch(f"{ARCHIVE_URL}/{year}/date.html")
        if index is None:
            continue
        indexes += 1
        for number, subject in list_posts(index):
            url = f"{ARCHIVE_URL}/{year}/{number}.html"
            if not is_job_subject(subject) or url in known_urls:
                continue
            time.sleep(DELAY_SECONDS)
            page = fetch(url)
            if page is None:
                continue
            posted, description = parse_post(page)
            if now - posted > MAX_AGE:
                return jobs
            jobs.append({
                "url": url,
                "title": subject,
                "posted_date": posted.date().isoformat(),
                "description": description,
            })

    if not indexes:
        raise RuntimeError("no TYPES/announce archive was found")
    return jobs


def main():
    con = sqlite3.connect(DB_PATH)
    known_urls = {
        url for (url,) in con.execute(
            "SELECT canonical_url FROM seen_items WHERE source = ?", (SOURCE,)
        )
    }
    jobs = collect_jobs(known_urls)
    con.executemany(
        """
        INSERT INTO seen_items (canonical_url, title, posted_date, source, description)
        VALUES (:url, :title, :posted_date, 'TYPES/announce', :description)
        ON CONFLICT(canonical_url) DO NOTHING
        """,
        jobs,
    )
    con.commit()
    con.close()
    for job in jobs:
        print(f"NEW {job['posted_date']}: {job['title']}")
    print(f"TYPES/announce job posts added: {len(jobs)}")


if __name__ == "__main__":
    main()
