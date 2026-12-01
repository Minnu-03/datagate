import pandas as pd

df = pd.read_parquet("data/yellow_tripdata_2023-01.parquet")

for col in ["VendorID", "RatecodeID", "payment_type", "store_and_fwd_flag"]:
    print(col)
    print(df[col].value_counts(dropna=False).sort_index())
    print()

missing = df.index[df["airport_fee"].isna()]
print("Missing block:", missing.min(), "to", missing.max())
print("Rows in block:", len(missing))
print("Contiguous:", missing.max() - missing.min() + 1 == len(missing))
print("Total rows in file:", len(df))