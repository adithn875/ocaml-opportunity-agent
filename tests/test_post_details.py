import tempfile
import unittest
from datetime import date
from pathlib import Path

from ocaml_agent import db
from ocaml_agent.post_details import fill_missing, find_deadline, find_employer, find_location

POSTED = date(2026, 12, 9)


class DeadlineTests(unittest.TestCase):
    def check(self, expected, text, title="PhD position"):
        found = find_deadline(title, text, POSTED)
        self.assertEqual(found.isoformat() if found else None, expected, text)

    def test_reads_the_ways_real_posts_state_a_deadline(self):
        self.check("2026-12-22", "Deadline December 22nd 2026.\nPhD start date 1st April 2027.")
        self.check("2027-01-06", "The application deadline is 6th January 2027.\n\nBest wishes")
        self.check("2027-02-17", "The deadline for the 2027/28 academic year is\nWednesday 17 February 2027 23:59 GMT.")
        self.check("2027-01-10", "Join us.", title="Professor at ITU (deadline 10 January 2027)")
        self.check("2027-01-31", "<p>Apply by <b>2027-01-31</b></p>")
        self.check("2027-01-05", "Deadline: 5 Jan 2027\nStart date: 1 April 2027")

    def test_a_missing_year_means_the_next_such_date(self):
        self.check("2027-03-01", "with applications due March 1st. Apply here.")
        self.check("2026-12-20", "Closing date: 20 December")

    def test_says_nothing_when_the_post_is_not_clear(self):
        self.check(None, "We manage deadlines well. The post starts on 1 April 2027.")
        self.check(None, "Due to funding from 1 March 2027, we can hire.")
        self.check(None, "Deadline: 20 January 2027, or until the position is filled.")
        self.check(None, "Deadlines: 15 January 2027 for students, 20 February 2027 for postdocs")
        self.check(None, "Deadline: 31 February 2027")
        self.check(None, "Deadline: 1 December 2025")


class EmployerTests(unittest.TestCase):
    def test_reads_the_employer_from_real_titles(self):
        for title, expected in (
            ("Fully Funded PhD positions at Boston University (Fall 2027)", "Boston University"),
            ("PhD position at IT University of Copenhagen (Deadline 1 Jan 2027)", "IT University of Copenhagen"),
            ("PhD studentships at the University of Nottingham, UK", "University of Nottingham"),
            ("Undergraduate PL internship at Penn", "Penn"),
            ("Postdoc @ MIT : Formal Methods and Architecture", "MIT"),
            ("Aarhus University is hiring", "Aarhus University"),
        ):
            self.assertEqual(find_employer(title, ""), expected)

    def test_uses_the_start_of_the_text_or_nothing(self):
        self.assertEqual(find_employer("Two PhD positions", "Study at Aarhus University."), "Aarhus University")
        self.assertIsNone(find_employer("Two PhD positions", "Join Aarhus University."))
        self.assertIsNone(find_employer("Two PhD positions", "Join our group."))


class LocationTests(unittest.TestCase):
    def test_reads_the_places_real_posts_state(self):
        for title, text, source, expected in (
            ("Tech Lead", "<p>Location: Paris 6ème or Gif-sur-Yvette, up to 2 days/week remote</p><p>Contract: 3 years</p>",
             "OCaml Discuss Jobs", "Paris 6ème or Gif-sur-Yvette, up to 2 days/week remote"),
            ("Seeing Systems | Intern (OCaml) | London, UK | ONSITE | £2,500-£3,000/month", "", "HN Who's Hiring", "London, UK"),
            ("Acme | Engineer | REMOTE (EU)", "", "HN Who's Hiring", "Remote"),
            ("PhD Scholarships at University of Kent (UK)", "", "TYPES/announce", "UK"),
            ("PhDs at the University of Nottingham, UK", "", "TYPES/announce", "UK"),
            ("Positions", "a university in *Orange\nCounty, California, U.S.A*. Both", "TYPES/announce", "Orange County, California, U.S.A"),
            ("AI Engineer", "to join our team in Paris. As part of", "TrustInSoft", "Paris"),
            ("Développeur", "au centre Inria de l'Université de Rennes et offre", "Inria", "Rennes"),
        ):
            self.assertEqual(find_location(title, text, source), expected)

    def test_says_nothing_when_no_place_is_stated(self):
        for text in ("Open to students in the UK.", "We work with teams in France.", "A job in Deducteam, Inria Paris-Saclay, France.", "Join our group."):
            self.assertIsNone(find_location("Postdoc @ MIT", text, "TYPES/announce"))


class FillMissingTests(unittest.TestCase):
    def test_fills_only_gaps_in_dated_posts(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        connection = db.connect(Path(directory.name) / "agent.db")
        self.addCleanup(connection.close)
        text = "Deadline: 10 January 2027"
        connection.executemany(
            """
            INSERT INTO seen_items
                (canonical_url, title, source, posted_date, description, company, deadline)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            [
                ("a", "PhD at Boston University", "TYPES/announce", "2026-12-09", text, None, None),
                ("b", "Engineer at Night", "OCaml Discuss Jobs", "Wed, 09 Dec 2026 15:11:22 +0000", text, None, None),
                ("c", "Kept", "TYPES/announce", "2026-12-09", text, "MIT", "2027-02-01"),
                ("d", "Compiler Engineer", "Jane Street", "2026-12-09", text, "Jane Street", None),
            ],
        )
        self.assertEqual(fill_missing(connection), 2)
        self.assertEqual(
            connection.execute("SELECT company, deadline FROM seen_items ORDER BY canonical_url").fetchall(),
            [("Boston University", "2027-01-10"), (None, "2027-01-10"), ("MIT", "2027-02-01"), ("Jane Street", None)],
        )
        self.assertEqual(fill_missing(connection), 0)


if __name__ == "__main__":
    unittest.main()
