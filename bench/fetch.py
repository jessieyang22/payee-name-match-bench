"""Pull legal name / trade name pairs from NYC Open Data.

Source: NYC Department of Consumer and Worker Protection (DCWP),
"Legally Operating Businesses" (dataset id w7w3-xahh),
https://data.cityofnewyork.us/Business/Legally-Operating-Businesses/w7w3-xahh

Only four columns are kept: the license holder's legal business name, its
DBA / trade name, the business category, and a record id used to avoid
pairing a business with itself. No phone numbers or addresses are saved.

Usage: python3 -m bench.fetch data/dcwp_premises.csv
"""
import csv
import json
import subprocess
import sys
import urllib.parse

BASE = "https://data.cityofnewyork.us/resource/w7w3-xahh.json"
FIELDS = ["business_unique_id", "business_name", "dba_trade_name", "business_category"]
PAGE = 50000


def fetch_all():
    rows, offset = [], 0
    while True:
        q = {
            "$select": ",".join(FIELDS),
            "$where": "license_type='Premises'",
            "$order": "license_nbr",
            "$limit": PAGE,
            "$offset": offset,
        }
        url = BASE + "?" + urllib.parse.urlencode(q)
        # curl is used instead of urllib because some Python installs ship
        # without a CA bundle; curl uses the system trust store.
        out = subprocess.run(["curl", "-sf", "--max-time", "300", url],
                             check=True, capture_output=True).stdout
        batch = json.loads(out)
        rows.extend(batch)
        if len(batch) < PAGE:
            return rows
        offset += PAGE


def main(out):
    rows = fetch_all()
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow({k: (r.get(k) or "").strip() for k in FIELDS})
    print(f"wrote {len(rows)} rows to {out}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "data/dcwp_premises.csv")
