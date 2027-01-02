import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scrapling.parser import Selector

from ocaml_agent import db, vates_collector

MENU = '<header><a href="/en/careers/">Careers</a><a href="/en/xapi/">XAPI in OCaml</a></header>'
FOOTER = "<footer><p>XAPI is written in OCaml</p></footer>"


def page(main):
    response = Selector(f"<html><body>{MENU}<main>{main}</main>{FOOTER}</body></html>")
    response.status = 200
    return response


def job_page(title, mission):
    return page(
        f"<h1>{title}</h1>"
        "<section><h2>Job description</h2>"
        "<div><h3>Location</h3><div>38000 Grenoble</div></div>"
        f"<div><h3>Missions</h3><div><p><span>{mission}</span></p></div></div></section>"
        "<section><h2>Are you the one?</h2><p>We respond to everyone.</p></section>"
    )


LISTING = page(
    '<h3><a href="/en/careers/toolstack-engineer/">Toolstack Engineer</a></h3>'
    '<a href="https://vates.tech/en/careers/toolstack-engineer/">View the position</a>'
    '<h3><a href="/en/careers/psirt-analyst/">PSIRT Analyst</a></h3>'
)
OCAML_JOB = job_page("Toolstack Engineer", "Improve our <b>OCaml</b> toolstack.")
OTHER_JOB = job_page("PSIRT Analyst", "Read C and Python code.")


class VatesCollectorTests(unittest.TestCase):
    def collect(self, *responses):
        with patch.object(vates_collector, "Fetcher") as fetcher:
            fetcher.get.side_effect = responses
            return vates_collector.collect_opportunities()

    def test_only_the_ocaml_job_is_kept_and_saved(self):
        jobs = self.collect(LISTING, OCAML_JOB, OTHER_JOB)

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "agent.db"
            db.connect(path).close()
            with patch.object(vates_collector, "DB_PATH", path):
                vates_collector.save_jobs(jobs)
                vates_collector.save_jobs(jobs)
            connection = db.connect(path)
            rows = connection.execute(
                "SELECT title, company, source, location, canonical_url, description FROM seen_items"
            ).fetchall()
            connection.close()

        self.assertEqual([tuple(row) for row in rows], [(
            "Toolstack Engineer", "Vates", "Vates", "38000 Grenoble",
            "https://vates.tech/en/careers/toolstack-engineer/",
            "Job description Location 38000 Grenoble Missions Improve our OCaml toolstack.",
        )])

    def test_xapi_alone_is_enough(self):
        xapi_job = job_page("Engineer", "Maintain XAPI.")
        self.assertEqual(len(self.collect(LISTING, xapi_job, OTHER_JOB)), 1)


if __name__ == "__main__":
    unittest.main()
