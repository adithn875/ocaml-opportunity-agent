"""Rescore stored jobs whose scores are contradictory or out of date."""

import argparse
import sqlite3
import time
import urllib.error
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

from . import llm_score
from .ocaml_ranking import calculate_final_score
from .score_jobs import score_job as deterministic_score

DB_PATH = Path("data/agent.db")

# The same rules as web/job-status.js. These feeds keep old posts forever, so
# only the posting date says whether a role is current.
FEED_MAX_AGES = {
    "OCaml Discuss Jobs": timedelta(days=180),
    "OCaml.org jobs": timedelta(days=180),
    "TYPES/announce": timedelta(days=60),
    "Suggested": timedelta(days=60),
}
SOURCE_MAX_AGE = timedelta(days=7)

MAX_ATTEMPTS = 6
DEFAULT_WAIT_SECONDS = 30
# Per-minute limits clear within a minute. A longer wait means a daily limit.
MAX_WAIT_SECONDS = 120


REASONS = ("requested", "contradictory", "current", "newly eligible")


class DailyLimitReached(Exception):
    """The provider will not accept more requests for a long time."""


def parse_date(value):
    """Parse the ISO and email date formats that collectors store."""
    if not value:
        return None
    try:
        date = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        try:
            date = parsedate_to_datetime(value)
        except ValueError:
            return None
    return date if date.tzinfo else date.replace(tzinfo=timezone.utc)


def is_current(job, now):
    if (job["source"] or "").startswith("agent-search:"):
        return False
    end = parse_date(job["deadline"]) if job["type"] == "event" else None
    if end and now - end >= timedelta(days=1):
        return False
    is_feed = job["source"] in FEED_MAX_AGES
    date = parse_date(
        job["posted_date"] if is_feed else job["last_seen"] or job["first_seen"]
    )
    max_age = FEED_MAX_AGES[job["source"]] if is_feed else SOURCE_MAX_AGE
    return date is not None and now - date <= max_age


def is_contradictory(job):
    """Return whether the final score does not follow from its two parts."""
    if job["final_score"] is None:
        return False
    if job["llm_score"] is None or job["practicality_score"] is None:
        return True
    expected = calculate_final_score(
        technical_score=job["llm_score"],
        practicality_score=job["practicality_score"],
    )
    return abs(expected - job["final_score"]) > 0.01


def with_current_keyword_score(row):
    """Stored keyword scores can predate the current rules."""
    return {**dict(row), "score": deterministic_score(row)}


def select_jobs(connection, now, requested=()):
    """Return (reason, job) pairs, with jobs that are current on the site first.

    `requested` holds the IDs of jobs to rescore whatever their scores are.

    Rescored jobs no longer match any reason.
    """
    selected = []
    for row in connection.execute("SELECT * FROM seen_items ORDER BY id"):
        job = with_current_keyword_score(row)
        if job["id"] in requested:
            selected.append(("requested", job))
        elif is_contradictory(job):
            selected.append(("contradictory", job))
        elif job["llm_score"] is None:
            if llm_score.rejection_reason(job) is None:
                selected.append(("newly eligible", job))
        elif job["llm_model"] != llm_score.SCORED_BY and is_current(job, now):
            selected.append(("current", job))

    return sorted(
        selected,
        key=lambda item: (not is_current(item[1], now), REASONS.index(item[0])),
    )


def retry_after_seconds(error):
    try:
        return max(float(error.headers["Retry-After"]), 1)
    except (KeyError, TypeError, ValueError):
        return DEFAULT_WAIT_SECONDS


def complete_patiently(payload):
    """Send one request, waiting as long as the provider asks between attempts."""
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            return llm_score.request_completion(payload)
        except urllib.error.HTTPError as error:
            if error.code != 429:
                raise
            wait = retry_after_seconds(error)
            if wait > MAX_WAIT_SECONDS:
                raise DailyLimitReached(f"asked to wait {wait:.0f}s") from error
            if attempt == MAX_ATTEMPTS:
                raise
            print(f"    Rate limited, waiting {wait:.0f}s...", flush=True)
            time.sleep(wait)


def label(job):
    return f'{job["id"]}: {" ".join((job["title"] or "").split())}'


def score_once_more_if_invalid(job):
    try:
        return llm_score.score_job(job, complete_patiently)
    except (ValueError, KeyError, TypeError):
        return llm_score.score_job(job, complete_patiently)


