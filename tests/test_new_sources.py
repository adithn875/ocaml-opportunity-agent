import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import requests

from ocaml_agent import db, employer_boards_collector, fvjobs_collector, suggestions, types_collector
from ocaml_agent.candidates import decide
from ocaml_agent.user_alerts import is_listed

NOW = datetime(2026, 12, 28, 12, tzinfo=timezone.utc)
INDEX = """
<LI><A HREF="012500.html">[TYPES/announce] Old PhD position
</A><A NAME="12500">&nbsp;</A>
<LI><A HREF="012830.html">[TYPES/announce] PhD position in type theory &amp; Rocq
</A><A NAME="12830">&nbsp;</A>
<LI><A HREF="012832.html">[TYPES/announce] TFP 2027: Second Call for Papers
</A><A NAME="12832">&nbsp;</A>
"""


def post(date, body="We use <A HREF=\"x\">https://urldefense.com/v3/__https://example.org/job__;!!abc!d-e$</A> &amp; OCaml."):
    return f"<I>{date}</I><!--beginarticle-->\n<PRE>{body}</PRE>\n<!--endarticle-->"


class TemporaryDatabase(unittest.TestCase):
    module = None

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "agent.db"
        self.connection = db.connect(path)
        self.addCleanup(self.connection.close)
        patcher = patch.object(self.module, "DB_PATH", path)
        patcher.start()
        self.addCleanup(patcher.stop)

    def rows(self, columns):
        return self.connection.execute(f"SELECT {columns} FROM seen_items ORDER BY id").fetchall()


class TypesAnnounceTests(TemporaryDatabase):
    module = types_collector

    def test_job_subjects(self):
        for subject in (
            "Undergraduate PL internship at Penn",
            "(Post-)doctoral positions at Chapman University",
            "Postdoc @ MIT : Formal Methods and Architecture",
            "Aarhus University is hiring",
        ):
            self.assertTrue(types_collector.is_job_subject(subject), subject)
        for subject in (
            "PLDI 2027 Call for Papers",
            "Summer school for PhD students",
            "Best PhD Dissertation Award",
            "New release of Agda",
        ):
            self.assertFalse(types_collector.is_job_subject(subject), subject)

    def test_recent_job_posts_are_stored_once(self):
        pages = {
            "2026/date.html": INDEX,
            "2026/012830.html": post("Tue Dec 22 13:09:57 EST 2026"),
            "2026/012500.html": post("Thu Jan  8 09:00:00 EST 2026"),
        }
        opened = []

        def fetch(url):
            opened.append(url.removeprefix(types_collector.ARCHIVE_URL + "/"))
            return pages.get(opened[-1])

        real_collect = types_collector.collect_jobs
        with (
            patch.object(types_collector, "fetch", fetch),
            patch.object(types_collector.time, "sleep"),
            patch.object(types_collector, "collect_jobs", lambda known: real_collect(known, NOW)),
        ):
            types_collector.main()
            self.assertNotIn("2026/012832.html", opened)
            opened.clear()
            types_collector.main()

        self.assertNotIn("2026/012830.html", opened)
        self.assertEqual(self.rows("title, posted_date, source, description"), [(
            "PhD position in type theory & Rocq", "2026-12-22", "TYPES/announce",
            "We use https://example.org/job & OCaml.",
        )])

    def test_a_changed_page_or_missing_archive_is_an_error(self):
        with self.assertRaises(RuntimeError):
            types_collector.parse_post("<html>new design</html>")
        with patch.object(types_collector, "fetch", return_value=None):
            with self.assertRaises(RuntimeError):
                types_collector.collect_jobs(set(), NOW)


