import time
from pathlib import Path

import pandas as pd

from app.validator import load_contract, validate

DATA_FILE = "data/yellow_tripdata_2023-01.parquet"
CONTRACT_FILE = "contracts/yellow_taxi_trips.yaml"
REJECTED_OUT = Path("data/rejected_rows.csv")

contract = load_contract(CONTRACT_FILE)
df = pd.read_parquet(DATA_FILE)

start = time.time()
result = validate(df, contract)
elapsed = time.time() - start

print("Status:", result.status)
if result.file_errors:
    print("File errors:", result.file_errors)
else:
    s = result.summary
    print(f"Total rows:    {s['total_rows']:,}")
    print(f"Valid rows:    {s['valid_rows']:,}")
    print(f"Rejected rows: {s['rejected_rows']:,} ({s['reject_rate_pct']}%)")
    print(f"Validation took {elapsed:.1f} seconds")

    print("\nRule breakdown (a row can break more than one rule):")
    for reason, count in s["reasons"].items():
        print(f"  {count:>9,}  {reason}")

    result.rejected.to_csv(REJECTED_OUT, index=True, index_label="row_number")
    print(f"\nAll rejected rows saved to {REJECTED_OUT}")
    print("\nFirst 5 rejected rows:")
    print(result.rejected[["fare_amount", "trip_distance", "reject_reason"]].head(5).to_string())