"""Events on the FP Launchpad updates page, from collection to alerts."""

import sqlite3
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from scrapling.parser import Selector

from ocaml_agent import fp_launchpad_collector as collector
from ocaml_agent.candidates import decide
from ocaml_agent.notify import build_message
from ocaml_agent.rescore import is_current
from ocaml_agent.user_alerts import is_listed

# The first two items are copied from https://fplaunchpad.org/updates/.
PAGE = """
<ul>
<li class="update-item" data-type="event" data-start="2027-01-25" data-end="2027-01-26">
  <div class="update-date">25-26 January 2027</div>
  <div>
    <span class="theme-tag">Event</span>
    <h3 class="update-title"><a href="https://fun-ocaml.com/">FUN OCaml 2027</a></h3>
    <p class="update-meta">MLR Convention Centre, Bengaluru</p><p class="update-summary">FP Launchpad hosts the first FUN OCaml in India: a day of talks and a keynote, followed by a day of workshops and collaborative hacking.
</p>
  </div>
</li>
<li class="update-item" data-type="event" data-start="2026-09-25" data-end="2026-09-25">
  <div class="update-date">25 September 2026</div>
  <div>
    <h3 class="update-title"><a href="https://fplaunchpad.org/indiafoss-2026-ocaml-workshop/">Workshop: Fun and Profit with OCaml</a></h3>
    <p class="update-meta">IndiaFOSS 2026 pre-conference workshops, Bengaluru</p><p class="update-summary">Hands-on <em>OCaml workshop</em> by Alina Banerjee.</p>
    <div class="update-links"><a href="https://fossunited.org/c/indiafoss" target="_blank">Description</a></div>
  </div>
</li>
<li class="update-item" data-type="news" data-start="2026-09-24" data-end="2026-09-24">
  <h3 class="update-title"><a href="/2026/09/24/fellowship.html">Applications Open: Fellowship</a></h3>
</li>
<li class="update-item" data-type="news" data-start="2026-09-24" data-end="2026-09-24">
  <h3 class="update-title"><a href="https://example.org/apply">Applications Open: Elsewhere</a></h3>
</li>
<li class="update-item" data-type="talk" data-start="2027-02-01" data-end="2027-02-01">
  <h3 class="update-title"><a href="https://example.org/talk">A talk elsewhere</a></h3>
</li>
</ul>
"""


def collect():
    page = Selector(PAGE, url=collector.UPDATES_URL)
    with patch.object(collector, "fetch_updates", return_value=page):
        return collector.collect_opportunities()


class CollectEventsTests(unittest.TestCase):
    def test_external_links_are_kept_for_events_only(self):
        self.assertEqual([item["url"] for item in collect()], [
            "https://fun-ocaml.com/",
            "https://fplaunchpad.org/indiafoss-2026-ocaml-workshop/",
            "https://fplaunchpad.org/2026/09/24/fellowship.html",
        ])

    def test_description_location_and_dates_are_read(self):
        fun, workshop, news = collect()
        self.assertTrue(fun["description"].startswith("FP Launchpad hosts the first FUN OCaml in India"))
        self.assertTrue(fun["description"].endswith("collaborative hacking."))
        self.assertEqual(fun["location"], "MLR Convention Centre, Bengaluru")
        self.assertEqual((fun["posted_date"], fun["deadline"]), ("2027-01-25", "2027-01-26"))
        self.assertEqual(workshop["description"], "Hands-on OCaml workshop by Alina Banerjee.")
        self.assertEqual((news["posted_date"], news["deadline"]), ("2026-09-24", None))


class SaveEventsTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "agent.db"
        patcher = patch.object(collector, "DB_PATH", path)
        patcher.start()
        self.addCleanup(patcher.stop)
        collector.save_opportunities([])
        self.connection = sqlite3.connect(path)
        self.addCleanup(self.connection.close)

    def test_a_stored_event_gets_its_dates_and_place(self):
        workshop = collect()[1]
        self.connection.execute(
            "INSERT INTO seen_items (canonical_url, title, type, source, description, llm_score)"
            " VALUES (?, ?, 'event', 'FP Launchpad', '', 42)",
            (workshop["url"], workshop["title"]),
        )
        self.connection.commit()
        collector.save_opportunities([workshop])
        self.assertEqual(
            self.connection.execute(
                "SELECT posted_date, deadline, location, description, llm_score FROM seen_items"
            ).fetchall(),
            [(
                "2026-09-25", "2026-09-25", "IndiaFOSS 2026 pre-conference workshops, Bengaluru",
                "Hands-on OCaml workshop by Alina Banerjee.", 42,
            )],
        )

    def test_a_finished_event_is_not_added(self):
        event = collect()[0]
        today = datetime.now(UTC).date()
        yesterday = (today - timedelta(days=1)).isoformat()
        collector.save_opportunities([
            {**event, "url": "https://example.org/over", "deadline": yesterday},
            {**event, "url": "https://example.org/today", "deadline": today.isoformat()},
        ])
        self.assertEqual(
            self.connection.execute("SELECT canonical_url FROM seen_items").fetchall(),
            [("https://example.org/today",)],
        )


class ListEventsTests(unittest.TestCase):
    EVENT = {
        "title": "FUN OCaml 2027", "source": "FP Launchpad", "employment_type": "event",
        "posted_date": "2027-01-25", "deadline": "2027-01-26", "description": "Talks.",
        "llm_score": 10, "final_score": 28,
    }

    def test_fun_ocaml_passes_the_ocaml_filter(self):
        decision = decide({**collect()[0], "score": 0})
        self.assertTrue(decision.accepted)
        self.assertIn("OCaml", decision.languages)

    def test_a_low_relevance_score_does_not_hide_a_language_event(self):
        before = datetime(2027, 1, 1, tzinfo=UTC)
        self.assertTrue(is_listed(self.EVENT, before))
        self.assertTrue(is_listed({**self.EVENT, "title": "Haskell Symposium"}, before))
        self.assertFalse(is_listed({**self.EVENT, "title": "Hackathon"}, before))
        self.assertFalse(is_listed({**self.EVENT, "employment_type": None}, before))

    def test_an_event_is_over_the_day_after_it_ends(self):
        last_day = datetime(2027, 1, 26, 23, 59, tzinfo=UTC)
        row = {**self.EVENT, "type": "event", "last_seen": "2027-01-26 20:00:00"}
        self.assertTrue(is_listed(self.EVENT, last_day))
        self.assertTrue(is_current(row, last_day))
        self.assertFalse(is_listed(self.EVENT, last_day + timedelta(minutes=1)))
        self.assertFalse(is_current(row, last_day + timedelta(minutes=1)))

    def test_a_job_is_over_the_day_after_its_deadline(self):
        last_day = datetime(2027, 1, 26, 23, 59, tzinfo=UTC)
        job = {**self.EVENT, "employment_type": None, "llm_score": 80, "tags": ["OCaml"]}
        row = {**job, "type": None, "last_seen": "2027-01-26 20:00:00"}
        self.assertTrue(is_listed(job, last_day))
        self.assertTrue(is_current(row, last_day))
        self.assertFalse(is_listed(job, last_day + timedelta(minutes=1)))
        self.assertFalse(is_current(row, last_day + timedelta(minutes=1)))

    def test_the_digest_shows_event_dates(self):
        row = ("FUN OCaml 2027", None, None, 30, 80, 77, "Talks.", "https://fun-ocaml.com/")
        event = build_message([(*row, "2027-01-25", "2027-01-26", "event")], [])
        self.assertIn("Event: 2027-01-25 to 2027-01-26", event)
        self.assertNotIn("Posted:", event)
        self.assertIn("Posted: 2027-01-25", build_message([(*row, "2027-01-25", None, None)], []))


if __name__ == "__main__":
    unittest.main()
