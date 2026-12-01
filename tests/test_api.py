
from fastapi.testclient import TestClient
from io import BytesIO, StringIO
import pandas as pd
from app.storage import list_objects
from app.main import app

client = TestClient(app)

SAMPLE_CSV = """VendorID,tpep_pickup_datetime,tpep_dropoff_datetime,passenger_count,trip_distance,RatecodeID,store_and_fwd_flag,PULocationID,DOLocationID,payment_type,fare_amount,extra,mta_tax,tip_amount,tolls_amount,improvement_surcharge,total_amount,congestion_surcharge,airport_fee
1,2023-01-17 08:20:10,2023-01-17 08:35:10,1,2.5,1,N,100,200,1,15.0,0.5,0.5,3.0,0.0,1.0,20.0,2.5,0.0
"""


def test_upload_valid_csv():
    response = client.post(
        "/upload",
        files={"file": ("test.csv", SAMPLE_CSV, "text/csv")},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "accepted"
    assert response.json()["summary"]["valid_rows"] == 1


def test_upload_invalid_csv():
    invalid_csv = SAMPLE_CSV.replace("15.0", "-15.0").replace("20.0", "-20.0")

    response = client.post(
        "/upload",
        files={"file": ("invalid.csv", invalid_csv, "text/csv")},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "accepted_with_rejects"
    assert response.json()["summary"]["rejected_rows"] == 1


def test_upload_missing_column():
    missing_column_csv = SAMPLE_CSV.replace(",airport_fee", "")

    response = client.post(
        "/upload",
        files={"file": ("missing.csv", missing_column_csv, "text/csv")},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "file_rejected"
    assert "airport_fee" in response.json()["file_errors"][0]


def test_upload_unsupported_file_type():
    response = client.post(
        "/upload",
        files={"file": ("test.txt", "some text", "text/plain")},
    )

    assert response.status_code == 415


def test_quarantine_list_includes_new_upload():
    invalid_csv = SAMPLE_CSV.replace("15.0", "-15.0").replace("20.0", "-20.0")
    upload = client.post(
        "/upload",
        files={"file": ("invalid.csv", invalid_csv, "text/csv")},
    )
    upload_id = upload.json()["upload_id"]

    response = client.get("/quarantine")

    assert response.status_code == 200
    files = response.json()["quarantine_files"]
    match = [f for f in files if f["upload_id"] == upload_id]
    assert len(match) == 1
    assert match[0]["filename"] == "invalid.csv"
    assert match[0]["rejected_rows"] == 1


def _upload_invalid_csv():
    invalid_csv = SAMPLE_CSV.replace("15.0", "-15.0").replace("20.0", "-20.0")
    response = client.post(
        "/upload",
        files={"file": ("invalid.csv", invalid_csv, "text/csv")},
    )
    return response.json()["upload_id"]


def test_quarantine_rows_include_reject_reason():
    upload_id = _upload_invalid_csv()

    response = client.get(f"/quarantine/{upload_id}")

    assert response.status_code == 200
    body = response.json()
    assert body["total_rejected"] == 1
    assert "fare_amount" in body["rows"][0]["reject_reason"]


def test_quarantine_reason_filter():
    upload_id = _upload_invalid_csv()

    match = client.get(f"/quarantine/{upload_id}", params={"reason": "FARE_AMOUNT"})
    assert match.status_code == 200
    assert len(match.json()["rows"]) == 1

    no_match = client.get(f"/quarantine/{upload_id}", params={"reason": "zzz"})
    assert no_match.status_code == 200
    assert no_match.json()["rows"] == []


def test_quarantine_unknown_id_returns_404():
    response = client.get("/quarantine/does-not-exist")

    assert response.status_code == 404


def test_quarantine_download_returns_csv_file():
    upload_id = _upload_invalid_csv()

    response = client.get(f"/quarantine/{upload_id}/download")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert f"quarantine_{upload_id}.csv" in response.headers["content-disposition"]
    assert "reject_reason" in response.text.splitlines()[0]


def test_history_records_upload_details():
    upload_id = _upload_invalid_csv()

    response = client.get("/history")

    assert response.status_code == 200
    latest = response.json()["uploads"][0]
    assert latest["upload_id"] == upload_id
    assert latest["filename"] == "invalid.csv"
    assert latest["status"] == "accepted_with_rejects"
    assert latest["contract"] == "yellow_taxi_trips"
    assert latest["rejected_rows"] == 1
    assert latest["reject_rate"] == 100



def test_parquet_upload_end_to_end():
    good = pd.read_csv(StringIO(SAMPLE_CSV))
    bad = good.copy()
    bad["fare_amount"] = -15.0
    bad["total_amount"] = -20.0
    parquet_df = pd.concat([good, bad], ignore_index=True)

    buffer = BytesIO()
    parquet_df.to_parquet(buffer, index=False)

    upload = client.post(
        "/upload",
        files={"file": ("trips.parquet", buffer.getvalue(), "application/octet-stream")},
    )

    assert upload.status_code == 200
    body = upload.json()
    assert body["status"] == "accepted_with_rejects"
    assert body["summary"]["valid_rows"] == 1
    assert body["summary"]["rejected_rows"] == 1

    upload_id = body["upload_id"]

    # both output files really landed in storage, as Parquet
    assert len(list_objects(f"validated/{upload_id}.parquet")) == 1
    assert len(list_objects(f"quarantine/{upload_id}.parquet")) == 1

    # and the quarantine API can read the Parquet file back
    rows = client.get(f"/quarantine/{upload_id}")
    assert rows.status_code == 200
    assert rows.json()["total_rejected"] == 1
    assert "fare_amount" in rows.json()["rows"][0]["reject_reason"]

def test_upload_rejects_contract_name_with_path():
    response = client.post(
        "/upload",
        params={"contract": "../contracts/yellow_taxi_trips"},
        files={"file": ("test.csv", SAMPLE_CSV, "text/csv")},
    )

    assert response.status_code == 400