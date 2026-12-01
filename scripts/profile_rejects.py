import pandas as pd

df = pd.read_parquet("data/yellow_tripdata_2023-01.parquet")
rejected = pd.read_csv("data/rejected_rows.csv", index_col="row_number")

# Rows rejected because an amount column was negative
negative = rejected[rejected["reject_reason"].str.contains("below minimum", regex=False)]

summary = pd.DataFrame({
    "rows_in_file": df["payment_type"].value_counts(),
    "rejected_for_negative": negative["payment_type"].value_counts(),
}).fillna(0).astype(int)
summary["pct_of_that_type"] = (
    100 * summary["rejected_for_negative"] / summary["rows_in_file"]
).round(1)

print("Rows rejected for a negative amount:", len(negative))
print("\nBy payment_type:")
print(summary.sort_index())