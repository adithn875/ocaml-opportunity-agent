import os
import signal
import time
import traceback
from pathlib import Path

from . import db
from . import collector
from . import discuss_collector
from . import hnhiring_collector
from . import jane_street_collector
from . import ocamlpro_collector
from . import inria_collector
from . import trustinsoft_collector
from . import framac_collector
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


def run_collector(name, function):
    print("\n" + "=" * 60)
    print(f"RUNNING: {name}")
    print("=" * 60)

    started_at = time.monotonic()
    before = database_count()

    try:
        run_with_timeout(function)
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
    print("Starting OCaml Opportunity Agent collection...")
    initial_count = database_count()
    print(f"Initial database records: {initial_count}")

    collectors = [
        ("OCaml.org", collector.main),
        ("OCaml Discuss", discuss_collector.main),
        ("HN Who's Hiring", hnhiring_collector.main),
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

        ("FP Launchpad", fp_launchpad_collector.main),
        ("TYPES/announce", types_collector.main),
        ("Employer job feeds", employer_boards_collector.main),
        # Last, so that a role we also read from its employer keeps the full description.
        ("FVjobs", fvjobs_collector.main),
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
