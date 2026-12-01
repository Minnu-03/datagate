import boto3
from io import BytesIO, StringIO
from botocore.exceptions import ClientError

S3_ENDPOINT = "http://127.0.0.1:5000"
BUCKET_NAME = "datagate-raw"


def get_s3_client():
    return boto3.client(
        "s3",
        endpoint_url=S3_ENDPOINT,
        aws_access_key_id="testing",
        aws_secret_access_key="testing",
        region_name="us-east-1",
    )

def upload_file(file_path: str, object_key: str):
    s3 = get_s3_client()

    s3.upload_file(
        file_path,
        BUCKET_NAME,
        object_key,
    )

def upload_bytes(file_content: bytes, object_key: str):
    s3 = get_s3_client()

    s3.put_object(
        Bucket=BUCKET_NAME,
        Key=object_key,
        Body=file_content,
    )

def object_exists(object_key: str) -> bool:
    s3 = get_s3_client()

    try:
        s3.head_object(
            Bucket=BUCKET_NAME,
            Key=object_key,
        )
        return True

    except ClientError as e:
        if e.response["Error"]["Code"] == "404":
            return False
        raise

def list_objects(prefix: str) -> list[dict]:
    s3 = get_s3_client()
    paginator = s3.get_paginator("list_objects_v2")

    objects = []
    for page in paginator.paginate(Bucket=BUCKET_NAME, Prefix=prefix):
        for obj in page.get("Contents", []):
            objects.append({
                "key": obj["Key"],
                "size": obj["Size"],
                "last_modified": obj["LastModified"].isoformat(),
            })
    return objects

def download_bytes(object_key: str) -> bytes:
    s3 = get_s3_client()
    response = s3.get_object(Bucket=BUCKET_NAME, Key=object_key)
    return response["Body"].read()

# This function converts either DataFrame into CSV or Parquet bytes and uploads it directly to S3.
# Empty DataFrames aren't uploaded. If every row is valid, there is no quarantine file; if every row is rejected, there is no validated file.
def upload_dataframe(df, object_key: str, file_format: str):
    if file_format == "csv":
        buffer = StringIO()
        df.to_csv(buffer, index=False)
        content = buffer.getvalue().encode("utf-8")

    elif file_format == "parquet":
        buffer = BytesIO()
        df.to_parquet(buffer, index=False)
        content = buffer.getvalue()

    else:
        raise ValueError("Unsupported file format")

    upload_bytes(content, object_key)

'''
S3_ENDPOINT: tells boto3 to connect to Moto running locally.
BUCKET_NAME: our DataGate raw storage bucket.
get_s3_client(): creates and returns an S3 client whenever another part of DataGate needs to interact with storage.

2nd func:
head_object() checks the object's metadata without downloading its contents.
If the object exists, it returns True.
If S3 returns a client error, this function returns False.

'''