def save(connection, job, scores, final_score):
    """Replace every score of one job in a single statement."""
    technical, practicality, classification, technical_reason, practicality_reason = scores
    connection.execute(
        """
        UPDATE seen_items
        SET score = ?,
            llm_score = ?,
            llm_reason = ?,
            llm_model = ?,
            practicality_score = ?,
            opportunity_class = ?,
            practicality_reason = ?,
            final_score = ?
        WHERE id = ?
        """,
        (
            job["score"],
            technical,
            technical_reason,
            llm_score.SCORED_BY,
            practicality,
            classification,
            practicality_reason,
            final_score,
            job["id"],
        ),
    )
    connection.commit()


def rescore(connection, jobs):
    """Rescore jobs one by one. A job that fails keeps its old scores."""
    done = failed = 0
    for reason, job in jobs:
        try:
            scores = score_once_more_if_invalid(job)
            final_score = calculate_final_score(
                technical_score=scores[0], practicality_score=scores[1]
            )
        except DailyLimitReached as limit:
            print(f"::notice::Daily limit reached ({limit}). Run again later to continue.")
            break
        except (OSError, ValueError, KeyError, TypeError) as error:
            failed += 1
            print(f"FAILED {label(job)} - old scores kept ({error})")
            continue

        save(connection, job, scores, final_score)
        done += 1
        print(
            f'{label(job)} - relevance {job["llm_score"]} -> {scores[0]}, '
            f'final {job["final_score"]} -> {final_score:.1f}',
            flush=True,
        )

    print(f"Rescored: {done}")
    print(f"Failed: {failed}")
    print(f"Remaining: {len(jobs) - done}")
    if jobs and not done:
        print("::warning::No job was rescored.")


def trial(connection, job_ids):
    """Score a few jobs with the real LLM and print the results. Saves nothing."""
    for job_id in job_ids:
        job = with_current_keyword_score(
            connection.execute(
                "SELECT * FROM seen_items WHERE id = ?", (job_id,)
            ).fetchone()
        )
        print(f'\n{label(job)} [{job["source"]}]')
        print(
            f'  old: relevance {job["llm_score"]}, '
            f'practicality {job["practicality_score"]}, final {job["final_score"]}'
        )
        print(f'       {job["llm_reason"]}')
        try:
            scores = llm_score.score_job(job, complete_patiently)
        except DailyLimitReached as limit:
            print(f"::error::Daily limit reached ({limit}); trial incomplete.")
            raise SystemExit(1)
        except (OSError, ValueError, KeyError, TypeError) as error:
            print(f"  new: FAILED ({error})")
            continue
        final_score = calculate_final_score(
            technical_score=scores[0], practicality_score=scores[1]
        )
        print(
            f"  new: relevance {scores[0]}, practicality {scores[1]}, "
            f"final {final_score:.1f}, {scores[2]}"
        )
        print(f"       relevance: {scores[3]}")
        print(f"       practicality: {scores[4]}", flush=True)
    print("\nTrial complete; nothing was saved.")


def main():
    parser = argparse.ArgumentParser(description="Rescore stored jobs.")
    parser.add_argument("--db", type=Path, default=DB_PATH)
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="List the jobs without calling the LLM or writing to the database.",
    )
    parser.add_argument(
        "--trial",
        type=int,
        nargs="+",
        metavar="ID",
        help="Score these jobs with the LLM and print the results without saving.",
    )
    parser.add_argument(
        "--ids",
        type=int,
        nargs="+",
        default=(),
        metavar="ID",
        help="Also rescore these jobs, for example after their text changed.",
    )
    args = parser.parse_args()

    mode = "ro" if args.dry_run or args.trial else "rw"
    connection = sqlite3.connect(f"file:{args.db}?mode={mode}", uri=True)
    connection.row_factory = sqlite3.Row
    try:
        if args.trial:
            trial(connection, args.trial)
            return

        jobs = select_jobs(connection, datetime.now(timezone.utc), args.ids)
        for reason in REASONS:
            print(f"{reason.capitalize()}: {sum(r == reason for r, _ in jobs)}")
        print(f"Total to rescore: {len(jobs)}")
        if args.dry_run:
            for reason, job in jobs:
                print(f'{label(job)} [{job["source"]}] - {reason}')
            print("Dry run complete; no API calls or database writes performed.")
        else:
            rescore(connection, jobs)
    finally:
        connection.close()


if __name__ == "__main__":
    main()
