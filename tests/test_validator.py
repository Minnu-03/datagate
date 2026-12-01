from pathlib import Path

import pandas as pd
import pytest

from app.validator import load_contract, validate

CONTRACT_PATH = Path(__file__).resolve().parent.parent / "contracts" / "yellow_taxi_trips.yaml"


@pytest.fixture
def contract():
    return load_contract(CONTRACT_PATH)


def good_row(**overrides):
    """One valid taxi trip. Tests change one field at a time to break one rule."""
    row = {
        "VendorID": 1,
        "tpep_pickup_datetime": pd.Timestamp("2023-01-01 08:00:00"),
        "tpep_dropoff_datetime": pd.Timestamp("2023-01-01 08:20:00"),
        "passenger_count": 1,
        "trip_distance": 3.5,
        "RatecodeID": 1,
        "store_and_fwd_flag": "N",
        "PULocationID": 142,
        "DOLocationID": 79,
        "payment_type": 1,
        "fare_amount": 15.0,
        "extra": 0.5,
        "mta_tax": 0.5,
        "tip_amount": 2.0,
        "tolls_amount": 0.0,
        "improvement_surcharge": 1.0,
        "total_amount": 19.0,
        "congestion_surcharge": 2.5,
        "airport_fee": 0.0,
    }
    row.update(overrides)
    return row


def make_df(*rows):
    return pd.DataFrame(list(rows))


# ---------------------------------------------------------------- row level
def test_clean_data_is_fully_accepted(contract):
    result = validate(make_df(good_row(), good_row()), contract)
    assert result.status == "accepted"
    assert len(result.valid) == 2
    assert len(result.rejected) == 0


def test_negative_fare_is_rejected_with_reason(contract):
    result = validate(make_df(good_row(), good_row(fare_amount=-5.0)), contract)
    assert result.status == "accepted_with_rejects"
    assert len(result.valid) == 1
    assert len(result.rejected) == 1
    assert "fare_amount: below minimum 0" in result.rejected.iloc[0]["reject_reason"]


def test_one_row_can_break_several_rules(contract):
    bad = good_row(fare_amount=-5.0, trip_distance=999.0)
    result = validate(make_df(bad), contract)
    reason = result.rejected.iloc[0]["reject_reason"]
    assert "fare_amount: below minimum 0" in reason
    assert "trip_distance: above maximum 200" in reason


def test_dropoff_before_pickup_is_rejected(contract):
    bad = good_row(
        tpep_pickup_datetime=pd.Timestamp("2023-01-01 09:00:00"),
        tpep_dropoff_datetime=pd.Timestamp("2023-01-01 08:00:00"),
    )
    result = validate(make_df(bad), contract)
    assert "row rule: dropoff_not_before_pickup" in result.rejected.iloc[0]["reject_reason"]


def test_values_outside_allowed_list_are_rejected(contract):
    result = validate(make_df(good_row(payment_type=9), good_row(RatecodeID=7)), contract)
    assert len(result.rejected) == 2
    reasons = " | ".join(result.rejected["reject_reason"])
    assert "payment_type: not an allowed value" in reasons
    assert "RatecodeID: not an allowed value" in reasons


def test_nullable_columns_may_be_empty(contract):
    # Mirrors the real January 2023 data, where the last 71,743 rows have these empty.
    row = good_row(
        passenger_count=None, RatecodeID=None, store_and_fwd_flag=None,
        congestion_surcharge=None, airport_fee=None,
    )
    result = validate(make_df(row), contract)
    assert result.status == "accepted"


def test_empty_value_in_non_nullable_column_is_rejected(contract):
    result = validate(make_df(good_row(fare_amount=None)), contract)
    assert "fare_amount: missing value" in result.rejected.iloc[0]["reject_reason"]


def test_fraction_in_integer_column_is_rejected(contract):
    result = validate(make_df(good_row(passenger_count=1.5)), contract)
    assert "passenger_count: not a whole number" in result.rejected.iloc[0]["reject_reason"]


def test_text_values_from_a_csv_are_converted_and_checked(contract):
    # A CSV upload gives us text, not numbers. Good text converts; junk is rejected.
    df = make_df(good_row(), good_row(fare_amount="abc"), good_row(fare_amount="12.5"))
    df["fare_amount"] = df["fare_amount"].astype(str)
    df["tpep_pickup_datetime"] = df["tpep_pickup_datetime"].astype(str)
    df["tpep_dropoff_datetime"] = df["tpep_dropoff_datetime"].astype(str)
    result = validate(df, contract)
    assert len(result.valid) == 2
    assert len(result.rejected) == 1
    assert "fare_amount: not a valid float" in result.rejected.iloc[0]["reject_reason"]


def test_summary_numbers_add_up(contract):
    df = make_df(good_row(), good_row(fare_amount=-1.0), good_row(fare_amount=-2.0), good_row())
    result = validate(df, contract)
    s = result.summary
    assert s["total_rows"] == 4
    assert s["valid_rows"] == 2
    assert s["rejected_rows"] == 2
    assert s["reject_rate_pct"] == 50.0
    assert s["reasons"]["fare_amount: below minimum 0"] == 2


def test_rejected_rows_keep_their_row_number(contract):
    df = make_df(good_row(), good_row(), good_row(fare_amount=-1.0))
    result = validate(df, contract)
    assert list(result.rejected.index) == [2]


# --------------------------------------------------------------- file level
def test_missing_required_column_rejects_whole_file(contract):
    df = make_df(good_row()).drop(columns=["fare_amount"])
    result = validate(df, contract)
    assert result.status == "file_rejected"
    assert "fare_amount" in result.file_errors[0]
    assert len(result.valid) == 0


def test_unexpected_column_rejects_whole_file(contract):
    df = make_df(good_row())
    df["surprise"] = 1
    result = validate(df, contract)
    assert result.status == "file_rejected"
    assert "surprise" in result.file_errors[0]


def test_empty_file_is_rejected(contract):
    df = make_df(good_row()).iloc[0:0]
    result = validate(df, contract)
    assert result.status == "file_rejected"
    assert "no rows" in result.file_errors[0]


def test_unknown_row_rule_in_contract_raises(contract):
    contract["row_rules"] = [{"name": "does_not_exist"}]
    with pytest.raises(ValueError):
        validate(make_df(good_row()), contract) 