class EmployerBoardTests(TemporaryDatabase):
    module = employer_boards_collector

    ASHBY = [
        {
            "title": "Formal Verification Engineer", "jobUrl": "https://example.org/1",
            "location": "London", "publishedAt": "2026-12-01T10:00:00Z",
            "descriptionPlain": "Prove things in Lean 4.", "isListed": True,
        },
        {"title": "Verification Engineer", "jobUrl": "https://example.org/6", "descriptionPlain": "Prove things."},
        {"title": "Data Engineer", "jobUrl": "https://example.org/7", "descriptionPlain": "Python, Java, Go or Scala."},
        {"title": "Account Manager", "jobUrl": "https://example.org/2", "descriptionPlain": "Sales."},
        {"title": "Engineer", "jobUrl": "https://example.org/3", "descriptionPlain": "OCaml", "isListed": False},
    ]
    GREENHOUSE = [{
        "title": "Engineer", "absolute_url": "https://example.org/4", "location": {"name": "Paris"},
        "first_published": "2026-12-02T10:00:00-05:00", "content": "&lt;p&gt;OCaml&lt;/p&gt;",
    }]

    LEVER = [{
        "text": "Backend Engineer", "hostedUrl": "https://example.org/8",
        "createdAt": 1796083200000, "categories": {"location": "Athens"},
        "description": "<p>About us</p>", "lists": [{"text": "Work", "content": "<li>Write Scala</li>"}],
    }]

    def test_only_relevant_listed_roles_are_saved(self):
        boards = (
            ("A", "ashby", "a"), ("B", "greenhouse", "b"), ("C", "ashby", "c"), ("D", "lever", "d"),
        )

        def fetch_board(platform, slug):
            if slug == "c":
                raise requests.ConnectionError
            return {"ashby": self.ASHBY, "greenhouse": self.GREENHOUSE, "lever": self.LEVER}[platform]

        with (
            patch.object(employer_boards_collector, "BOARDS", boards),
            patch.object(employer_boards_collector, "fetch_board", fetch_board),
        ):
            employer_boards_collector.main()
            employer_boards_collector.main()

        self.assertEqual(self.rows("title, company, location, posted_date, source, description"), [
            ("Formal Verification Engineer", "A", "London", "2026-12-01", "A", "Prove things in Lean 4."),
            ("Engineer", "B", "Paris", "2026-12-02", "B", "<p>OCaml</p>"),
            ("Backend Engineer", "D", "Athens", "2026-12-01", "D",
             "<p>About us</p>\n<p>Work</p><li>Write Scala</li>\n"),
        ])

    def test_an_open_role_stays_open_when_the_rule_no_longer_accepts_it(self):
        self.connection.execute(
            "INSERT INTO seen_items (canonical_url, title, source, last_seen)"
            " VALUES ('https://example.org/2', 'Account Manager', 'A', '2026-01-01')"
        )
        self.connection.commit()
        jobs = [{**employer_boards_collector.parse_job("A", "ashby", entry), "is_relevant": False}
                for entry in self.ASHBY]
        employer_boards_collector.save_jobs(jobs)
        ((title, last_seen),) = self.rows("title, last_seen")
        self.assertEqual(title, "Account Manager")
        self.assertGreater(last_seen, "2026-12-01")

    def test_failure_of_every_board_is_an_error(self):
        with patch.object(employer_boards_collector, "fetch_board", side_effect=requests.ConnectionError):
            with self.assertRaises(RuntimeError):
                employer_boards_collector.collect_jobs()


