"""
DataGate Producer Script
Sends CSV files to the DataGate upload endpoint and prints results.
Run with no args to send default test files.
Run with --generated to send the latest inject_defects output.
"""

import sys
import requests
from pathlib import Path

API_URL = "http://127.0.0.1:8000/upload"
DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def send_file(filepath: Path) -> None:
    print(f"\n{'='*50}")
    print(f"Sending: {filepath.name}")

    with open(filepath, "rb") as f:
        response = requests.post(
            API_URL,
            files={"file": (filepath.name, f, "text/csv")},
        )

    print(f"Status code : {response.status_code}")

    if response.status_code == 200:
        data = response.json()
        summary = data.get("summary", {})
        print(f"Result      : {data['status']}")
        print(f"Total rows  : {summary.get('total_rows')}")
        print(f"Valid rows  : {summary.get('valid_rows')}")
        print(f"Rejected    : {summary.get('rejected_rows')}")
        if summary.get("reasons"):
            print(f"Reasons     :")
            for reason, count in summary["reasons"].items():
                print(f"              {reason}: {count} row(s)")

    elif response.status_code == 409:
        print(f"DUPLICATE   : {response.json()['detail']}")

    else:
        print(f"ERROR       : {response.json()['detail']}")


def get_generated_files() -> list[Path]:
    """Find the latest clean_ and defective_ files in data/."""
    clean_files = sorted(DATA_DIR.glob("clean_*.csv"), key=lambda f: f.stat().st_mtime)
    defective_files = sorted(DATA_DIR.glob("defective_*.csv"), key=lambda f: f.stat().st_mtime)

    result = []
    if clean_files:
        result.append(clean_files[-1])  # latest clean file
    if defective_files:
        result.append(defective_files[-1])  # latest defective file

    return result


if __name__ == "__main__":
    use_generated = "--generated" in sys.argv

    if use_generated:
        files = get_generated_files()
        if not files:
            print("No generated files found. Run inject_defects.py first.")
            sys.exit(1)
        print(f"Sending {len(files)} generated file(s)...\n")
    else:
        files = [
            DATA_DIR / "test_upload.csv",
            DATA_DIR / "test_invalid.csv",
            DATA_DIR / "test_missing_column(file lvl rej).csv",
        ]
        print("Sending default test files...\n")

    for f in files:
        if f.exists():
            send_file(f)
        else:
            print(f"\nSkipping {f.name} — file not found")

    print(f"\n{'='*50}")
    print("Producer run complete.")