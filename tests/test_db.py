import sqlite3
import tempfile
import unittest
from pathlib import Path

from ocaml_agent import db


class DatabaseMigrationTests(unittest.TestCase):
    def test_connect_creates_the_latest_schema(self):
        with tempfile.TemporaryDirectory() as directory:
            database_path = Path(directory) / "agent.db"

            with db.connect(database_path) as connection:
                columns = {
                    row[1]
                    for row in connection.execute("PRAGMA table_info(seen_items)")
                }
                versions = [
                    row[0]
                    for row in connection.execute(
                        "SELECT version FROM schema_migrations ORDER BY version"
                    )
                ]
                source_runs_exists = connection.execute(
                    """
                    SELECT 1 FROM sqlite_master
                    WHERE type = 'table' AND name = 'source_runs'
                    """
                ).fetchone()
                telegram_cursor_exists = connection.execute(
                    """
                    SELECT 1 FROM sqlite_master
                    WHERE type = 'table' AND name = 'telegram_update_cursor'
                    """
                ).fetchone()

        self.assertTrue(set(db.SCORING_COLUMNS).issubset(columns))
        self.assertEqual(versions, [1, 2, 3, 4, 5, 6])
        self.assertIsNotNone(source_runs_exists)
        self.assertIsNotNone(telegram_cursor_exists)
        self.assertIn("last_seen", columns)
        self.assertTrue({"link_ok_at", "gone_since", "closed_at"}.issubset(columns))

    def test_connect_upgrades_a_legacy_database(self):
        with tempfile.TemporaryDirectory() as directory:
            database_path = Path(directory) / "agent.db"

            with sqlite3.connect(database_path) as connection:
                connection.executescript(db.INITIAL_SCHEMA)

            with db.connect(database_path) as connection:
                columns = {
                    row[1]
                    for row in connection.execute("PRAGMA table_info(seen_items)")
                }

        self.assertTrue(set(db.SCORING_COLUMNS).issubset(columns))
