import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import requests

from ocaml_agent import db, hnhiring_collector


THREADS = [
    {"objectID": "501", "title": "Ask HN: Who wants to be hired? (December 2026)"},
    {"objectID": "500", "title": "Ask HN: Who is hiring? (December 2026)"},
    {"objectID": "400", "title": "Ask HN: Who is hiring? (November 2026)"},
]


def comment(comment_id, text, parent_id=500):
    return {
        "objectID": str(comment_id),
        "parent_id": parent_id,
        "created_at": "2026-12-02T06:44:35Z",
        "comment_text": text,
    }


JOB = comment(
    1,
    "Example &amp; Co | Compiler  Engineer | <i>Remote</i>"
    "<p>We write OCaml.<p><a href=\"https:&#x2F;&#x2F;example.com\">Apply</a>",
)


def response(hits):
    return Mock(json=Mock(return_value={"hits": hits}))


class HackerNewsCollectorTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.database_path = Path(directory.name) / "agent.db"
        db.connect(self.database_path).close()

    def collect(self, threads, comments=None):
        """Give the first search the comments, and the other searches nothing new."""
        def get(url, params, **_):
            if "query" not in params or comments is None or url != hnhiring_collector.COMMENTS_URL:
                return threads
            return comments

        with (
            patch.object(hnhiring_collector, "DB_PATH", self.database_path),
            patch.object(hnhiring_collector.requests, "get", side_effect=get) as self.get,
        ):
            hnhiring_collector.main()

    def rows(self):
        connection = db.connect(self.database_path)
        connection.row_factory = db.sqlite3.Row
        rows = [dict(row) for row in connection.execute("SELECT * FROM seen_items")]
        connection.close()
        return rows

    def test_job_is_stored_as_plain_text(self):
        self.collect(response(THREADS), response([JOB]))

        (row,) = self.rows()
        self.assertEqual(row["canonical_url"], "https://news.ycombinator.com/item?id=1")
        self.assertEqual(row["source"], "HN Who's Hiring")
        self.assertEqual(row["company"], "Example & Co")
        self.assertEqual(row["title"], "Example & Co | Compiler Engineer | Remote")
        self.assertEqual(row["posted_date"], "2026-12-02T06:44:35Z")
        self.assertTrue(row["description"].endswith("\nWe write OCaml.\nApply"))
        self.assertIn("comment,story_500", self.get.call_args.kwargs["params"].values())

    def test_every_language_is_searched_and_a_post_is_stored_once(self):
        self.collect(response(THREADS), response([
            comment(5, "A | Engineer<p>We write Rust and Haskell."),
            comment(6, "B | Engineer<p>Python, Java, Go or Scala."),
        ]))
        queries = [call.kwargs["params"].get("query") for call in self.get.call_args_list]
        for query in ("ocaml", "haskell", "rust", "scala", "elixir", "F#", "lean", "rocq"):
            self.assertIn(query, queries)
        self.assertEqual([row["company"] for row in self.rows()], ["A"])

    def test_replies_and_partial_words_are_ignored(self):
        self.collect(
            response(THREADS),
            response(
                [
                    comment(2, "Do you use OCaml?", parent_id=1),
                    comment(3, "Shop | Seller | We sell ocamlets"),
                ]
            ),
        )

        self.assertEqual(self.rows(), [])

    def test_long_first_line_without_a_company(self):
        self.collect(response(THREADS), response([comment(4, "OCaml " * 100)]))

        (row,) = self.rows()
        self.assertLessEqual(len(row["title"]), 150)
        self.assertIsNone(row["company"])

    def test_repeat_sighting_refreshes_only_last_seen(self):
        self.collect(response(THREADS), response([JOB]))
        connection = db.connect(self.database_path)
        connection.execute("UPDATE seen_items SET last_seen = '2026-12-02', score = 30")
        connection.commit()
        connection.close()
        (before,) = self.rows()

        edited = {**JOB, "comment_text": "Changed | OCaml"}
        self.collect(response(THREADS), response([edited]))

        (after,) = self.rows()
        self.assertGreater(after.pop("last_seen"), before.pop("last_seen"))
        self.assertEqual(after, before)

    def test_a_slow_search_is_tried_again_but_not_forever(self):
        answer = Mock(json=Mock(return_value={"hits": ["post"]}))
        with (
            patch.object(hnhiring_collector.time, "sleep"),
            patch.object(hnhiring_collector.requests, "get") as get,
        ):
            get.side_effect = [requests.ReadTimeout(), answer]
            self.assertEqual(hnhiring_collector.fetch_hits("https://example.test"), ["post"])

            get.reset_mock()
            get.side_effect = requests.ReadTimeout()
            with self.assertRaises(requests.ReadTimeout):
                hnhiring_collector.fetch_hits("https://example.test")
            self.assertEqual(get.call_count, hnhiring_collector.ATTEMPTS)

    def test_failures_raise(self):
        failed = Mock(raise_for_status=Mock(side_effect=requests.HTTPError("503")))
        with self.assertRaises(requests.HTTPError):
            self.collect(failed)
        with self.assertRaisesRegex(RuntimeError, "no 'Ask HN"):
            self.collect(response(THREADS[:1]))


if __name__ == "__main__":
    unittest.main()
