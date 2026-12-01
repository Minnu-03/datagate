import pytest
import boto3
from moto import mock_aws
from unittest.mock import patch


@pytest.fixture(autouse=True)
def isolated_db(monkeypatch, tmp_path):
    db_file = tmp_path / "test.db"

    import app.database as db_module
    monkeypatch.setattr(db_module, "DB_PATH", db_file)
    db_module.init_db()

    yield


@pytest.fixture(autouse=True)
def mock_s3(monkeypatch):
    with mock_aws():
        # patch storage.py to use moto's default endpoint (not localhost:5000)
        monkeypatch.setattr("app.storage.S3_ENDPOINT", None)

        # patch get_s3_client to return a moto-intercepted client
        def mock_get_s3_client():
            return boto3.client(
                "s3",
                region_name="us-east-1",
                aws_access_key_id="testing",
                aws_secret_access_key="testing",
            )

        monkeypatch.setattr("app.storage.get_s3_client", mock_get_s3_client)

        # create the bucket
        s3 = mock_get_s3_client()
        s3.create_bucket(Bucket="datagate-raw")

        yield