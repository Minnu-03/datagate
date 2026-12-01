
import pandas as pd

df = pd.read_parquet("data/yellow_tripdata_2023-01.parquet")

# Basic dataset information
print("Rows:", len(df))
print("\nColumn data types:")
print(df.dtypes)

# Minimum and maximum values
print("\nMinimum and maximum values:")
print(df.describe().T[["min", "max"]])

# Missing values per column
print("\nMissing values per column:")
print(df.isna().sum())

# Identify rows with missing airport_fee
missing_airport = df[df["airport_fee"].isna()]

# Display examples
print("\nMissing-value examples:")
print(
    missing_airport[
        ["VendorID", "PULocationID", "DOLocationID",
         "airport_fee", "congestion_surcharge"]
    ].head(10).to_string(index=False)
)

# Missing values by VendorID
print("\nMissing values by VendorID:")
print(missing_airport["VendorID"].value_counts(dropna=False))

# Check whether surcharge columns are missing together
print("\nMissing surcharge combinations:")
print(
    df[["airport_fee", "congestion_surcharge"]]
    .isna()
    .value_counts()
)

# Check missing values across other columns
print("\nMissing values in related columns:")
columns_to_check = [
    "passenger_count",
    "RatecodeID",
    "store_and_fwd_flag",
    "congestion_surcharge",
    "airport_fee"
]
print(df[columns_to_check].isna().sum())

# Find the first and last missing row indexes
print("\nMissing row index range:")
print("First missing index:", missing_airport.index.min())
print("Last missing index:", missing_airport.index.max())
print("Number of missing rows:", len(missing_airport))

# Check whether missing rows form one continuous block
expected_indexes = pd.RangeIndex(
    missing_airport.index.min(),
    missing_airport.index.max() + 1
)

print(
    "Are missing rows continuous?",
    missing_airport.index.equals(expected_indexes)
)

# Check missing surcharge rows by pickup date
print("\nMissing surcharge rows by pickup date:")
print(
    missing_airport["tpep_pickup_datetime"]
    .dt.date
    .value_counts()
    .sort_index()
)


# Verify whether all five columns are missing in exactly the same rows

columns_to_check = [
    "passenger_count",
    "RatecodeID",
    "store_and_fwd_flag",
    "congestion_surcharge",
    "airport_fee"
]

missing_masks = df[columns_to_check].isna()

print("\nDo all five columns have missing values in exactly the same rows?")
print(missing_masks.nunique(axis=1).value_counts())

print("\nAre all five missing in the final 71,743 rows?")
print(missing_masks.tail(71743).all().all())