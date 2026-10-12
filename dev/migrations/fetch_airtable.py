import os
import json
import requests
from pathlib import Path

# Configuration
BASE_ID = "appAl1HKDGZ4AQvl0"
TOKEN = os.getenv("AIRTABLE_TOKEN")
if not TOKEN:
    raise ValueError(
        "AIRTABLE_TOKEN environment variable is required. "
        "Please set it before running this script:\n"
        "  export AIRTABLE_TOKEN='your-token-here'"
    )
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
DATA_DIR = PROJECT_ROOT / "data" / "airtable"
DATA_DIR.mkdir(parents=True, exist_ok=True)

HEADERS = {
    "Authorization": f"Bearer {TOKEN}",
    "Content-Type": "application/json",
}

def get_tables():
    """Retrieve list of tables (names) from the Airtable base tables metadata endpoint."""
    url = f"https://api.airtable.com/v0/meta/bases/{BASE_ID}/tables"
    resp = requests.get(url, headers=HEADERS)
    resp.raise_for_status()
    meta = resp.json()
    # The response contains a list under 'tables'
    return [tbl["name"] for tbl in meta.get("tables", [])]

def fetch_table_records(table_name):
    """Fetch all records from a given table, handling pagination."""
    records = []
    offset = None
    while True:
        params = {"pageSize": 100}
        if offset:
            params["offset"] = offset
        url = f"https://api.airtable.com/v0/{BASE_ID}/{table_name}"
        resp = requests.get(url, headers=HEADERS, params=params)
        resp.raise_for_status()
        data = resp.json()
        records.extend(data.get("records", []))
        offset = data.get("offset")
        if not offset:
            break
    return records

def simplify_name(name: str) -> str:
    """Convert table name to a filesystem‑friendly file name."""
    return name.strip().lower().replace(" ", "_")

def main():
    tables = get_tables()
    if not tables:
        print("No tables found in the base.")
        return
    for tbl in tables:
        print(f"Fetching table: {tbl} …")
        records = fetch_table_records(tbl)
        simplified = simplify_name(tbl)
        out_path = DATA_DIR / f"{simplified}.json"
        with out_path.open("w", encoding="utf-8") as f:
            json.dump(records, f, ensure_ascii=False, indent=2)
        print(f"Saved {len(records)} records to {out_path}")

if __name__ == "__main__":
    main()
