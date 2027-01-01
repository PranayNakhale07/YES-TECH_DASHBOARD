"""
Run ONCE from your own PC to fill the online database from data.csv and NDVI.csv.

    python setup_database.py

Set DATABASE_URL first (the connection string of the online database).
It replaces crop_records and ndvi in that database.
"""
import getpass
import os

import pandas as pd
from psycopg2.extras import execute_values

import db

if not os.getenv("DATABASE_URL"):
    raise SystemExit("Set DATABASE_URL first, so your local database is not overwritten.")

with db._cursor(commit=True) as cur:
    cur.execute(f'CREATE SCHEMA IF NOT EXISTS "{db.SCHEMA}"')

if not db.init_db(force=True):
    raise SystemExit("crop_records could not be loaded (see the error above).")
print("crop_records loaded")

names = {"Division": "division", "District": "district", "Taluka": "taluka", "Circle": "circle",
         "year": "year", "month": "month", "NDVI": "ndvi", "NDWI": "ndwi",
         "RAINFALL": "rainfall", "VCI (%)": "vci_pct", "MAI(%)": "mai_pct"}
df = pd.read_csv(db.BASE_DIR / "NDVI.csv", dtype=str, na_values=["NA", r"\N"])
df = df.rename(columns=names)[list(names.values())]
for col in ["division", "district", "taluka", "circle"]:
    df[col] = df[col].str.strip()
for col in ["year", "month", "ndvi", "ndwi", "rainfall", "vci_pct", "mai_pct"]:
    df[col] = pd.to_numeric(df[col], errors="coerce")
df = df.astype(object).where(df.notna(), None)

with db._cursor(commit=True) as cur:
    cur.execute("DROP TABLE IF EXISTS ndvi")
    cur.execute("""CREATE TABLE ndvi (
        division TEXT, district TEXT, taluka TEXT, circle TEXT, year INTEGER, month INTEGER,
        ndvi DOUBLE PRECISION, ndwi DOUBLE PRECISION, rainfall DOUBLE PRECISION,
        vci_pct DOUBLE PRECISION, mai_pct DOUBLE PRECISION)""")
    execute_values(cur, f"INSERT INTO ndvi ({','.join(df.columns)}) VALUES %s",
                   df.values.tolist(), page_size=2000)
    cur.execute("CREATE INDEX ON ndvi (division, district, taluka, circle, year, month)")
print(f"ndvi loaded: {len(df):,} rows")

user = input("New login user name: ").strip()
password = getpass.getpass("New login password (6+ characters): ")
if len(password) >= 6 and db.create_user(user, password):
    print("User saved. Setup complete.")
else:
    print(f"User not saved. Run: python db.py add-user {user or '<name>'}")
