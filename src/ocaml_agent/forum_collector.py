"""Collect job posts from Discourse forums, through their public JSON pages.

The forums' robots.txt files forbid the RSS feeds of categories, not these pages.
Every address is checked against robots.txt before it is read.
"""

import re
import sqlite3
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from html import unescape
from pathlib import Path

import requests
from protego import Protego

from .rescore import FEED_MAX_AGES, parse_date

USER_AGENT = "job-list-reader/1.0"
DELAY_SECONDS = 2
EXCERPT_LENGTH = 300

DB_PATH = Path("data/agent.db")


@dataclass(frozen=True)
class Forum:
    source: str
    url: str
    category: str
    # Whether the forum's terms let us read it with a program and show its posts.
    allowed: bool


FORUMS = (
    Forum("OCaml Discuss Jobs", "https://discuss.ocaml.org", "/c/community/jobs/14.json", True),
    # Checked 30 December 2026. Its terms forbid republishing content without written
    # permission: https://forum.elixirforum.com/tos
    Forum("Elixir Forum", "https://forum.elixirforum.com",
          "/c/jobs-member-profiles/elixir-jobs/16.json", False),
    # Checked 30 December 2026. "You may not automate access to the forum":
    # https://discourse.haskell.org/tos
    Forum("Haskell Discourse", "https://discourse.haskell.org", "/c/jobs/9.json", False),
)
# From these forums the website shows a short excerpt, never the full post.
EXCERPT_SOURCES = {"Elixir Forum", "Haskell Discourse"}

# People who offer their own work, not a job.
LOOKING_FOR_WORK = re.compile(
    r"^\W*(?:hire\b|available for hire\b|for hire\b)|\blooking for (?:work|an? (?:job|position|role))\b",
    re.IGNORECASE,
)
JOB_LINK = re.compile(
    r"/careers?\b|/jobs?(?:[/?#.]|$)|/positions?\b|/openings\b|/vacancies\b|/opportunities\b"
    r"|\b(?:jobs?|careers)=",
    re.IGNORECASE,
)
IMAGE = re.compile(r"\.(?:png|jpe?g|gif|svg|webp)(?:\?|$)", re.IGNORECASE)


class Reader:
    """Read one forum politely: only allowed addresses, with a pause before each."""

    def __init__(self, forum):
        self.forum = forum
        response = requests.get(
            f"{forum.url}/robots.txt", headers={"User-Agent": USER_AGENT}, timeout=30
        )
        response.raise_for_status()
        self.robots = Protego.parse(response.text)

    def read(self, path):
        url = self.forum.url + path
        if not self.robots.can_fetch(url, USER_AGENT):
            raise RuntimeError(f"robots.txt does not allow {url}")
        time.sleep(DELAY_SECONDS)
        response = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=30)
        response.raise_for_status()
        return response.json()


def excerpt(html):
    """Return the start of a post as plain text."""
    text = " ".join(unescape(re.sub(r"<[^>]+>", " ", html or "")).split())
    if len(text) <= EXCERPT_LENGTH:
        return text
    return text[:EXCERPT_LENGTH].rsplit(" ", 1)[0] + "…"


def extract_job_url(html, forum_url):
    """Return the first link in a post that looks like a job page, or None."""
    host = forum_url.removeprefix("https://")
    for url in re.findall(r"https?://[^\"\s<>]+", html or ""):
        url = unescape(url).strip().rstrip(".,;:!?)]}")
        if host not in url.lower() and not IMAGE.search(url) and JOB_LINK.search(url):
            return url
    return None


def is_open_job(topic):
    return not (
        topic.get("pinned")
        or topic.get("pinned_globally")
        or topic.get("closed")
        or topic.get("archived")
        or LOOKING_FOR_WORK.search(topic["title"])
    )


def collect_jobs(forum, known_topics, now):
    """Return (new jobs, numbers of listed topics that are already stored)."""
    reader = Reader(forum)
    jobs, seen = [], []
    for topic in reader.read(forum.category)["topic_list"]["topics"]:
        if topic["id"] in known_topics:
            seen.append(topic["id"])
            continue
        age = now - parse_date(topic["created_at"])
        if not is_open_job(topic) or age > FEED_MAX_AGES[forum.source]:
            continue
        topic_url = f"{forum.url}/t/{topic['slug']}/{topic['id']}"
        post = reader.read(f"/t/{topic['id']}.json")["post_stream"]["posts"][0]["cooked"]
        jobs.append({
            "url": extract_job_url(post, forum.url) or topic_url,
            "topic_url": topic_url,
            "title": " ".join(unescape(topic["title"]).split()),
            "posted_date": topic["created_at"][:10],
            "source": forum.source,
            # The link names the topic, so that it is read only once.
            "description": f'{post}\n<p><a href="{topic_url}">Read full topic</a></p>',
        })
    return jobs, seen


def stored_topics(connection, forum):
    """Return {topic number: row ID} for every topic that is already stored."""
    link = re.compile(re.escape(forum.url) + r"/t/(?:[^/\"\s<>]+/)?(\d+)")
    topics = {}
    for row_id, url, description in connection.execute(
        "SELECT id, canonical_url, description FROM seen_items WHERE source = ?", (forum.source,)
    ):
        # A post can link to other topics, but its own link comes last.
        found = link.findall(url) or link.findall(description or "")[-1:]
        topics.update((int(number), row_id) for number in found)
    return topics


def main(forum):
    connection = sqlite3.connect(DB_PATH)
    try:
        topics = stored_topics(connection, forum)
        jobs, seen = collect_jobs(forum, topics, datetime.now(timezone.utc))
        # A job that is posted again often links to the same page as last time.
        earlier = {
            url for (url,) in connection.execute(
                "SELECT canonical_url FROM seen_items WHERE source = ?", (forum.source,)
            )
        }
        for job in jobs:
            if job["url"] in earlier:
                job["url"] = job["topic_url"]
        connection.executemany(
            "UPDATE seen_items SET last_seen = CURRENT_TIMESTAMP WHERE id = ?",
            [(topics[number],) for number in seen],
        )
        connection.executemany(
            """
            INSERT INTO seen_items (canonical_url, title, posted_date, source, description)
            VALUES (:url, :title, :posted_date, :source, :description)
            ON CONFLICT(canonical_url) DO UPDATE SET last_seen = CURRENT_TIMESTAMP
            """,
            jobs,
        )
        connection.commit()
    finally:
        connection.close()
    print(f"{forum.source}: {len(jobs)} new posts, {len(seen)} already stored")
