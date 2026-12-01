from app.storage import upload_bytes, object_exists

# Upload text directly as bytes
upload_bytes(
    b"Hello from DataGate!",
    "raw/test_message.txt",
)

print("Uploaded:", object_exists("raw/test_message.txt"))

'''
What's different?
- upload_file() reads a file from your computer.
- upload_bytes() uploads content that's already in Python memory.
'''


'''from app.storage import upload_file, object_exists

file_path = "data/test_upload.csv"
object_key = "storage_test.csv"

# Upload the file
upload_file(file_path, object_key)
print("Upload completed!")

# Check whether the object exists
exists = object_exists(object_key)
print(f"Object exists: {exists}")
-----------------
#for false  tesr case:
print("Existing:", object_exists("storage_test.csv"))
print("Non-existing:", object_exists("never_uploaded.csv"))
-----------------
'''

'''
from app.storage import object_exists
print(object_exists("never_uploaded.csv"))

#Moto retains uploaded objects while the server is running, so re-running `object_exists()` on a previously uploaded object returns `True` even if you change the script.
'''