import json
from io import BytesIO
from pathlib import Path
from uuid import uuid4

import boto3
import pandas as pd
import yaml
from botocore.exceptions import ClientError
from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.responses import Response
from typing import Optional

from app.audit import hash_file, is_duplicate, log_upload
from app.database import get_connection, init_db
from app.storage import (
    download_bytes,
    list_objects,
    upload_bytes,
    upload_dataframe,
    S3_ENDPOINT,
    BUCKET_NAME,
)
from app.validator import load_contract, validate

app = FastAPI(
    title="datagate",
    description="Data ingestion gateway with contract validation",
)

# ── startup ───────────────────────────────────────────────────────────────────
init_db()


def _ensure_bucket():
    try:
        s3 = boto3.client(
            "s3",
            endpoint_url=S3_ENDPOINT,
            aws_access_key_id="testing",
            aws_secret_access_key="testing",
            region_name="us-east-1",
        )
        s3.create_bucket(Bucket=BUCKET_NAME)
    except ClientError:
        pass


_ensure_bucket()

# ── config ────────────────────────────────────────────────────────────────────
BASE_DIR = Path(__file__).resolve().parent.parent
CONTRACTS_DIR = BASE_DIR / "contracts"
MAX_FILE_SIZE = 50 * 1024 * 1024
ALLOWED_EXTENSIONS = {".csv", ".parquet"}


# ── basic endpoints ───────────────────────────────────────────────────────────
@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/version")
def version():
    return {"name": "datagate", "version": "0.1.0"}


@app.get("/contracts")
def list_contracts():
    available = [f.stem for f in CONTRACTS_DIR.glob("*.yaml")]
    return {"contracts": available}


# ── upload status ─────────────────────────────────────────────────────────────
@app.get("/upload/{upload_id}")
def get_upload_status(upload_id: str):
    conn = get_connection()
    row = conn.execute(
        "SELECT * FROM upload_logs WHERE upload_id = ?",
        (upload_id,),
    ).fetchone()
    conn.close()
    if row is None:
        raise HTTPException(status_code=404, detail="Upload ID not found")
    return dict(row)


# ── quarantine: list all files ────────────────────────────────────────────────
@app.get("/quarantine")
def list_quarantine():
    """List every quarantine file with its audit metadata."""
    objects = list_objects("quarantine/")

    conn = get_connection()
    items = []
    for obj in objects:
        name = obj["key"].split("/", 1)[1]           # "<upload_id>.csv"
        upload_id = name.rsplit(".", 1)[0]
        file_format = name.rsplit(".", 1)[1] if "." in name else "unknown"

        row = conn.execute(
            """
            SELECT filename, uploaded_at, status, contract,
                   total_rows, valid_rows, rejected_rows, reject_rate
            FROM upload_logs WHERE upload_id = ?
            """,
            (upload_id,),
        ).fetchone()

        item = {
            "upload_id": upload_id,
            "format": file_format,
            "size_bytes": obj["size"],
            "last_modified": obj["last_modified"],
        }
        if row:
            item.update(dict(row))
        else:
            item["note"] = "No audit record found"
        items.append(item)

    conn.close()
    return {"count": len(items), "quarantine_files": items}


# ── quarantine: inspect rejected rows ────────────────────────────────────────
@app.get("/quarantine/{file_id}")
def get_quarantine_records(
    file_id: str,
    reason: Optional[str] = Query(
        default=None,
        description="Filter rows whose reject_reason contains this text. E.g. 'email' or 'quantity'",
    ),
    limit: int = Query(default=100, ge=1, le=1000, description="Max rows to return"),
):
    """
    Retrieve rejected rows for a given upload ID.

    - **reason**: optional filter — returns only rows whose reject_reason contains this string.
    - **limit**: max rows returned (default 100, max 1000).
    """
    matches = list_objects(f"quarantine/{file_id}.")
    if not matches:
        raise HTTPException(
            status_code=404,
            detail=f"No quarantine file found for upload ID '{file_id}'",
        )

    key = matches[0]["key"]
    file_format = key.rsplit(".", 1)[1]

    data = download_bytes(key)
    if file_format == "csv":
        df = pd.read_csv(BytesIO(data))
    else:
        df = pd.read_parquet(BytesIO(data))

    # optional reason filter
    if reason:
        mask = df["reject_reason"].str.contains(reason, case=False, na=False, regex=False)
        df = df[mask]
        if df.empty:
            return {
                "upload_id": file_id,
                "filter": reason,
                "total_matched": 0,
                "rows": [],
                "note": f"No rows matched reason filter '{reason}'",
            }

    total_matched = len(df)
    rows = json.loads(df.head(limit).to_json(orient="records", date_format="iso"))

    return {
        "upload_id": file_id,
        "filter": reason,
        "total_rejected": total_matched,
        "returned": len(rows),
        "rows": rows,
    }


