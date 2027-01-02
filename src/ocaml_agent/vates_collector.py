import re
import sqlite3
from pathlib import Path
from urllib.parse import urljoin

from curl_cffi import CurlError
from scrapling.fetchers import Fetcher

CAREERS_URL = "https://vates.tech/en/careers/"
JOB_URL = re.compile(re.escape(CAREERS_URL) + r"[^/?#]+/?")
DB_PATH = Path("data/agent.db")


def find_job_urls(page):
    """Return the address of each job page once, in page order."""
    urls = (urljoin(CAREERS_URL, link.attrib.get("href", "")) for link in page.css("a"))
    return list(dict.fromkeys(url for url in urls if JOB_URL.fullmatch(url)))


def page_text(element):
    # Vates puts its text in nested tags, which .text leaves out.
    return " ".join(element.get_all_text().split())


def parse_job(page, url):
    """Return the job, or None when its main content names neither OCaml nor XAPI."""
    # The first section is the job. Later ones are about applying and the company blog.
    content = page.css("main section") or page.css("main")
    headings = page.css("main h1")
    if not content or not headings:
        print("NO JOB CONTENT:", url)
        return None

    title = page_text(headings[0])
    description = page_text(content[0])
    if not re.search("ocaml|xapi", f"{title} {description}", re.IGNORECASE):
        return None

    location = page.xpath(
        '//main//h3[normalize-space()="Location"]/following-sibling::div[1]'
    )
    return {
        "title": title,
        "company": "Vates",
        "description": description,
        "location": page_text(location[0]) if location else None,
        "url": url,
        "source": "Vates",
    }


def collect_opportunities():
    response = Fetcher.get(CAREERS_URL, timeout=30)
    if response.status != 200:
        raise RuntimeError(f"HTTP {response.status} from {CAREERS_URL}")

    urls = find_job_urls(response)
    if not urls:
        raise RuntimeError(f"no job links on {CAREERS_URL}")

    opportunities = []
    for url in urls:
        try:
            page = Fetcher.get(url, timeout=30)
        except CurlError as error:
            print("FAILED:", url, error)
            continue
        if page.status != 200:
            print("FAILED:", url, f"HTTP {page.status}")
            continue

        job = parse_job(page, url)
        print("MATCH:" if job else "NO MATCH:", url)
        if job:
            opportunities.append(job)

    return opportunities


def save_jobs(jobs):
    con = sqlite3.connect(DB_PATH)
    con.executemany(
        """
        INSERT INTO seen_items (canonical_url, title, company, location, source, description)
        VALUES (:url, :title, :company, :location, :source, :description)
        ON CONFLICT(canonical_url) DO UPDATE SET
            description = CASE
                WHEN NULLIF(TRIM(seen_items.description), '') IS NULL
                THEN excluded.description
                ELSE seen_items.description
            END,
            last_seen = CURRENT_TIMESTAMP
        """,
        jobs,
    )
    con.commit()
    con.close()
    print(f"\nVATES OPPORTUNITIES: {len(jobs)}")


if __name__ == "__main__":
    save_jobs(collect_opportunities())
