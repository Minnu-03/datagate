import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "datagate.db"


def get_connection():
    """Open a connection to the SQLite database."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    """Create the upload_logs table if it doesn't already exist."""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS upload_logs (
            upload_id     TEXT PRIMARY KEY,
            filename      TEXT NOT NULL,
            file_hash     TEXT NOT NULL,
            uploaded_at   TEXT NOT NULL,
            status        TEXT NOT NULL,
            total_rows    INTEGER,
            valid_rows    INTEGER,
            rejected_rows INTEGER,
            reject_rate   REAL,
            file_errors   TEXT,
            contract      TEXT
        )
    """)

    # migrate older DBs that are missing new columns
    for col, definition in [
        ("reject_rate", "REAL"),
        ("contract",    "TEXT"),
    ]:
        try:
            cursor.execute(f"ALTER TABLE upload_logs ADD COLUMN {col} {definition}")
        except sqlite3.OperationalError:
            pass  # column already exists

    conn.commit()
    conn.close()