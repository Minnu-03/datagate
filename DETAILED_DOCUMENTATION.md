# DataGate: Detailed Documentation

**A data ingestion gateway with contract validation.** Upload a CSV or Parquet file, and DataGate checks every row against a YAML data contract, stores the good rows and the bad rows separately, keeps the original file untouched, and records every upload in an audit log.

> **Status:** Proof of concept. It runs locally, uses a simulated S3 (Moto) and a local SQLite database. See [Limitations](#limitations) and [Future enhancements](#future-enhancements).

---

## Table of contents

1. [The problem](#the-problem)
2. [Features](#features)
3. [Architecture](#architecture)
4. [How validation works](#how-validation-works)
5. [Tech stack](#tech-stack)
6. [Project structure](#project-structure)
7. [Getting started](#getting-started)
8. [Using the UI](#using-the-ui)
9. [API reference](#api-reference)
10. [Results on real data](#results-on-real-data)
11. [Testing](#testing)
12. [Design decisions](#design-decisions)
13. [Limitations](#limitations)
14. [Future enhancements](#future-enhancements)

---

## The problem

Bad data that reaches a warehouse or a dashboard is expensive to find and fix later. A single negative price, a missing email or a renamed column can quietly break reports downstream.

DataGate is a gate at the front door. Data is checked **before** it is accepted, and anything that fails is not thrown away: it is set aside in a **quarantine** area together with the reason it failed, so someone can investigate, fix the source, and send it again.

---

## Features

- **Upload CSV or Parquet** files (up to 50 MB) through a REST API or a Streamlit UI.
- **YAML data contracts** define the rules: column types, required values, minimum and maximum values, allowed values, required columns and whether extra columns are allowed.
- **Bring your own contract:** pick a saved contract or upload a YAML file together with the data.
- **Three outcomes** per upload: `accepted`, `accepted_with_rejects` or `file_rejected`.
- **Row-level quarantine:** rejected rows are saved with a `reject_reason` column. One row can break several rules, and all of them are listed.
- **Original file preserved** under `raw/`, so nothing is ever lost.
- **Audit log** (SQLite): every upload is recorded with its ID, filename, file hash, timestamp, status, row counts, reject rate and contract.
- **Duplicate detection:** the same file (by SHA-256 hash) is refused with `409 Conflict` unless you explicitly force it.
- **Quarantine management:** list quarantine files, inspect the rejected rows, filter them by reason, and download a quarantine file.
- **Upload status and history** endpoints.
- **Automated tests** for the validator and the API (27 tests).

---

## Architecture

### Write path: what happens when you upload a file

```mermaid
flowchart TD
    CLIENT["Streamlit UI / API client"] -->|"POST /upload"| API["FastAPI service"]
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

### Read path: how quarantine data is looked up

```mermaid
flowchart LR
    UI["Streamlit UI"] -->|"GET /quarantine"| API["FastAPI service"]
    API -->|"list objects under quarantine/"| S3[("S3 (Moto)")]
    API -->|"join on upload_id"| DB[("SQLite upload_logs")]
    UI -->|"GET /quarantine/:id?reason=..."| API
    API -->|"read the quarantine file"| S3
```

The quarantine list starts from **S3** (what files really exist) and is then enriched from **SQLite** (which upload produced each file, when, and with what result).

### Storage layout

One UUID is created per upload and shared by every object it produces, so the original, valid and rejected data can always be linked back together.

```text
datagate-raw/
├── raw/
│   └── <upload_id>_<original_filename>      untouched copy of the upload
├── validated/
│   └── <upload_id>.csv | .parquet           rows that passed every rule
└── quarantine/
    └── <upload_id>.csv | .parquet           rows that failed, plus reject_reason
```

- If every row is valid, no quarantine file is created.
- If every row is rejected, no validated file is created.
- If the whole file is rejected (for example a required column is missing), only `raw/` is written.
- Output files keep the format of the input (CSV in, CSV out; Parquet in, Parquet out).

### Components

| Component | File | Responsibility |
|---|---|---|
| API | `app/main.py` | Endpoints, upload flow, quarantine and history endpoints |
| Validator | `app/validator.py` | Loads contracts, runs file-level and row-level checks, builds the summary |
| Storage | `app/storage.py` | Upload, download and list objects in S3 |
| Audit | `app/audit.py` | File hashing, duplicate check, writing audit rows |
| Database | `app/database.py` | SQLite connection and the `upload_logs` table |
| UI | `ui.py` | Streamlit front end that calls the API |

### Audit table

SQLite table `upload_logs`:

| Column | Meaning |
|---|---|
| `upload_id` | UUID, primary key, shared with the S3 objects |
| `filename` | Original filename |
| `file_hash` | SHA-256 of the file contents (used for duplicate detection) |
| `uploaded_at` | UTC timestamp |
| `status` | `accepted`, `accepted_with_rejects` or `file_rejected` |
| `total_rows`, `valid_rows`, `rejected_rows` | Row counts |
| `reject_rate` | Percentage of rows rejected |
| `file_errors` | File-level errors, stored as JSON text |
| `contract` | Name of the contract that was used |

---

## How validation works

### Statuses

| Status | Meaning |
|---|---|
| `accepted` | Every row passed |
| `accepted_with_rejects` | Some rows passed, some were quarantined |
| `file_rejected` | The whole file failed a file-level check; nothing is split |

### File-level checks

- Missing required columns
- Unexpected columns (when the contract does not allow extra columns)
- Empty file

### Row-level checks

- Missing value (for columns marked `not_null: true` or `nullable: false`)
- Not a valid integer, float or datetime
- Not a whole number (for integer columns)
- Below `min` / above `max`
- Not one of the `allowed_values`
- Named cross-column **row rules** (for example, drop-off time must not be before pick-up time)

Every rejected row gets a `reject_reason` listing **all** the rules it broke, separated by semicolons, for example:

```text
quantity: below minimum 1; total_price: below minimum 0.01
```

### Contract example

Contracts are plain YAML files. This one is `samples/ecommerce_contract.yaml` (shortened):

```yaml
columns:
  order_id:
    type: integer
    min: 1
  customer_name:
    type: string
    not_null: true
  email:
    type: string
    not_null: true
  quantity:
    type: integer
    min: 1
  total_price:
    type: float
    min: 0.01
  order_date:
    type: datetime
  status:
    type: string
    allowed_values: [shipped, delivered, processing, cancelled]

file_rules:
  required_columns: [order_id, customer_name, email, quantity, total_price, order_date, status]
  allow_extra_columns: false

row_rules: []
```

| Key | Purpose |
|---|---|
| `columns.<name>.type` | `string`, `integer`, `float` or `datetime` |
| `not_null` / `nullable` | Whether a value is required |
| `min` / `max` | Numeric bounds |
| `allowed_values` | List of permitted values |
| `file_rules.required_columns` | Columns that must exist |
| `file_rules.allow_extra_columns` | Whether unknown columns are accepted |
| `row_rules` | Names of cross-column rules implemented in `validator.py` |

---

## Tech stack

| Area | Tools |
|---|---|
| Language | Python (developed and tested on 3.14) |
| API | FastAPI, Uvicorn |
| Data handling | Pandas, PyArrow |
| Contracts | PyYAML |
| Object storage | boto3 with [Moto](https://github.com/getmoto/moto) (simulated S3) |
| Audit log | SQLite |
| UI | Streamlit |
| Testing | pytest, HTTPX (FastAPI TestClient), Moto `mock_aws` |

---

## Project structure

```text
datagate/
├── app/
│   ├── __init__.py
│   ├── main.py          # FastAPI app and endpoints
│   ├── validator.py     # contract loading and validation
│   ├── storage.py       # S3 helpers
│   ├── audit.py         # hashing, duplicate check, audit logging
│   └── database.py      # SQLite connection and table setup
├── contracts/
│   └── yellow_taxi_trips.yaml
├── samples/
│   ├── yellow_tripdata_2023-01.parquet
│   ├── ecommerce_orders.csv
│   └── ecommerce_contract.yaml
├── tests/
│   ├── conftest.py      # temporary database + mocked S3 for every test
│   ├── test_api.py
│   └── test_validator.py
├── ui.py                # Streamlit UI
├── pytest.ini
├── requirements.txt
└── README.md
```

---

## Getting started

### Prerequisites

- Python 3.14 (developed and tested on 3.14.7)
- `pip`

### 1. Install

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

DataGate has three parts. Start each one in its **own terminal** (with the virtual environment activated in each):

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
| API docs (Swagger) | http://127.0.0.1:8000/docs |
| UI | http://localhost:8501 |

The API creates the `datagate-raw` bucket and the SQLite database (`datagate.db`) automatically on startup.

### 3. Try it

1. Open the UI.
2. Upload `samples/ecommerce_orders.csv` as the data file and `samples/ecommerce_contract.yaml` as the contract.
3. Click **Validate & Upload**. You should see 10 rows, 8 valid and 2 rejected.
4. Scroll to **Quarantine**, click the row, and see the two rejected rows with their reasons.
5. Type `email` into the filter box to see only the rows rejected for a missing email.

<img width="937" height="863" alt="Screenshot 2026-12-02 121541" src="https://github.com/user-attachments/assets/bc0f1792-0e54-4724-b639-fce074dde3b2" />

<img width="852" height="857" alt="Screenshot 2026-12-02 121615" src="https://github.com/user-attachments/assets/a59b4bb8-437e-4e3b-aa3a-f9a539792661" />

<img width="997" height="547" alt="Screenshot 2026-12-02 123232" src="https://github.com/user-attachments/assets/27fd4484-d5ab-43f7-8eda-0a34624bb734" />

<img width="676" height="850" alt="Screenshot 2026-12-02 121646" src="https://github.com/user-attachments/assets/97477a9b-608b-4020-b424-13b13b2d18f8" />


---

## Using the UI

- Upload a data file (CSV or Parquet), and either pick a **saved contract** or upload your own YAML contract.
- If the file was already uploaded, the UI asks whether to **upload anyway**.
- The results show status, row counts, reject rate, and which rules fired.
- The **Quarantine** section lists every quarantine file with its upload details. Click a row to load its rejected rows, and use the filter box to search the rejection reasons.

---

## API reference

Interactive docs are available at `/docs` while the API is running.

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/health` | Health check |
| `GET` | `/version` | Name and version |
| `GET` | `/contracts` | Names of the saved contracts |
| `POST` | `/upload` | Upload and validate a file |
| `GET` | `/upload/{upload_id}` | Audit record for one upload |
| `GET` | `/quarantine` | List quarantine files with their upload details |
| `GET` | `/quarantine/{upload_id}` | Rejected rows for one upload |
| `GET` | `/quarantine/{upload_id}/download` | Download the quarantine file |
| `GET` | `/history` | Recent uploads, newest first |

### `POST /upload`

| Parameter | Where | Default | Description |
|---|---|---|---|
| `file` | form data | required | CSV or Parquet file |
| `contract_file` | form data | none | Optional YAML contract (takes priority over `contract`) |
| `contract` | query | `yellow_taxi_trips` | Name of a saved contract in `contracts/` |
| `force` | query | `false` | Set to `true` to re-upload a duplicate file |

```bash
curl -X POST "http://127.0.0.1:8000/upload?force=true" \
  -F "file=@samples/ecommerce_orders.csv" \
  -F "contract_file=@samples/ecommerce_contract.yaml"
```

> On Windows PowerShell, use `curl.exe` instead of `curl`.

Response:

```json
{
  "upload_id": "78a98d1b-0f87-45b5-b8b0-0021419667ad",
  "filename": "ecommerce_orders.csv",
  "contract": "ecommerce_contract.yaml",
  "status": "accepted_with_rejects",
  "file_errors": [],
  "summary": {
    "total_rows": 10,
    "valid_rows": 8,
    "rejected_rows": 2,
    "reject_rate_pct": 20,
    "reasons": {
      "email: missing value": 1,
      "quantity: below minimum 1": 1,
      "total_price: below minimum 0.01": 1
    }
  }
}
```

The `reasons` counts can add up to more than `rejected_rows`, because one row can break several rules.

| Status | When |
|---|---|
| `400` | Missing filename, empty file, unreadable file, unknown contract name, or unparseable contract YAML |
| `409` | Duplicate file (same SHA-256 hash) and `force` is not set |
| `413` | File larger than 50 MB |
| `415` | Not a `.csv` or `.parquet` file |

The `contract` name must match a file in `contracts/`. Anything else, including path-like names such as `../x`, is refused.

### `GET /quarantine/{upload_id}`

| Parameter | Default | Description |
|---|---|---|
| `reason` | none | Case-insensitive text search inside `reject_reason`, for example `email` |
| `limit` | `100` | Maximum rows returned (1 to 1000) |

```bash
curl "http://127.0.0.1:8000/quarantine/<upload_id>?reason=quantity"
```

```json
{
  "upload_id": "78a98d1b-0f87-45b5-b8b0-0021419667ad",
  "filter": "quantity",
  "total_rejected": 1,
  "returned": 1,
  "rows": [
    {
      "order_id": 1007,
      "customer_name": "Ravi Kumar",
      "email": "ravi@gmail.com",
      "quantity": -1,
      "total_price": -3000.0,
      "reject_reason": "quantity: below minimum 1; total_price: below minimum 0.01"
    }
  ]
}
```

(Other columns are omitted here for brevity.)

### `GET /quarantine/{upload_id}/download`

Returns the full quarantine file as an attachment (`quarantine_<upload_id>.csv` or `.parquet`), including every rejected row and the `reject_reason` column.

### `GET /history`

Returns the most recent uploads (`limit`, default 20, maximum 200) with filename, timestamp, status, contract, row counts and reject rate.

---

## Results on real data

DataGate was run against the NYC Yellow Taxi trip records for January 2023 (3,066,766 rows, about 45 MB of Parquet) using the `yellow_taxi_trips` contract. The data file is not included in the repository because of its size.

| Metric | Result |
|---|---:|
| Total rows | 3,066,766 |
| Valid rows | 3,041,454 |
| Rejected rows | 25,312 |
| Reject rate | 0.83% |

Rule breakdown (counts overlap, because one row can break several rules):

| Rule | Violations |
|---|---:|
| `total_amount` below 0 | 25,204 |
| `fare_amount` below 0 | 25,049 |
| `tolls_amount` below 0 | 1,377 |
| `tip_amount` below 0 | 225 |
| `trip_distance` above 200 | 70 |
| `fare_amount` above 500 | 26 |
| drop-off before pick-up | 3 |

The contract deliberately does **not** set minimums on some surcharge columns. The dataset contains negative values there, and there was not enough evidence to call them invalid.

---

## Testing

```bash
pytest
```

The suite has 27 tests:

- **Validator tests (15):** clean data, negative values, multiple rule violations, allowed values, nullable and non-nullable columns, type conversion, summary arithmetic, missing and unexpected columns, empty files, unknown row rules.
- **API tests (12):** valid, invalid and missing-column uploads, unsupported file types, quarantine list, rejected rows, reason filter, unknown ID (404), download, history, a Parquet upload end to end, and the contract-name safety check.

`tests/conftest.py` gives every test its own **temporary SQLite database** and an **in-memory mocked S3** (Moto `mock_aws`), so tests never touch your real data and never affect each other.

> Tip: run the tests with the Moto server running. The app checks that the bucket exists when it is imported.

---

## Design decisions

- **Contract first.** Rules live in YAML, so they can be read and changed without touching code. Cross-column rules need logic, so they are named in the contract and implemented in `validator.py`.
- **Quarantine instead of rejecting or dropping.** A few bad rows should not block a whole file, and they should not disappear silently. Splitting the data keeps the good rows moving and keeps the bad rows, with reasons, for investigation. (In streaming systems this pattern is called a dead-letter queue.)
- **File-level and row-level checks are separate.** A missing column makes the entire file unusable, while a negative price only affects one row.
- **Store the original first.** The untouched file goes to `raw/` before any validation, so data can always be re-processed if the contract changes.
- **One shared UUID per upload.** Raw, validated and quarantine objects, and the audit row, can all be traced to each other.
- **Reasons live in the data.** `reject_reason` is a column in the quarantine file itself, so the file explains itself when it is downloaded.
- **SQLite for the audit log.** Moto's storage is in memory, so the audit trail needs somewhere that survives restarts. SQLite is built into Python, needs no server, and is easy to query with SQL.
- **Hash-based duplicate detection.** A SHA-256 hash of the contents identifies a repeated upload regardless of filename.
- **S3 first, database second, for quarantine listings.** Listing starts from the files that really exist, then adds audit details, so a missing file never appears as a ghost entry.

---

## Limitations

This is a proof of concept, and these are known gaps.

- **Simulated S3.** Moto keeps everything in memory. Restarting the Moto server loses all stored files, while SQLite still remembers the file hashes, so a re-upload shows a duplicate warning. Use `force=true`, or delete `datagate.db`, to start clean.
- **Local SQLite.** Fine for one user on one machine. It is not designed for several API servers writing at the same time.
- **No authentication.** Anyone who can reach the API can upload or read data.
- **Files are processed in memory.** The 50 MB limit exists because the whole file is loaded into a Pandas DataFrame.
- **One contract per upload,** and only CSV and Parquet are supported.
- **Duplicate detection ignores the contract.** The same file uploaded with a different contract is still treated as a duplicate unless `force=true` is used.
- **Fixed configuration.** The S3 endpoint, bucket name and the placeholder credentials are set in code. They are fake and only work with Moto.
- **No re-processing flow.** There is no "fix and resubmit" button for quarantined rows yet.
- **The UI shows at most 1,000 rejected rows** per file (the API maximum), even if more exist. The API reports the real total.
- **Local only.** There is no Docker setup, CI pipeline or hosted deployment yet.

---

## Future enhancements

The ideas below are **not built**. They are grouped by effort and sorted roughly in the order that would make sense.

### Near term: make it easier to run and safer

- Read the S3 endpoint, bucket and credentials from environment variables, so the same code can run against real AWS S3 or MinIO.
- Add a `Dockerfile` and `docker-compose.yml` (API, UI and S3 in one command).
- Add GitHub Actions to run the tests on every push.
- Add API-key authentication and rate limiting.
- Manage contracts through the API: save, list, version and validate a contract before using it.
- Show "showing N of M rows" and paginate in the UI, and add a history page.
- Send a Slack or email alert when a reject rate crosses a threshold.

### Mid term: expand the data platform

- **Other databases.** Move the audit log from SQLite to **PostgreSQL**, and load validated data into a warehouse or lakehouse such as PostgreSQL, Snowflake, BigQuery, Redshift, or Delta Lake / Apache Iceberg tables.
- **Partitioned storage** (for example `validated/dt=2026-12-01/`) and SQL queries over validated Parquet with DuckDB or Amazon Athena.
- **More formats:** JSON / NDJSON and Excel.
- **Larger files:** validate in chunks (PyArrow batches, Polars or DuckDB) instead of loading the whole file.
- **Reprocessing:** an endpoint to re-run validation on a raw file when the contract changes, and a way to resubmit corrected quarantine rows.
- **Orchestration** with Airflow or Prefect for scheduled ingestion and replays.
- **Observability:** metrics on reject rate per source and contract, and dashboards.

### Streaming with Kafka

DataGate today works on whole files (batch). A streaming version would work on individual records or micro-batches:

```text
producers --> Kafka topic: raw events
                   |
                   v
            validation consumer  (same YAML contract)
              |              |
              v              v
   topic: validated    topic: quarantine
   (to a sink such       (dead-letter topic with
    or warehouse)         reject_reason in the message)
```

- The **quarantine zone becomes a dead-letter topic**, which is the same idea in a streaming system.
- Audit information can come from consumer offsets plus counters.
- The validator would need a small refactor to validate one record or one small batch at a time.
- A schema registry (Avro or Protobuf) would complement the YAML contracts by enforcing structure at the producer.
- The same approach works with other messaging systems: Amazon SQS or Kinesis, Google Pub/Sub, or S3 event notifications that trigger validation when a file lands.

### AI and agents

DataGate already produces what an agent needs: machine-readable rejection reasons, an audit history, and a clean API. Possible uses, with a human always in the loop:

1. **Quarantine triage agent.** Reads a quarantine file, groups failures by pattern, explains the likely root cause, and suggests a fix for the source system.
2. **Contract-drafting agent.** Looks at a sample file and proposes a YAML contract for review. The `infer_contract()` function in `validator.py` is a starting point.
3. **Natural-language audit questions.** "Which uploads this week had more than 5% rejects?" answered by an agent calling `/history` and `/quarantine` as tools.
4. **Drift and anomaly detection.** Flags a sudden change in reject rate, a new category value, or a shifted column distribution for a source.
5. **Assisted remediation.** Proposes corrected values and writes the fixed file to a **separate** location, then resubmits it through `/upload` after a person approves it.

**Guardrail:** the deterministic contract validation stays the single source of truth. An AI component may advise and draft, but it should never write directly to `raw/` or `validated/`, and every action should appear in the audit log.

### Suggested order

Environment configuration, Docker, CI, PostgreSQL for the audit log, a re-process endpoint, then a Kafka variant, then the AI triage agent.

---

## Concepts this project demonstrates

Data contracts, schema and row-level validation, the quarantine (dead-letter) pattern, raw / validated / quarantine storage zones, object storage layout, idempotent ingestion through content hashing, audit logging, REST API design, and test isolation with a temporary database and mocked cloud storage.
