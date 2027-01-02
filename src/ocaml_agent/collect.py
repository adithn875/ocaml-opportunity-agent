import os
import signal
import time
import traceback
from functools import partial
from pathlib import Path

from . import db
from . import collector
from . import forum_collector
from . import hnhiring_collector
from . import jane_street_collector
from . import ocamlpro_collector
from . import inria_collector
from . import trustinsoft_collector
from . import framac_collector
from . import vates_collector
from . import fp_launchpad_collector
from . import types_collector
from . import employer_boards_collector
from . import fvjobs_collector


DB_PATH = Path("data/agent.db")
COLLECTOR_TIMEOUT_SECONDS = int(os.environ.get("COLLECTOR_TIMEOUT_SECONDS", "180"))


class CollectorTimeoutError(TimeoutError):
    """Raised when one source exceeds the collection time budget."""


def run_with_timeout(function, timeout_seconds=COLLECTOR_TIMEOUT_SECONDS):
    """Run a collector with a Unix signal timeout used by local and Actions runs."""
    if timeout_seconds <= 0 or not hasattr(signal, "SIGALRM"):
        return function()

    def timeout_handler(_, __):
        raise CollectorTimeoutError(
            f"collector exceeded its {timeout_seconds}-second time limit"
        )

    previous_handler = signal.signal(signal.SIGALRM, timeout_handler)
    signal.setitimer(signal.ITIMER_REAL, timeout_seconds)
    try:
        return function()
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous_handler)


def database_count():
    con = db.connect(DB_PATH)
    count = con.execute(
        "SELECT COUNT(*) FROM seen_items"
    ).fetchone()[0]
    con.close()
    return count


def record_run(sources_ok, sources_failed, new_items, notes):
    con = db.connect(DB_PATH)
    con.execute(
        """
        INSERT INTO runs (
            sources_ok,
            sources_failed,
            new_items,
            notes
        )
        VALUES (?, ?, ?, ?)
        """,
        (
            sources_ok,
            sources_failed,
            new_items,
            notes,
        ),
    )
    con.commit()
    con.close()


def record_source_run(name, status, duration_seconds, new_items, error=None):
    con = db.connect(DB_PATH)
    con.execute(
        """
        INSERT INTO source_runs (
            source,
            duration_seconds,
            status,
            new_items,
            error
        )
        VALUES (?, ?, ?, ?, ?)
        """,
        (name, duration_seconds, status, new_items, error),
    )
    con.commit()
    con.close()


def newest_id():
    con = db.connect(DB_PATH)
    newest = con.execute("SELECT COALESCE(MAX(id), 0) FROM seen_items").fetchone()[0]
    con.close()
    return newest


def mark_backlog(name, last_old_id):
    """Keep the roles a new source already had out of every alert and digest.

    They are not news. This covers a collector's first successful run, and the
    first roles from an employer or forum that was just added to a collector.
    """
    con = db.connect(DB_PATH)
    is_first_run = con.execute(
        "SELECT 1 FROM source_runs WHERE source = ? AND status = 'ok'", (name,)
    ).fetchone() is None
    con.execute(
        """
        UPDATE seen_items SET emailed = 2
        WHERE id > :last_old_id
          AND (:is_first_run OR source NOT IN (
              SELECT source FROM seen_items WHERE id <= :last_old_id AND source IS NOT NULL
          ))
        """,
        {"last_old_id": last_old_id, "is_first_run": is_first_run},
    )
    con.commit()
    con.close()


def run_collector(name, function):
    print("\n" + "=" * 60)
    print(f"RUNNING: {name}")
    print("=" * 60)

    started_at = time.monotonic()
    before = database_count()
    last_old_id = newest_id()

    try:
        try:
            run_with_timeout(function)
        finally:
            # A run that fails can still have saved some roles.
            mark_backlog(name, last_old_id)
        after = database_count()
        new_items = after - before
        record_source_run(
            name,
            "ok",
            time.monotonic() - started_at,
            new_items,
        )

        print(f"\n{name}: {new_items} new records")
        return True

    except Exception as error:
        record_source_run(
            name,
            "failed",
            time.monotonic() - started_at,
            0,
            str(error),
        )
        print(f"\n{name}: FAILED")
        message = " ".join(str(error).split())
        print(f"::warning::{name} collection failed: {message}")
        traceback.print_exc()
        return False


def main():
    print("Starting collection...")
    initial_count = database_count()
    print(f"Initial database records: {initial_count}")

    collectors = [
        ("OCaml.org", collector.main),
        *(
            (forum.source.removesuffix(" Jobs"), partial(forum_collector.main, forum))
            for forum in forum_collector.FORUMS if forum.allowed
        ),
        # A collector's first successful run stores a backlog, which causes no alerts.
        # So give a collector a new name when it starts to read more kinds of roles.
        ("Hacker News", hnhiring_collector.main),
        ("Jane Street", lambda: jane_street_collector.save_jobs(
            jane_street_collector.collect_ocaml_jobs()
        )),
        ("OCamlPro", ocamlpro_collector.main),
        ("Inria", lambda: inria_collector.save_jobs(
            inria_collector.collect_offers()
        )),
        ("TrustInSoft", lambda: trustinsoft_collector.save_jobs(
            trustinsoft_collector.collect_opportunities()
        )),

        ("Frama-C", lambda: framac_collector.save_jobs(
            framac_collector.collect_opportunities()
        )),

        ("Vates", lambda: vates_collector.save_jobs(
            vates_collector.collect_opportunities()
        )),

        ("FP Launchpad", fp_launchpad_collector.main),
        ("TYPES/announce", types_collector.main),
        ("Employer feeds", employer_boards_collector.main),
        # Last, so that a role we also read from its employer keeps the full description.
        ("FVjobs roles", fvjobs_collector.main),
    ]

    results = []


    for name, function in collectors:
        success = run_collector(name, function)
        results.append((name, success))

    sources_ok = sum(1 for _, success in results if success)
    sources_failed = sum(1 for _, success in results if not success)

    final_count = database_count()
    new_items = final_count - initial_count

    record_run(
        sources_ok=sources_ok,
        sources_failed=sources_failed,
        new_items=new_items,
        notes="Unified collection run",
    )

    print("\n" + "=" * 60)
    print("COLLECTION SUMMARY")
    print("=" * 60)

    for name, success in results:
        status = "OK" if success else "FAILED"
        print(f"{name:<20} {status}")

    print(f"\nFINAL DATABASE RECORDS: {database_count()}")


if __name__ == "__main__":
    main()
