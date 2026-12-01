import boto3

s3 = boto3.client(                              #Createes S3 client
    "s3",
    endpoint_url="http://127.0.0.1:5000",
    aws_access_key_id="testing",
    aws_secret_access_key="testing",
    region_name="us-east-1",
)

bucket_name = "datagate-raw"
file_path = "data/test_upload.csv"

s3.upload_file(
    file_path,
    bucket_name,
    "test_upload.csv",
)

print("File uploaded successfully!")


response = s3.list_objects_v2(Bucket=bucket_name)

for obj in response.get("Contents", []):
    print(f"File: {obj['Key']}")
    print(f"Size: {obj['Size']} bytes")

    response = s3.list_objects_v2(Bucket=bucket_name)

for obj in response.get("Contents", []):
    print(f"File: {obj['Key']}")
    print(f"Size: {obj['Size']} bytes")

response = s3.get_object(
    Bucket=bucket_name,
    Key="test_upload.csv",
)

content = response["Body"].read().decode("utf-8")

print("\nDownloaded file content:")
print(content)