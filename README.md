# DataGate

**A data ingestion gateway with contract validation.**

DataGate accepts CSV and Parquet files, checks every row against a YAML data contract, stores the good rows and the bad rows separately, keeps the original file untouched, and records every upload in an audit log. It was tested on the 3.07 million row NYC Yellow Taxi dataset (25,312 rows quarantined).

> **Status:** Proof of concept. It runs locally with a simulated S3 (Moto) and a local SQLite database.

For the full write-up (contract format, API reference, results, design decisions and limitations), see [DETAILED_DOCUMENTATION.md](DETAILED_DOCUMENTATION.md).

---

## Concepts demonstrated

- **Data contracts:** validation rules defined in YAML, separate from code
- **Schema and row-level validation:** file-level checks (missing columns, empty file) and row-level checks (types, ranges, allowed values, required values)
- **Quarantine (dead-letter) pattern:** bad rows are set aside with the reason they failed, not dropped
- **Data zones:** `raw/`, `validated/` and `quarantine/` areas in object storage
- **Object storage:** S3 access with boto3, tested locally using Moto
- **Idempotent ingestion:** duplicate files detected through a SHA-256 content hash
- **Audit logging:** every upload recorded in SQLite
- **REST API design** with FastAPI, and a Streamlit UI on top
- **Test isolation:** a temporary database and mocked cloud storage for every test

---

## Problem statement

Bad data that reaches a warehouse or a dashboard is expensive to find and fix later. A negative price, a missing email or a renamed column can quietly break reports downstream. In a typical ingestion setup:

- Files are accepted without any check, so errors are discovered late.
- When a file has a few bad rows, it is either rejected entirely or the bad rows disappear silently.
- There is no record of what was received, when, and what happened to it.
- The same file can be loaded twice without anyone noticing.
- Nobody can easily see *why* a record failed.

---

## Solution

DataGate acts as a gate in front of storage:

1. A file is uploaded through the API or the UI, together with a data contract (a saved one, or your own YAML file).
2. The original file is saved untouched in `raw/`.
3. Every row is validated against the contract.
4. Rows that pass go to `validated/`. Rows that fail go to `quarantine/`, each with a `reject_reason` column listing every rule it broke.
5. The upload is written to an audit log (ID, filename, hash, timestamp, status, row counts, contract).
6. Repeated files are refused unless explicitly forced.
7. Quarantined rows can be listed, inspected, filtered by reason and downloaded, so the source data can be fixed and sent again.

Each upload ends in one of three statuses: `accepted`, `accepted_with_rejects` or `file_rejected`.

---

## Demo

The screenshots below show DataGate validating the NYC Yellow Taxi trip data for January 2023 (3,066,766 rows) against the `yellow_taxi_trips` contract.

### 1. Upload and validation result

<img width="937" height="863" alt="Screenshot 2026-12-02 121541" src="https://github.com/user-attachments/assets/69e8b3ca-f7ae-4489-a466-792393d17a73" />


*Pick a data file (CSV or Parquet) and a contract: either a saved one from the dropdown or your own YAML file. After **Validate & Upload**, the summary cards show the status (`Partial` means some rows passed and some were quarantined), the total rows, and how many were valid and rejected.*

### 2. Rejection breakdown

<img width="852" height="857" alt="Screenshot 2026-12-02 121615" src="https://github.com/user-attachments/assets/c747dbee-f387-4394-bd94-8bff5efe274f" />

*Which rules caught the bad rows. There were 51,954 rule violations across 25,312 unique rejected rows (a 0.83% reject rate). The numbers differ because one row can break several rules, for example a negative `fare_amount` and a negative `total_amount` at the same time.*

### 3. Quarantine and rejected rows

<img width="997" height="547" alt="image" src="https://github.com/user-attachments/assets/8782ba3e-09e9-4e93-907e-ce333354738c" />

<img width="676" height="850" alt="Screenshot 2026-12-02 121646" src="https://github.com/user-attachments/assets/0b977901-e052-48d2-9aea-2a17750cc1f5" />


*Every upload that produced rejected rows appears in the **Quarantine** list, with its filename, upload time, status, row counts and contract. Clicking a row loads that upload's rejected rows below it, and the filter box searches the rejection reasons. Each rejected row keeps all its original columns plus a `reject_reason` column explaining which rules it broke. The table shows up to 1,000 rows per file.*


https://github.com/user-attachments/assets/88abe2aa-3d26-436f-8f83-efb181e298cf


---

## Architecture

### System overview

```mermaid
flowchart LR
    USER["User"] --> UI["Streamlit UI"]
    UI -->|"HTTP"| API["FastAPI service"]
    CONTRACTS["YAML contracts"] --> VAL["Validator"]
    API --> VAL
    API -->|"raw, validated, quarantine"| S3[("Object storage<br/>S3 via Moto")]
    API -->|"audit log"| DB[("SQLite")]
```

### Upload flow

