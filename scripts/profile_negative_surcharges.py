import pandas as pd

df = pd.read_parquet("data/yellow_tripdata_2023-01.parquet")

columns = [
    "mta_tax",
    "improvement_surcharge",
    "congestion_surcharge",
    "airport_fee",
]

for col in columns:
    unusual = df[(df[col] < 0) & (df["fare_amount"] >= 0)]

    print(f"\n{col}:")
    print(
        unusual[
            [col, "fare_amount", "total_amount", "payment_type"]
        ].head(10).to_string(index=False)
    )

