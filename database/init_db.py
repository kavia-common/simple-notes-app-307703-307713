#!/usr/bin/env python3
"""Initialize SQLite database for database.

This script is designed to be safe to run repeatedly (idempotent).
It will ensure required tables exist and will perform non-destructive
schema upgrades when possible.
"""

import os
import sqlite3
from datetime import datetime, timezone

DB_NAME = "myapp.db"
DB_USER = "kaviasqlite"  # Not used for SQLite, but kept for consistency
DB_PASSWORD = "kaviadefaultpassword"  # Not used for SQLite, but kept for consistency
DB_PORT = "5000"  # Not used for SQLite, but kept for consistency

print("Starting SQLite setup...")


def _utc_iso8601() -> str:
    """Return current time in UTC as ISO8601 string."""
    return datetime.now(timezone.utc).isoformat()


def _read_db_path_from_connection_txt(connection_file: str = "db_connection.txt") -> str | None:
    """Read absolute DB file path from db_connection.txt if present.

    Expected line format (as used by this repo):
      # File path: /abs/path/to/myapp.db
    """
    if not os.path.exists(connection_file):
        return None

    try:
        with open(connection_file, "r", encoding="utf-8") as f:
            for line in f:
                stripped = line.strip()
                if stripped.lower().startswith("# file path:"):
                    # Everything after ':' is the path
                    return stripped.split(":", 1)[1].strip()
    except Exception as e:
        print(f"Warning: Could not read {connection_file}: {e}")
    return None


def _get_db_path() -> str:
    """Determine the SQLite DB path to use.

    Preference order:
      1) Absolute path from db_connection.txt (authoritative in this project)
      2) Local myapp.db in current working directory
    """
    from_txt = _read_db_path_from_connection_txt()
    if from_txt:
        return from_txt
    return os.path.abspath(DB_NAME)


def _table_columns(cursor: sqlite3.Cursor, table_name: str) -> set[str]:
    """Return a set of column names for a given table."""
    cursor.execute(f"PRAGMA table_info({table_name})")
    return {row[1] for row in cursor.fetchall()}


def _ensure_notes_table(cursor: sqlite3.Cursor) -> None:
    """Create/upgrade the notes table in an idempotent, non-destructive manner."""
    # Core table creation (idempotent).
    # Using TEXT for timestamps, expecting ISO8601 strings as requested.
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS notes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            content TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )

    # Non-destructive upgrade path: if table exists but is missing columns, add them.
    # (SQLite supports ADD COLUMN but not altering existing constraints; we keep it safe.)
    existing = _table_columns(cursor, "notes")

    required_columns = {
        "id",
        "title",
        "content",
        "created_at",
        "updated_at",
    }

    missing = required_columns - existing
    if not missing:
        return

    print(f"Detected notes table missing columns: {sorted(missing)}. Applying safe ALTER TABLE upgrades...")

    # For newly-added timestamp columns, we must provide NOT NULL defaults.
    # SQLite allows adding a column with NOT NULL if DEFAULT is specified.
    now = _utc_iso8601()

    # Add columns one-by-one, safely.
    if "title" in missing:
        cursor.execute('ALTER TABLE notes ADD COLUMN title TEXT NOT NULL DEFAULT ""')
    if "content" in missing:
        cursor.execute('ALTER TABLE notes ADD COLUMN content TEXT NOT NULL DEFAULT ""')
    if "created_at" in missing:
        cursor.execute(f"ALTER TABLE notes ADD COLUMN created_at TEXT NOT NULL DEFAULT '{now}'")
    if "updated_at" in missing:
        cursor.execute(f"ALTER TABLE notes ADD COLUMN updated_at TEXT NOT NULL DEFAULT '{now}'")

    # If we added default empty strings for title/content, existing rows may now be invalid logically,
    # but this preserves data and keeps schema consistent without destructive operations.
    print("Notes table upgrade complete.")


db_path = _get_db_path()
db_exists = os.path.exists(db_path)

if db_exists:
    print(f"SQLite database already exists at {db_path}")
else:
    print(f"Creating new SQLite database at {db_path}...")

# Verify it's accessible
try:
    test_conn = sqlite3.connect(db_path)
    test_conn.execute("SELECT 1")
    test_conn.close()
    print("Database is accessible and working.")
except Exception as e:
    print(f"Warning: Database may be inaccessible or corrupted: {e}")

# Create/open DB and apply schema
conn = sqlite3.connect(db_path)
cursor = conn.cursor()

# Create initial schema (existing pattern retained)
cursor.execute(
    """
    CREATE TABLE IF NOT EXISTS app_info (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        key TEXT UNIQUE NOT NULL,
        value TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
"""
)

cursor.execute(
    """
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE NOT NULL,
        email TEXT UNIQUE NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
"""
)

# Ensure notes schema exists/upgraded
_ensure_notes_table(cursor)

# Insert initial metadata (idempotent)
cursor.execute("INSERT OR REPLACE INTO app_info (key, value) VALUES (?, ?)", ("project_name", "database"))
cursor.execute("INSERT OR REPLACE INTO app_info (key, value) VALUES (?, ?)", ("version", "0.1.0"))
cursor.execute("INSERT OR REPLACE INTO app_info (key, value) VALUES (?, ?)", ("author", "John Doe"))
cursor.execute("INSERT OR REPLACE INTO app_info (key, value) VALUES (?, ?)", ("description", ""))

conn.commit()

# Get database statistics
cursor.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")
table_count = cursor.fetchone()[0]

cursor.execute("SELECT COUNT(*) FROM app_info")
record_count = cursor.fetchone()[0]

conn.close()

# Keep db_connection.txt and viewer env aligned with actual DB path used.
current_dir = os.path.dirname(db_path)
connection_string = f"sqlite:////{db_path.lstrip('/')}"

try:
    with open("db_connection.txt", "w", encoding="utf-8") as f:
        f.write("# SQLite connection methods:\n")
        f.write(f"# Python: sqlite3.connect('{db_path}')\n")
        f.write(f"# Connection string: {connection_string}\n")
        f.write(f"# File path: {db_path}\n")
    print("Connection information saved to db_connection.txt")
except Exception as e:
    print(f"Warning: Could not save connection info: {e}")

# Create environment variables file for Node.js viewer
# Ensure db_visualizer directory exists
if not os.path.exists("db_visualizer"):
    os.makedirs("db_visualizer", exist_ok=True)
    print("Created db_visualizer directory")

try:
    with open("db_visualizer/sqlite.env", "w", encoding="utf-8") as f:
        f.write(f'export SQLITE_DB="{db_path}"\n')
    print("Environment variables saved to db_visualizer/sqlite.env")
except Exception as e:
    print(f"Warning: Could not save environment variables: {e}")

print("\nSQLite setup complete!")
print(f"Database: {os.path.basename(db_path)}")
print(f"Location: {db_path}")
print("")
print("To use with Node.js viewer, run: source db_visualizer/sqlite.env")

print("\nTo connect to the database, use one of the following methods:")
print(f"1. Python: sqlite3.connect('{db_path}')")
print(f"2. Connection string: {connection_string}")
print(f"3. Direct file access: {db_path}")
print("")

print("Database statistics:")
print(f"  Tables: {table_count}")
print(f"  App info records: {record_count}")

# If sqlite3 CLI is available, show how to use it
try:
    import subprocess

    result = subprocess.run(["which", "sqlite3"], capture_output=True, text=True, check=False)
    if result.returncode == 0:
        print("")
        print("SQLite CLI is available. You can also use:")
        print(f"  sqlite3 {db_path}")
except Exception:
    pass

print("\nScript completed successfully.")