```mermaid
flowchart TD
    CLIENT["UI or API client"] -->|"POST /upload"| API["FastAPI service"]
    API --> CHECKS{"Valid extension,<br/>size and readable?"}
    CHECKS -->|"no"| ERR["4xx error"]
    CHECKS -->|"yes"| HASH["SHA-256 file hash"]
    HASH --> DUP{"Seen before?"}
    DUP -->|"yes, no force"| CONFLICT["409 Conflict"]
    DUP -->|"no, or force=true"| RAW[("S3 raw/")]
    RAW --> VALIDATE["Validate against YAML contract"]
    VALIDATE -->|"rows that passed"| VALIDATED[("S3 validated/")]
    VALIDATE -->|"rows that failed + reject_reason"| QUARANTINE[("S3 quarantine/")]
    VALIDATE --> AUDIT[("SQLite upload_logs")]
    AUDIT --> RESPONSE["JSON validation report"]
```

### Storage layout

One UUID is created per upload and shared by every object it produces, so the original, valid and rejected data can always be linked together.

```text
datagate-raw/
├── raw/
│   └── <upload_id>_<original_filename>      untouched copy of the upload
├── validated/
│   └── <upload_id>.csv | .parquet           rows that passed every rule
└── quarantine/
    └── <upload_id>.csv | .parquet           rows that failed, plus reject_reason
```

---

## Tech stack

| Area | Tools |
|---|---|
| Language | Python 3.14 |
| API | [FastAPI](https://fastapi.tiangolo.com/), Uvicorn |
| UI | [Streamlit](https://streamlit.io/) |
| Data handling | [Pandas](https://pandas.pydata.org/), [PyArrow](https://arrow.apache.org/docs/python/) |
| Contracts | PyYAML |
| Object storage | [boto3](https://boto3.amazonaws.com/v1/documentation/api/latest/index.html) with [Moto](https://github.com/getmoto/moto) (simulated S3) |
| Audit log | [SQLite](https://www.sqlite.org/) |
| Testing | [pytest](https://docs.pytest.org/), HTTPX, Moto `mock_aws` |

---

## Getting started

### 1. Clone and install

Requires Python 3.14 (developed and tested on 3.14.7).

```bash
git clone https://github.com/Minnu-03/datagate.git
cd datagate

python -m venv .venv

# Windows (PowerShell)
.venv\Scripts\activate
# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt
```

### 2. Run

Start each of these in its own terminal, with the virtual environment activated in each:

```bash
# Terminal 1: simulated S3
moto_server -H 127.0.0.1 -p 5000

# Terminal 2: the API
uvicorn app.main:app --reload

# Terminal 3: the UI
streamlit run ui.py
```

| What | Address |
|---|---|
| UI | http://localhost:8501 |
| API docs (Swagger) | http://127.0.0.1:8000/docs |

The API creates the `datagate-raw` bucket and the `datagate.db` database automatically on startup.

### 3. Try it

**Main dataset: NYC Yellow Taxi trips, January 2023** 

1. Download it into the `data/` folder:

```bash
curl -L -o data/yellow_tripdata_2023-01.parquet https://d37ci6vzurychx.cloudfront.net/trip-data/yellow_tripdata_2023-01.parquet
```

On Windows PowerShell, use `curl.exe` instead of `curl`. If the link ever stops working, search for "NYC TLC trip record data" and download the January 2023 Yellow Taxi Parquet file.

2. Open the UI, upload the Parquet file, choose the saved contract `yellow_taxi_trips`, and click **Validate & Upload**.
3. Expected result: 3,066,766 total rows, 3,041,454 valid, 25,312 rejected (0.83%).
4. Scroll to **Quarantine**, click the row, and inspect the rejected rows.

**Custom contract example: e-commerce orders**

Upload `samples/ecommerce_orders.csv` as the data file and `samples/ecommerce_contract.yaml` as the contract. Expected result: 10 rows, 8 valid, 2 rejected.

### 4. Run the tests

```bash
pytest
```

27 tests (validator and API). Run them with the Moto server running.

---

## Future enhancements

1. Read the S3 endpoint, bucket and credentials from environment variables, so the same code can run against real AWS S3 or MinIO.
2. Add a Dockerfile and docker-compose.yml (API, UI and S3 in one command).
3. Add GitHub Actions to run the tests on every push.
4. Other databases. Move the audit log from SQLite to PostgreSQL, and load validated data into a warehouse or lakehouse such as PostgreSQL, Snowflake, BigQuery, Redshift, or Delta Lake / Apache Iceberg tables.
5. Partitioned storage (for example validated/dt=2026-12-01/) and SQL queries over validated Parquet with DuckDB or Amazon Athena.
More formats: JSON / NDJSON and Excel.
6. Larger files: validate in chunks (PyArrow batches, Polars or DuckDB) instead of loading the whole file.
7. Reprocessing: an endpoint to re-run validation on a raw file when the contract changes, and a way to resubmit corrected quarantine rows.
8. Orchestration with Airflow or Prefect for scheduled ingestion and replays.
9. Observability: metrics on reject rate per source and contract, and dashboards.
10. Streaming with kafka: DataGate today works on whole files (batch). A streaming version would work on individual records or micro-batches.
11. AI agent for quarantine triage: An agent that reads rejected rows and their `reject_reason`, groups the failures by pattern, and suggests the likely cause and fix, using DataGate's API (`/history`, `/quarantine`) as its tools. **Guardrail:** deterministic contract validation stays the source of truth. The agent only advises, a person approves every action, and it never writes directly to `raw/` or `validated/`.