# ── quarantine: download the full CSV ────────────────────────────────────────
@app.get("/quarantine/{file_id}/download")
def download_quarantine(file_id: str):
    """
    Download the full quarantine CSV for a given upload ID.
    Contains all rejected rows with their reject_reason column.
    """
    matches = list_objects(f"quarantine/{file_id}.")
    if not matches:
        raise HTTPException(
            status_code=404,
            detail=f"No quarantine file found for upload ID '{file_id}'",
        )

    key = matches[0]["key"]
    file_format = key.rsplit(".", 1)[1]
    data = download_bytes(key)

    media_type = "text/csv" if file_format == "csv" else "application/octet-stream"
    filename = f"quarantine_{file_id}.{file_format}"

    return Response(
        content=data,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ── upload history ────────────────────────────────────────────────────────────
@app.get("/history")
def upload_history(
    limit: int = Query(default=20, ge=1, le=200, description="Number of recent uploads to return"),
):
    """Return recent upload history with full audit info, newest first."""
    conn = get_connection()
    rows = conn.execute(
        """
        SELECT upload_id, filename, uploaded_at, status, contract,
               total_rows, valid_rows, rejected_rows, reject_rate, file_errors
        FROM upload_logs
        ORDER BY uploaded_at DESC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()
    conn.close()
    return {"count": len(rows), "uploads": [dict(r) for r in rows]}


# ── upload ────────────────────────────────────────────────────────────────────
@app.post("/upload")
async def upload_file(
    file: UploadFile = File(...),
    contract_file: Optional[UploadFile] = File(
        default=None,
        description="Optional YAML contract file",
    ),
    contract: str = Query(
        default="yellow_taxi_trips",
        description="Named contract (ignored if contract_file is uploaded)",
    ),
    force: bool = Query(
        default=False,
        description="Set to true to re-upload a duplicate file",
    ),
):
    # 1. extension check
    if not file.filename:
        raise HTTPException(status_code=400, detail="Filename is missing")
    extension = Path(file.filename).suffix.lower()
    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=415, detail="Only CSV and Parquet files are supported")

    # 2. resolve contract
    if contract_file is not None:
        contract_bytes = await contract_file.read()
        try:
            loaded_contract = yaml.safe_load(contract_bytes)
        except Exception:
            raise HTTPException(status_code=400, detail="Could not parse uploaded contract YAML.")
        contract_name = contract_file.filename
    else:
        available = [f.stem for f in CONTRACTS_DIR.glob("*.yaml")]
        if contract not in available:
            raise HTTPException(
                status_code=400,
                detail=f"Contract '{contract}' not found. Available: {available}",
            )
        loaded_contract = load_contract(CONTRACTS_DIR / f"{contract}.yaml")
        contract_name = contract

    # 3. read contents
    contents = await file.read(MAX_FILE_SIZE + 1)
    if len(contents) > MAX_FILE_SIZE:
        raise HTTPException(status_code=413, detail="File exceeds the 50 MB size limit")
    if not contents:
        raise HTTPException(status_code=400, detail="Uploaded file is empty")

    # 4. parse
    try:
        if extension == ".csv":
            df = pd.read_csv(BytesIO(contents))
        else:
            df = pd.read_parquet(BytesIO(contents))
    except Exception:
        raise HTTPException(status_code=400, detail="Unable to read uploaded file.")

    # 5. duplicate check
    file_hash = hash_file(contents)
    if is_duplicate(file_hash) and not force:
        raise HTTPException(
            status_code=409,
            detail="Duplicate file — this file has already been uploaded before.",
        )

    # 6. store raw
    file_id = str(uuid4())
    upload_bytes(contents, f"raw/{file_id}_{file.filename}")

    # 7. validate
    result = validate(df, loaded_contract)

    # 8. store valid + quarantine
    output_format = extension.lstrip(".")
    if not result.valid.empty:
        upload_dataframe(result.valid, f"validated/{file_id}.{output_format}", output_format)
    if not result.rejected.empty:
        upload_dataframe(result.rejected, f"quarantine/{file_id}.{output_format}", output_format)

    # 9. audit log
    log_upload(
        upload_id=file_id,
        filename=file.filename,
        file_hash=file_hash,
        status=result.status,
        summary=result.summary,
        file_errors=result.file_errors,
        contract=contract_name,
    )

    # 10. response
    return {
        "upload_id": file_id,
        "filename": file.filename,
        "contract": contract_name,
        "status": result.status,
        "file_errors": result.file_errors,
        "summary": result.summary,
    }