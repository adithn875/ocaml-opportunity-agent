import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from ocaml_agent import agent_search_adapter


class AgentSearchAdapterTests(unittest.TestCase):
    def test_rss_feed_uses_feedparser_and_normalizes_job_posts(self):
        feedparser = SimpleNamespace(
            parse=lambda url: SimpleNamespace(
                entries=[
                    {
                        "title": "Hiring: OCaml Engineer",
                        "summary": "Remote compiler role",
                        "link": "https://example.com/jobs/ocaml",
                    },
                    {
                        "title": "Community update",
                        "summary": "No opportunity information",
                        "link": "https://example.com/news",
                    },
                ]
            )
        )

        with patch.dict(sys.modules, {"feedparser": feedparser}):
            results = agent_search_adapter.fetch_rss_feed(
                "https://example.com/feed.xml",
                "example",
            )

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["source"], "agent-search:example")
        self.assertEqual(results[0]["title"], "Hiring: OCaml Engineer")
        self.assertEqual(
            results[0]["canonical_url"],
            "https://example.com/jobs/ocaml",
        )
