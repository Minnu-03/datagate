"""
Defect Injection Script
Generates fresh CSV test files with controlled good and bad data.
Run this before produce.py --generated
"""

import uuid
import csv
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
RUN_ID = str(uuid.uuid4())[:8]
UNIQUE_LOC = (int(RUN_ID[:4], 16) % 200) + 1  # gives a number 1-200

FIELDNAMES = [
    "VendorID", "tpep_pickup_datetime", "tpep_dropoff_datetime",
    "passenger_count", "trip_distance", "RatecodeID",
    "store_and_fwd_flag", "PULocationID", "DOLocationID",
    "payment_type", "fare_amount", "extra", "mta_tax",
    "tip_amount", "tolls_amount", "improvement_surcharge",
    "total_amount", "congestion_surcharge", "airport_fee",
]

BASE_ROW = {
    "VendorID": 1,
    "tpep_pickup_datetime": "2023-06-15 10:00:00",
    "tpep_dropoff_datetime": "2023-06-15 10:30:00",
    "passenger_count": 1,
    "trip_distance": 5.2,
    "RatecodeID": 1,
    "store_and_fwd_flag": "N",
    "PULocationID": UNIQUE_LOC,   # unique per run — changes the file hash
    "DOLocationID": 200,
    "payment_type": 1,
    "fare_amount": 15.0,
    "extra": 0.5,
    "mta_tax": 0.5,
    "tip_amount": 2.0,
    "tolls_amount": 0.0,
    "improvement_surcharge": 0.3,
    "total_amount": 18.3,
    "congestion_surcharge": 2.5,
    "airport_fee": 0.0,
}


def write_csv(filepath: Path, rows: list) -> None:
    with open(filepath, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDNAMES)
        writer.writeheader()
        writer.writerows(rows)
    print(f"Created: {filepath.name}")


def make_clean_file() -> Path:
    rows = [{**BASE_ROW}]
    path = DATA_DIR / f"clean_{RUN_ID}.csv"
    write_csv(path, rows)
    return path


def make_defective_file() -> Path:
    rows = [
        # Row 1: valid
        {**BASE_ROW},
        # Row 2: negative fare — defect
        {**BASE_ROW, "fare_amount": -10.0, "total_amount": -10.0},
        # Row 3: trip distance too high — defect
        {**BASE_ROW, "trip_distance": 999.0},
        # Row 4: dropoff before pickup — defect
        {**BASE_ROW,
         "tpep_pickup_datetime": "2023-06-15 10:30:00",
         "tpep_dropoff_datetime": "2023-06-15 09:00:00"},
        # Row 5: valid
        {**BASE_ROW},
    ]
    path = DATA_DIR / f"defective_{RUN_ID}.csv"
    write_csv(path, rows)
    return path


if __name__ == "__main__":
    print(f"Run ID: {RUN_ID}")
    print(f"Unique location ID: {UNIQUE_LOC}")
    print("Generating test files...\n")

    clean = make_clean_file()
    defective = make_defective_file()

    print(f"\nFiles ready:")
    print(f"  Clean     → {clean.name}")
    print(f"  Defective → {defective.name}")
    print("\nNow run: python scripts/produce.py --generated")