import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import Mock, patch

from ocaml_agent import db, forum_collector, supabase_sync

OCAML, ELIXIR, _ = forum_collector.FORUMS
NOW = datetime(2026, 12, 30, tzinfo=timezone.utc)
ROBOTS = "User-agent: *\nDisallow: /c/*.rss\nDisallow: /t/*/*.rss\n"


def topic(number, title, **changes):
    return {
        "id": number, "slug": f"job-{number}", "title": title,
        "created_at": "2026-12-01T10:00:00.000Z", **changes,
    }


class ForumTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "agent.db"
        self.connection = db.connect(self.path)
        self.addCleanup(self.connection.close)

    def run_main(self, topics, posts, forum=OCAML, robots=ROBOTS):
        """Run the collector and return the addresses that it read."""
        opened = []

        def get(url, **_):
            path = url.removeprefix(forum.url)
            opened.append(path)
            if path == "/robots.txt":
                return Mock(text=robots)
            if path == forum.category:
                return Mock(json=lambda: {"topic_list": {"topics": topics}})
            return Mock(json=lambda: {"post_stream": {"posts": [{"cooked": posts[path]}]}})

        with (
            patch.object(forum_collector, "DB_PATH", self.path),
            patch.object(forum_collector.requests, "get", get),
            patch.object(forum_collector.time, "sleep") as sleep,
            patch.object(forum_collector, "datetime", Mock(now=lambda _: NOW)),
        ):
            forum_collector.main(forum)
        self.assertEqual(sleep.call_count, len(opened) - 1)
        return opened

    def rows(self, columns="canonical_url, title, posted_date, source"):
        return self.connection.execute(f"SELECT {columns} FROM seen_items ORDER BY id").fetchall()

    def test_new_posts_are_stored_and_read_only_once(self):
        topics = [topic(1, "OCaml &amp; more"), topic(2, "OCaml role")]
        posts = {
            "/t/1.json": '<p><a href="https://example.org/careers/1">Apply</a></p>',
            "/t/2.json": "<p>Write to us.</p>",
        }
        self.run_main(topics, posts)
        self.assertEqual(self.rows(), [
            ("https://example.org/careers/1", "OCaml & more", "2026-12-01", "OCaml Discuss Jobs"),
            ("https://discuss.ocaml.org/t/job-2/2", "OCaml role", "2026-12-01", "OCaml Discuss Jobs"),
        ])
        self.assertEqual(self.run_main(topics, posts), ["/robots.txt", OCAML.category])
        self.assertEqual(len(self.rows()), 2)

    def test_posts_stored_by_the_old_feed_collector_are_recognised(self):
        self.connection.executemany(
            "INSERT INTO seen_items (canonical_url, title, source, description) VALUES (?, ?, ?, ?)",
            [
                ("https://discuss.ocaml.org/t/old-slug/1", "One", "OCaml Discuss Jobs", None),
                (
                    "https://example.org/jobs/2", "Two", "OCaml Discuss Jobs",
                    '<a href="https://discuss.ocaml.org/t/other/3">See also</a>'
                    '<p><a href="https://discuss.ocaml.org/t/job-2/2">Read full topic</a></p>',
                ),
            ],
        )
        self.connection.commit()
        opened = self.run_main(
            [topic(1, "One"), topic(2, "Two"), topic(3, "Three")], {"/t/3.json": "OCaml"}
        )
        self.assertEqual(opened, ["/robots.txt", OCAML.category, "/t/3.json"])
        self.assertEqual([title for (title,) in self.rows("title")], ["One", "Two", "Three"])

    def test_a_new_post_does_not_replace_an_older_one_with_the_same_link(self):
        link = '<a href="https://example.org/careers/">Careers</a>'
        self.run_main([topic(1, "First")], {"/t/1.json": link})
        self.run_main([topic(1, "First"), topic(2, "Second")], {"/t/2.json": link})
        self.assertEqual(self.rows("canonical_url, title"), [
            ("https://example.org/careers/", "First"),
            ("https://discuss.ocaml.org/t/job-2/2", "Second"),
        ])

    def test_posts_that_are_not_open_jobs_are_not_read(self):
        opened = self.run_main([
            topic(1, "About the Jobs category", pinned=True),
            topic(2, "Closed role", closed=True),
            topic(3, "Hire Senior Elixir Developer"),
            topic(4, "[Available for hire] Haskell developer"),
            topic(5, "Haskell developer looking for a job"),
            topic(6, "Old role", created_at="2026-05-01T10:00:00.000Z"),
        ], {})
        self.assertEqual(opened, ["/robots.txt", OCAML.category])
        for title in ("We hire Elixir developers", "Hiring: Haskell", "Looking for an OCaml developer"):
            self.assertTrue(forum_collector.is_open_job(topic(9, title)), title)

    def test_an_address_that_robots_txt_forbids_is_not_read(self):
        with self.assertRaisesRegex(RuntimeError, "robots.txt does not allow"):
            self.run_main([], {}, robots="User-agent: *\nDisallow: /c/*.json\n")

    def test_forums_whose_terms_forbid_it_are_switched_off(self):
        self.assertEqual([f.source for f in forum_collector.FORUMS if f.allowed], ["OCaml Discuss Jobs"])

    def test_only_an_excerpt_of_a_new_forum_post_is_published(self):
        post = f"<p>We write Elixir. {'Long text. ' * 100}</p>"
        self.run_main([topic(1, "Elixir role")], {"/t/1.json": post}, forum=ELIXIR)
        (job,) = supabase_sync.load_jobs(self.path)
        self.assertEqual(job["tags"], ["Elixir/Erlang"])
        self.assertLessEqual(len(job["description"]), 301)
        self.assertTrue(job["description"].startswith("We write Elixir. Long text."))


if __name__ == "__main__":
    unittest.main()
