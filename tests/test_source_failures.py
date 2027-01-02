"""Every source must report an unreachable page instead of an empty result."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from curl_cffi import CurlError
from scrapling.parser import Selector

from ocaml_agent import (
    db,
    framac_collector,
    inria_collector,
    jane_street_collector,
    ocamlpro_collector,
    trustinsoft_collector,
    vates_collector,
)


class Page(Selector):
    """An HTML response with the two extra attributes collectors read."""

    def __init__(self, html="", status=200):
        super().__init__(f"<html><body>{html}</body></html>")
        self.html = html
        self.status = status

    @property
    def body(self):
        return self.html.encode()


OCAML_PAGE = Page("<main><h1>Engineer</h1><p>Write OCaml.</p></main>")

# module, collect function, listing HTML with two detail links
DETAIL_SOURCES = (
    (
        inria_collector,
        inria_collector.collect_offers,
        '<a href="/public/classic/fr/offres/1">Engineer A</a>'
        '<a href="/public/classic/fr/offres/2">Engineer B</a>',
    ),
    (
        trustinsoft_collector,
        trustinsoft_collector.collect_opportunities,
        '<a href="/jobs/1">Read more</a><a href="/jobs/2">Read more</a>',
    ),
    (
        framac_collector,
        framac_collector.collect_opportunities,
        '<a class="tile" href="/jobs/1"><p>Engineer A</p></a>'
        '<a class="tile" href="/jobs/2"><p>Engineer B</p></a>',
    ),
)


class DetailPageTests(unittest.TestCase):
    def collect(self, module, function, *responses):
        with patch.object(module, "Fetcher") as fetcher:
            fetcher.get.side_effect = responses
            return function()

    def test_failed_listing_raises(self):
        for module, function, _ in DETAIL_SOURCES:
            with self.subTest(module=module.__name__):
                with self.assertRaises(RuntimeError):
                    self.collect(module, function, Page(status=503))

    def test_listing_without_jobs_is_an_empty_result(self):
        for module, function, _ in DETAIL_SOURCES:
            with self.subTest(module=module.__name__):
                self.assertEqual(self.collect(module, function, Page()), [])

    def test_one_failed_detail_page_is_skipped(self):
        for module, function, listing in DETAIL_SOURCES:
            for failure in (Page(status=500), CurlError("connection reset")):
                with self.subTest(module=module.__name__, failure=failure):
                    jobs = self.collect(
                        module, function, Page(listing), failure, OCAML_PAGE
                    )
                    self.assertEqual(len(jobs), 1)

    def test_all_failed_detail_pages_raise(self):
        for module, function, listing in DETAIL_SOURCES:
            with self.subTest(module=module.__name__):
                with self.assertRaisesRegex(RuntimeError, "all 2"):
                    self.collect(
                        module,
                        function,
                        Page(listing),
                        Page(status=500),
                        CurlError("connection reset"),
                    )

    def test_loaded_pages_without_ocaml_are_not_a_failure(self):
        for module, function, listing in DETAIL_SOURCES[1:]:
            with self.subTest(module=module.__name__):
                other = Page("<p>Sales</p>")
                self.assertEqual(
                    self.collect(module, function, Page(listing), other, other), []
                )


class VatesFailureTests(unittest.TestCase):
    LISTING = Page('<a href="/en/careers/1/">A</a><a href="/en/careers/2/">B</a>')

    def collect(self, *responses):
        with patch.object(vates_collector, "Fetcher") as fetcher:
            fetcher.get.side_effect = responses
            return vates_collector.collect_opportunities()

    def test_failed_listing_raises(self):
        with self.assertRaisesRegex(RuntimeError, "HTTP 503"):
            self.collect(Page(status=503))
        with self.assertRaises(CurlError):
            self.collect(CurlError("connection reset"))

    def test_listing_without_job_links_raises(self):
        menu_only = Page('<a href="/en/careers/">Careers</a>')
        with self.assertRaisesRegex(RuntimeError, "no job links"):
            self.collect(menu_only)

    def test_failed_job_pages_are_skipped(self):
        for failure in (Page(status=500), CurlError("connection reset")):
            with self.subTest(failure=failure):
                self.assertEqual(len(self.collect(self.LISTING, failure, OCAML_PAGE)), 1)
                self.assertEqual(self.collect(self.LISTING, failure, failure), [])

    def test_no_ocaml_job_is_not_a_failure(self):
        other = Page("<main><h1>Sales</h1><p>Sell.</p></main>")
        self.assertEqual(self.collect(self.LISTING, other, other), [])


class JaneStreetFailureTests(unittest.TestCase):
    ACTIVE = [
        {"id": 1, "position": "Compiler Engineer"},
        {"id": 2, "position": "OCaml Engineer"},
    ]

    def collect(self, *details):
        with (
            patch.object(
                jane_street_collector, "fetch_json", side_effect=[self.ACTIVE, [1, 2]]
            ),
            patch.object(jane_street_collector, "refresh_active_jobs"),
            patch.object(jane_street_collector, "Fetcher") as fetcher,
        ):
            fetcher.get.side_effect = details
            return jane_street_collector.collect_ocaml_jobs()

    def test_failed_listing_raises(self):
        with patch.object(jane_street_collector, "Fetcher") as fetcher:
            fetcher.get.return_value = Page(status=503)
            with self.assertRaisesRegex(RuntimeError, "HTTP 503"):
                jane_street_collector.collect_ocaml_jobs()

    def test_one_failed_position_is_skipped_but_all_failing_raises(self):
        failure = CurlError("connection reset")
        self.assertEqual(len(self.collect(failure, OCAML_PAGE)), 1)
        with self.assertRaisesRegex(RuntimeError, "all 2"):
            self.collect(failure, Page(status=500))


class OCamlProFailureTests(unittest.TestCase):
    JOBS = Page('<a href="/jobs/senior">Senior R&amp;D Engineer</a>')
    INTERNSHIPS = Page(
        '<h2 class="page-subtitle">Looking for an internship?</h2>'
        '<div class="row row-cols-auto gy-4"><div class="card">'
        '<div class="card-header">Compiler internship</div>'
        '<div class="card-title"><a href="/internships/1">Master</a></div>'
        "</div></div>"
        '<h2 class="page-subtitle">Past internships</h2>'
    )

    def run_collector(self, *responses):
        """Return the stored titles and the error raised, if any."""
        with tempfile.TemporaryDirectory() as directory:
            database_path = Path(directory) / "agent.db"
            db.connect(database_path).close()
            error = None
            with (
                patch.object(ocamlpro_collector, "DB_PATH", database_path),
                patch.object(ocamlpro_collector, "Fetcher") as fetcher,
            ):
                fetcher.get.side_effect = responses
                try:
                    ocamlpro_collector.main()
                except RuntimeError as raised:
                    error = str(raised)
            connection = db.connect(database_path)
            titles = [row[0] for row in connection.execute("SELECT title FROM seen_items ORDER BY id")]
            connection.close()
        return titles, error

    def test_both_pages_are_saved(self):
        titles, error = self.run_collector(self.JOBS, self.INTERNSHIPS)
        self.assertEqual(titles, ["Senior R&D Engineer", "Compiler internship"])
        self.assertIsNone(error)

    def test_one_failed_page_keeps_the_other_and_raises(self):
        titles, error = self.run_collector(Page(status=503), self.INTERNSHIPS)
        self.assertEqual(titles, ["Compiler internship"])
        self.assertIn("HTTP 503", error)

        titles, error = self.run_collector(self.JOBS, CurlError("connection reset"))
        self.assertEqual(titles, ["Senior R&D Engineer"])
        self.assertIn("connection reset", error)


if __name__ == "__main__":
    unittest.main()