class FVjobsTests(TemporaryDatabase):
    module = fvjobs_collector

    ENTRY = {
        "company": "A", "role": "Proof Engineer", "url": "https://example.org/jobs/1234567",
        "location": "Paris", "remote": "hybrid", "stack": ["Lean", "Rocq"],
        "notes": "Proves a compiler correct.", "posted": "2026-12-01", "last_verified": "2026-12-27",
    }

    def collect(self, *changes):
        entries = [{**self.ENTRY, **change} for change in changes]
        with patch.object(fvjobs_collector, "fetch_entries", return_value=entries):
            fvjobs_collector.save_jobs(fvjobs_collector.collect_jobs(NOW.date()))

    def test_only_checked_roles_with_a_functional_language_are_saved(self):
        roles = (
            {},
            {"url": "https://example.org/2", "stack": ["Rust", "SMT"]},
            {"url": "https://example.org/6", "stack": ["Isabelle"], "notes": None},
            {"url": "https://example.org/3", "last_verified": "2026-11-02"},
            {"url": "https://example.org/4", "posted": "2022-07-30"},
            {"url": "javascript:alert(1)"},
            {"url": "https://example.org/5", "stack": ["SMT"], "notes": "Uses OCaml.", "posted": None},
        )
        self.collect(*roles)
        self.collect(*roles)
        self.assertEqual(self.rows("title, company, location, remote, posted_date, source, description"), [
            ("Proof Engineer", "A", "Paris", "hybrid", "2026-12-01", "FVjobs",
             "Proves a compiler correct.\n\nTools and topics: Lean, Rocq.\n\n"
             "Summary by FVjobs. Read the original listing for the full description."),
            ("Proof Engineer", "A", "Paris", "hybrid", None, "FVjobs",
             "Uses OCaml.\n\nTools and topics: SMT.\n\n"
             "Summary by FVjobs. Read the original listing for the full description."),
        ])

    def test_a_role_from_another_source_is_not_added_or_changed(self):
        self.connection.execute(
            "INSERT INTO seen_items (canonical_url, title, source) VALUES (?, 'Kept', 'A')",
            ("https://example.org/position/1234567/",),
        )
        self.connection.commit()
        self.collect({}, {"url": "https://example.org/position/1234567/"})
        self.assertEqual(self.rows("title, source"), [("Kept", "A")])

    def test_a_closing_date_is_read_from_the_notes_and_kept_up_to_date(self):
        for notes, deadline in (
            ("Supervisor A B; apply by 2027-01-01, start 2027-04-01.", "2027-01-01"),
            ("Two-year term. Deadline 2027-01-14.", "2027-01-14"),
            ("The New York posting closes 2026-12-31.", "2026-12-31"),
            ("PhD deadline is 2027-01-08; postdoc applications are rolling.", None),
            ("No deadline. Starts 2027-02-01.", None),
            ("Apply by 2027-02-30.", None),
        ):
            self.collect({"notes": notes})
            self.assertEqual(self.rows("deadline"), [(deadline,)], notes)

    def test_links_to_one_job_share_a_key(self):
        key = fvjobs_collector.url_key
        self.assertEqual(
            key("https://jobs.inria.fr/public/classic/en/offres/2026-10703"),
            key("https://jobs.inria.fr/public/classic/fr/offres/2026-10703"),
        )
        self.assertNotEqual(key("https://a.org/careers/"), key("https://b.org/careers/"))
        self.assertNotEqual(key("https://a.org/job?id=1"), key("https://a.org/job?id=2"))

    def test_an_empty_file_is_an_error(self):
        with self.assertRaises(RuntimeError):
            self.collect()


class SuggestionTests(TemporaryDatabase):
    module = suggestions

    ROW = {
        "title": "OCaml Developer", "company": "A", "source_url": "https://example.org/5",
        "location": None, "description": None, "created_at": "2026-12-28T10:00:00+00:00",
    }

    def run_main(self, approved, waiting):
        class FakeSupabase:
            def __init__(self, *_):
                pass

            def select(self, _, query):
                return approved if query["status"] == "eq.approved" else waiting

        sent = []
        with (
            patch.object(suggestions, "Supabase", FakeSupabase),
            patch.object(suggestions, "send_message", sent.append),
            patch.dict("os.environ", {"SUPABASE_URL": "x", "SUPABASE_SERVICE_ROLE_KEY": "x"}),
        ):
            suggestions.main()
        return sent

    def test_approved_suggestions_are_added_once(self):
        self.assertEqual(self.run_main([self.ROW], []), [])
        self.run_main([self.ROW], [])
        self.assertEqual(self.rows("title, source"), [("OCaml Developer", "Suggested")])

    def test_owner_hears_about_waiting_suggestions(self):
        sent = self.run_main([], [{"id": 1}, {"id": 2}])
        self.assertEqual(len(sent), 1)
        self.assertIn("2 job suggestions are waiting", sent[0])
        self.assertEqual(self.rows("id"), [])

    def test_approved_suggestions_are_scored_and_listed(self):
        self.assertTrue(decide({"title": "Engineer", "score": 0, "source": "Suggested"}).accepted)
        job = {"source": "Suggested", "final_score": 20, "llm_score": 10, "description": "Text"}
        self.assertTrue(is_listed(job))
        self.assertFalse(is_listed({**job, "source": "Jane Street"}))

    def test_mailing_list_posts_need_a_functional_language(self):
        post = {"title": "Undergraduate PL internship", "source": "TYPES/announce"}
        self.assertTrue(decide({**post, "description": "Proofs in Rocq."}).accepted)
        self.assertFalse(decide({**post, "description": "Formal methods."}).accepted)


if __name__ == "__main__":
    unittest.main()
