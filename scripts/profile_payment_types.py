
import pandas as pd

DATA_FILE = "data/yellow_tripdata_2023-01.parquet"

df = pd.read_parquet(DATA_FILE)

print("PAYMENT TYPE COUNTS (INCLUDING NULLS)")
print(df["payment_type"].value_counts(dropna=False).sort_index())

print("\nPAYMENT TYPE 0 - SAMPLE RECORDS")
print(
    df.loc[
        df["payment_type"] == 0,
        [
            "payment_type",
            "fare_amount",
            "total_amount",
            "tpep_pickup_datetime",
            "tpep_dropoff_datetime",
        ],
    ].head(10).to_string(index=False)
)

print("\nNULL PAYMENT TYPE COUNT")
print(df["payment_type"].isna().sum())

print("\nNULL PAYMENT TYPE - SAMPLE RECORDS")
print(
    df.loc[
        df["payment_type"].isna(),
        [
            "payment_type",
            "fare_amount",
            "total_amount",
            "tpep_pickup_datetime",
            "tpep_dropoff_datetime",
        ],
    ].head(10).to_string(index=False)
)
