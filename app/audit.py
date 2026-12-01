import hashlib
import json
from datetime import datetime, timezone

from app.database import get_connection


def hash_file(contents: bytes) -> str:
    """Generate a SHA-256 hash of the file contents."""
    return hashlib.sha256(contents).hexdigest()


def log_upload(
    upload_id: str,
    filename: str,
    file_hash: str,
    status: str,
    summary: dict,
    file_errors: list,
    contract: str = None,
) -> None:
    """Save one upload record to the upload_logs table."""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        INSERT INTO upload_logs (
            upload_id,
            filename,
            file_hash,
            uploaded_at,
            status,
            total_rows,
            valid_rows,
            rejected_rows,
            reject_rate,
            file_errors,
            contract
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        upload_id,
        filename,
        file_hash,
        datetime.now(timezone.utc).isoformat(),
        status,
        summary.get("total_rows"),
        summary.get("valid_rows"),
        summary.get("rejected_rows"),
        summary.get("reject_rate_pct"),
        json.dumps(file_errors),
        contract,
    ))

    conn.commit()
    conn.close()


def is_duplicate(file_hash: str) -> bool:
    """Check if a file with this hash has been uploaded before."""
    conn = get_connection()
    cursor = conn.cursor()

    row = cursor.execute(
        "SELECT upload_id FROM upload_logs WHERE file_hash = ? LIMIT 1",
        (file_hash,),
    ).fetchone()

    conn.close()
    return row is not None