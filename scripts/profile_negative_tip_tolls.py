import pandas as pd

df = pd.read_parquet("data/yellow_tripdata_2023-01.parquet")

for col in ["tip_amount", "tolls_amount"]:
    negative = df[df[col] < 0]

    print(f"\n{col}")
    print("Negative rows:", len(negative))
    print("Minimum value:", negative[col].min())

    print("\nSample records:")
    print(
        negative[
            [col, "fare_amount", "total_amount", "payment_type"]
        ].head(10).to_string(index=False)
    )