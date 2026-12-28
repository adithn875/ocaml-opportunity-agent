"""Add approved job suggestions, and tell the owner about waiting ones."""

import sqlite3
from pathlib import Path

from .telegram import send_message
from .user_alerts import Supabase, required_environment

DB_PATH = Path("data/agent.db")


def save_suggestions(connection, rows):
    """Insert approved suggestions. A job that is already stored stays as it is."""
    before = connection.total_changes
    connection.executemany(
        """
        INSERT INTO seen_items (
            canonical_url, title, company, location, posted_date, source, description
        )
        VALUES (:source_url, :title, :company, :location, :created_at, 'Suggested', :description)
        ON CONFLICT(canonical_url) DO NOTHING
        """,
        rows,
    )
    connection.commit()
    return connection.total_changes - before


def waiting_message(count):
    noun = "job suggestion is" if count == 1 else "job suggestions are"
    return (
        f"{count} {noun} waiting for your approval:\n"
        "https://ocaml-agent.pages.dev/admin"
    )


def main():
    environment = required_environment("SUPABASE_URL", "SUPABASE_SERVICE_ROLE_KEY")
    supabase = Supabase(environment["SUPABASE_URL"], environment["SUPABASE_SERVICE_ROLE_KEY"])
    rows = supabase.select(
        "employer_submissions",
        {
            "select": "title,company,source_url,location,description,created_at",
            "status": "eq.approved",
            "order": "created_at.desc",
            "limit": "200",
        },
    )
    connection = sqlite3.connect(DB_PATH)
    added = save_suggestions(connection, rows)
    connection.close()
    print(f"Approved suggestions: {len(rows)}. New: {added}.")

    waiting = supabase.select(
        "employer_submissions", {"select": "id", "status": "eq.pending", "limit": "200"}
    )
    print(f"Waiting for approval: {len(waiting)}.")
    if waiting:
        send_message(waiting_message(len(waiting)))


if __name__ == "__main__":
    main()
