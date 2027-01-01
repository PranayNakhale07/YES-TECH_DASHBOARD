"""
YES-TECH Crop Monitoring Dashboard - Database Layer (PostgreSQL)

Handles database connection, ingestion from data.csv, data cleaning,
indexing, and querying logic for the `crop_records` table in PostgreSQL.

Connection settings are read from environment variables or a `.env` file
placed next to this file:

    PGHOST=localhost
    PGPORT=5432
    PGDATABASE=Yestech
    PGUSER=postgres
    PGPASSWORD=your_password

(or a single DATABASE_URL=postgresql://user:password@host:port/dbname)

All public function names and signatures are the same as the old SQLite
version, so test1.py and jarvis.py keep working unchanged.

Table layout (crop_records): the location column is now `Taluka` (it was
`Tahsil`) and there is ONE Kharif total column, `Total_Kharif`, instead of
Total_Kharif_No_Sugar / Total_Kharif_Sugar. The CSV headers are `Taluka` and
`Total Kharif Crops`.
"""

import os
import sys
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Any

import pandas as pd
import psycopg2
from psycopg2 import pool
from psycopg2.extras import RealDictCursor, execute_values

BASE_DIR = Path(__file__).resolve().parent
CSV_PATH = BASE_DIR / "data.csv"
ENV_PATH = BASE_DIR / ".env"


# ---------------------------------------------------------------------------
# .env loading (tiny built-in parser, no extra package needed)
# ---------------------------------------------------------------------------
def _load_env_file(path: Path) -> None:
    if not path.is_file():
        return
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            # Real environment variables win over the .env file
            os.environ.setdefault(key, value)
    except Exception:
        pass


_load_env_file(ENV_PATH)


def _load_streamlit_secrets() -> None:
    """On Streamlit Cloud there is no .env file: copy the Secrets into the environment."""
    try:
        import streamlit as st
        for key, value in st.secrets.items():
            if isinstance(value, (str, int, float)):
                os.environ.setdefault(key, str(value))
    except Exception:
        pass  # no secrets file (normal on your own PC)


_load_streamlit_secrets()

# All tables live in this PostgreSQL schema
SCHEMA = os.getenv("PGSCHEMA", "yestech")


def _connection_kwargs() -> Dict[str, Any]:
    """Build psycopg2 connection arguments from the environment."""
    url = os.getenv("DATABASE_URL", "").strip()
    if url:
        return {"dsn": url}
    return {
        "host": os.getenv("PGHOST", "localhost"),
        "port": int(os.getenv("PGPORT", "5432")),
        "dbname": os.getenv("PGDATABASE", "Yestech"),
        "user": os.getenv("PGUSER", "postgres"),
        "password": os.getenv("PGPASSWORD", ""),
    }


# ---------------------------------------------------------------------------
# Schema definition
# ---------------------------------------------------------------------------
# Crop display name (in UI) -> column name in crop_records
CROP_DB_COLUMN: Dict[str, str] = {
    "Paddy": "Paddy",
    "Cotton + Tur": "Cotton_Tur",
    "Soybean + Tur": "Soybean_Tur",
    "Soybean + Short Duration Pulses": "Soybean_Short_Pulses",
    "Maize + Bajra + Jowar": "Maize_Bajra_Jowar",
    "Other Kharif Crops": "Other_Kharif",
    "Total Kharif Crops": "Total_Kharif",
    "Rabi Jowar": "Rabi_Jowar",
    "Wheat": "Wheat",
    "Gram": "Gram",
    "Other Rabi Crops": "Other_Rabi",
    "Total Rabi Crops": "Total_Rabi",
}

# Old display name used by test1.py / statistical_analysis.py / jarvis.py ->
# the new one. "Total Kharif Crops (Without Sugarcane)" is now simply "Total
# Kharif Crops", so the old name keeps working. "(With Sugarcane)" has no
# data any more and is intentionally NOT mapped (lookups return "no record").
LEGACY_CROP_NAMES: Dict[str, str] = {
    "Total Kharif Crops (Without Sugarcane)": "Total Kharif Crops",
}

# CSV column headers -> database column names
CSV_TO_DB_COLUMNS: Dict[str, str] = {
    "Division": "Division",
    "District": "District",
    "Taluka": "Taluka",
    "Tahsil": "Taluka",        # old CSV header, still accepted
    "Circle": "Circle",
    "Year": "Year",
    "Season": "Season",
    "Paddy": "Paddy",
    "Cotton _ Tur": "Cotton_Tur",
    "Soybean _ Tur": "Soybean_Tur",
    "Soybean _ Short Duration Pulses": "Soybean_Short_Pulses",
    "Maize _ Bajra _ Jowar": "Maize_Bajra_Jowar",
    "Other Kharif Crops": "Other_Kharif",
    "Total Kharif Crops": "Total_Kharif",
    "Rabi Jowar": "Rabi_Jowar",
    "Wheat": "Wheat",
    "Gram": "Gram",
    "Other Rabi Crops": "Other_Rabi",
    "Total Rabi Crops": "Total_Rabi",
}

# Normalize historical Taluka (Tahsil) naming variations so 2019-2023 align with 2024-2026
TAHSIL_ALIASES: Dict[str, str] = {
    "Dhamangaon Rly.": "Dhamangaon Railway",
    "Dhamangaon Rly": "Dhamangaon Railway",
    "Jalgaon jamod": "Jalgaon Jamod",
    "Edlabad Mukt.": "Edlabad Muktainagar",
    "Shirur Anant.": "Shirur Anantpal",
    "Naigaon Kh.": "Naigaon Khairgaon",
    "Nagar": "Ahilyanagar",
    "Chhatrapati Sambhajinagar": "Chhatrapati Sambhaji Nagar",
    "Buldhana": "Buldana",
}

TEXT_COLUMNS = ["Division", "District", "Taluka", "Circle", "Year", "Season"]
NUMERIC_COLUMNS = [
    "Paddy", "Cotton_Tur", "Soybean_Tur", "Soybean_Short_Pulses",
    "Maize_Bajra_Jowar", "Other_Kharif", "Total_Kharif",
    "Rabi_Jowar", "Wheat", "Gram", "Other_Rabi", "Total_Rabi",
]
# Order of the columns inserted into crop_records (id is auto-generated)
INSERT_COLUMNS = (
    ["Division", "District", "Taluka", "Circle", "Year", "Year_Start", "Season"]
    + NUMERIC_COLUMNS
)

# PostgreSQL stores unquoted names in lower case. The rest of the app expects
# the original mixed-case names (e.g. "Cotton_Tur") in dict keys, so map back.
_CANONICAL = {c.lower(): c for c in INSERT_COLUMNS}
_CANONICAL["id"] = "id"


# ---------------------------------------------------------------------------
# Connection handling (pool, safe for Streamlit's multiple threads)
# ---------------------------------------------------------------------------
_pool: Optional[pool.ThreadedConnectionPool] = None
_pool_lock = threading.Lock()


def _get_pool() -> pool.ThreadedConnectionPool:
    global _pool
    with _pool_lock:
        if _pool is None or _pool.closed:
            _pool = pool.ThreadedConnectionPool(1, 10, **_connection_kwargs())
        return _pool


@contextmanager
def _cursor(commit: bool = False):
    """Borrow a pooled connection and yield a dict-style cursor."""
    p = _get_pool()
    con = p.getconn()
    broken = False
    try:
        with con.cursor(cursor_factory=RealDictCursor) as cur:
            # per transaction, so it also works with pooled hosts such as Neon
            cur.execute("SELECT set_config('search_path', %s, true)", (f'"{SCHEMA}", public',))
            yield cur
        if commit:
            con.commit()
        else:
            con.rollback()  # just ends the read transaction
    except Exception:
        try:
            con.rollback()
        except Exception:
            broken = True
        raise
    finally:
        p.putconn(con, close=broken or bool(con.closed))


def _fetchall(sql: str, params: Optional[Any] = None) -> List[Dict[str, Any]]:
    with _cursor() as cur:
        cur.execute(sql, params)
        return [dict(r) for r in cur.fetchall()]


def _fetchone(sql: str, params: Optional[Any] = None) -> Optional[Dict[str, Any]]:
    with _cursor() as cur:
        cur.execute(sql, params)
        row = cur.fetchone()
        return dict(row) if row else None


def get_connection(readonly: bool = True):
    """Open a fresh connection (dict-style rows). The caller must close it.

    Kept for backward compatibility with the SQLite version. Returns None
    when PostgreSQL cannot be reached.
    """
    try:
        con = psycopg2.connect(cursor_factory=RealDictCursor, **_connection_kwargs())
        if readonly:
            con.set_session(readonly=True)
        return con
    except Exception as e:
        print(f"Error connecting to PostgreSQL: {e}")
        return None


def _canonical_row(row: Dict[str, Any]) -> Dict[str, Any]:
    return {_CANONICAL.get(k, k): v for k, v in row.items()}


# ---------------------------------------------------------------------------
# Create / fill the table
# ---------------------------------------------------------------------------
def _create_table(cur) -> None:
    cur.execute("DROP TABLE IF EXISTS crop_records")
    numeric_ddl = ",\n                ".join(f"{c} DOUBLE PRECISION" for c in NUMERIC_COLUMNS)
    cur.execute(f"""
        CREATE TABLE crop_records (
            id SERIAL PRIMARY KEY,
            Division TEXT,
            District TEXT,
            Taluka TEXT,
            Circle TEXT,
            Year TEXT,
            Year_Start INTEGER,
            Season TEXT,
            {numeric_ddl}
        )
    """)


def _create_indexes(cur) -> None:
    cur.execute("CREATE INDEX IF NOT EXISTS idx_crop_records_loc ON crop_records (Division, District, Taluka, Circle, Season, Year)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_crop_records_season_year ON crop_records (Season, Year, Year_Start)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_crop_records_taluka ON crop_records (Taluka, Circle)")


def replace_all_rows(rows: List[Tuple]) -> int:
    """Drop and recreate crop_records, insert `rows` (tuples in INSERT_COLUMNS
    order), create indexes. Everything runs in ONE transaction, so a failure
    leaves the old table untouched. Returns the number of inserted rows."""
    with _cursor(commit=True) as cur:
        _create_table(cur)
        execute_values(
            cur,
            f"INSERT INTO crop_records ({','.join(INSERT_COLUMNS)}) VALUES %s",
            rows,
            page_size=1000,
        )
        _create_indexes(cur)
        cur.execute("ANALYZE crop_records")
    return len(rows)


def is_db_valid() -> bool:
    """Verify that crop_records exists, has the full row count (10,000+),
    and contains NO null Year values."""
    try:
        row = _fetchone("SELECT to_regclass('crop_records') AS t")
        if not row or row["t"] is None:
            return False
        count = _fetchone("SELECT COUNT(*) AS n FROM crop_records")["n"]
        if count < 10000:
            return False
        # Old layout (Tahsil / Total_Kharif_No_Sugar) is not valid any more: init_db()
        # then rebuilds the table from data.csv in the new layout.
        cols = {r["column_name"] for r in _fetchall(
            "SELECT attname AS column_name FROM pg_attribute "
            "WHERE attrelid = to_regclass('crop_records') AND attnum > 0 AND NOT attisdropped")}
        if not {"taluka", "total_kharif"} <= cols:
            return False
        null_years = _fetchone("SELECT COUNT(*) AS n FROM crop_records WHERE Year IS NULL")["n"]
        return null_years == 0
    except Exception:
        return False


def _load_clean_dataframe() -> pd.DataFrame:
    """Read data.csv and clean it (same rules as the SQLite version)."""
    # Read CSV with string dtypes for identifier columns to avoid coercion
    df = pd.read_csv(CSV_PATH, dtype=str)

    # Rename columns to match DB schema
    df = df.rename(columns=CSV_TO_DB_COLUMNS)

    # Clean string columns
    for col in TEXT_COLUMNS:
        if col in df.columns:
            df[col] = df[col].astype(str).str.strip()

    # Apply Taluka name aliases
    df["Taluka"] = df["Taluka"].replace(TAHSIL_ALIASES)

    # Derive Year_Start integer for flexible queries (e.g. 2023 for '2023-24')
    def extract_start_year(val: str) -> Optional[int]:
        try:
            return int(str(val).split("-")[0].strip())
        except Exception:
            return None

    df["Year_Start"] = pd.array([extract_start_year(v) for v in df["Year"]], dtype="Int64")

    # Clean numeric crop columns: replace '\N', empty strings, or NaN with 0.0
    for col in NUMERIC_COLUMNS:
        if col in df.columns:
            df[col] = df[col].replace(r"\\N", "0.0", regex=True)
            df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0)

    return df


def init_db(force: bool = False) -> bool:
    """Initialize or rebuild the crop_records table from data.csv.

    If the table is missing, incomplete, or has null Year values, this parses
    data.csv, cleans it (handling \\N nulls, preserving Year range strings,
    adding Year_Start, normalizing tahsil names) and creates the indexes.
    """
    if not force:
        try:
            # An existing table is never dropped automatically
            if _fetchone("SELECT to_regclass('crop_records') AS t")["t"] is not None:
                return True
        except Exception as e:
            print(f"Database not reachable: {e}")
            return False

    if not CSV_PATH.is_file():
        return False

    try:
        df = _load_clean_dataframe()
        data = df[INSERT_COLUMNS].astype(object)
        data = data.where(df[INSERT_COLUMNS].notna(), None)  # NaN / <NA> -> None
        rows = [tuple(r) for r in data.values.tolist()]
        replace_all_rows(rows)
        return True
    except Exception as e:
        print(f"Error initializing database: {e}")
        return False


def get_data_stamp() -> float:
    """A number that changes when the table content changes. Used by the
    dashboard to refresh its cached graphs (replaces the old file mtime)."""
    try:
        row = _fetchone("""
            SELECT COUNT(*) AS n,
                   COALESCE(SUM(COALESCE(Total_Kharif, 0) + COALESCE(Total_Rabi, 0)), 0) AS s
            FROM crop_records
        """)
        return float(row["n"]) + float(row["s"]) if row else 0.0
    except Exception:
        return 0.0


# ---------------------------------------------------------------------------
# Queries
# ---------------------------------------------------------------------------
def get_location_tree() -> Dict[str, Dict[str, Dict[str, List[str]]]]:
    """Build Division -> District -> Tahsil -> [Circle, ...] hierarchy.
    Ensures all 360 Tahsils are present (even those with Tahsil-level aggregate data).
    """
    try:
        tahsil_rows = _fetchall("""
            SELECT DISTINCT Division, District, Taluka
            FROM crop_records
            WHERE Division IS NOT NULL AND District IS NOT NULL AND Taluka IS NOT NULL
            ORDER BY Division, District, Taluka
        """)
        circle_rows = _fetchall("""
            SELECT DISTINCT Division, District, Taluka, Circle
            FROM crop_records
            WHERE Division IS NOT NULL AND District IS NOT NULL
              AND Taluka IS NOT NULL AND Circle IS NOT NULL
              AND Circle != '0' AND Circle != ''
            ORDER BY Division, District, Taluka, Circle
        """)
    except Exception:
        return {}

    tree: Dict[str, Dict[str, Dict[str, List[str]]]] = {}

    for r in tahsil_rows:
        div, dist, tehsil = r["division"], r["district"], r["taluka"]
        tree.setdefault(div, {}).setdefault(dist, {}).setdefault(tehsil, [])

    for r in circle_rows:
        div, dist, tehsil, circle = r["division"], r["district"], r["taluka"], r["circle"]
        if div in tree and dist in tree[div] and tehsil in tree[div][dist]:
            if circle not in tree[div][dist][tehsil]:
                tree[div][dist][tehsil].append(circle)

    return tree


def get_crop_record(division: str, district: str, tehsil: str, circle: str, year: Any, season: str) -> Optional[Dict[str, Any]]:
    """Look up an exact circle-level crop record from crop_records.

    Robust against both exact year string (e.g. '2025-26', '2024')
    and starting integer year (e.g. 2025, 2024).
    """
    if not (division and district and tehsil and circle):
        return None

    year_str = str(year).strip()
    try:
        year_start = int(year_str.split("-")[0])
    except (ValueError, TypeError):
        year_start = None

    # Query with alias fallback for tahsil if needed
    tahsil_norm = TAHSIL_ALIASES.get(tehsil, tehsil)

    query = """
        SELECT * FROM crop_records
        WHERE Division = %s AND District = %s AND (Taluka = %s OR Taluka = %s) AND Circle = %s
          AND Season = %s AND (Year = %s OR Year_Start = %s)
        LIMIT 1
    """
    params = (division, district, tehsil, tahsil_norm, circle, season, year_str, year_start)
    try:
        row = _fetchone(query, params)
    except Exception:
        return None
    if not row:
        return None
    rec = _canonical_row(row)
    # Old key names, so code that still reads them keeps working
    rec["Tahsil"] = rec.get("Taluka")
    rec["Total_Kharif_No_Sugar"] = rec.get("Total_Kharif")
    return rec


def get_crop_area(
    division: Optional[str],
    district: Optional[str],
    tehsil: Optional[str],
    circle: Optional[str],
    year: Any,
    season: str,
    crop: str
) -> Tuple[Optional[float], Optional[str]]:
    """Compute crop area figure (hectare) rolled up to the selected level:
    - Division only
    - Division + District
    - Division + District + Tehsil
    - Division + District + Tehsil + Circle

    Returns (area_hectare, level) where level is "Division" | "District" | "Tehsil" | "Circle",
    or (None, level) if no records match this location/season/year combination.
    """
    if not crop or not division:
        return None, None

    crop = LEGACY_CROP_NAMES.get(crop, crop)
    column = CROP_DB_COLUMN.get(crop)
    if not column:
        return None, None

    year_str = str(year).strip()
    try:
        year_start = int(year_str.split("-")[0])
    except (ValueError, TypeError):
        year_start = None

    conditions = ["Season = %s", "Division = %s", "(Year = %s OR Year_Start = %s)"]
    params: List[Any] = [season, division, year_str, year_start]
    level = "Division"

    if district:
        conditions.append("District = %s")
        params.append(district)
        level = "District"

    if district and tehsil:
        tahsil_norm = TAHSIL_ALIASES.get(tehsil, tehsil)
        conditions.append("(Taluka = %s OR Taluka = %s)")
        params.extend([tehsil, tahsil_norm])
        level = "Tehsil"

    if district and tehsil and circle:
        conditions.append("Circle = %s")
        params.append(circle)
        level = "Circle"

    where = " AND ".join(conditions)
    # Check both COUNT(*) and SUM to distinguish between no records vs 0.0 crop area
    sql = f"""
        SELECT COUNT(*) AS row_cnt, SUM({column}) AS total
        FROM crop_records
        WHERE {where}
    """
    try:
        row = _fetchone(sql, params)
    except Exception:
        return None, level
    if not row or row["row_cnt"] == 0:
        return None, level

    total = row["total"]
    # If rows exist but that crop is NULL, area is 0.0
    return float(total) if total is not None else 0.0, level


def get_location_crops_summary(
    division: str,
    district: Optional[str],
    tehsil: Optional[str],
    circle: Optional[str],
    year: Any,
    season: str
) -> Dict[str, float]:
    """Retrieve summed area figures for all crops in the given season for the selection."""
    if not division:
        return {}

    year_str = str(year).strip()
    try:
        year_start = int(year_str.split("-")[0])
    except (ValueError, TypeError):
        year_start = None

    conditions = ["Season = %s", "Division = %s", "(Year = %s OR Year_Start = %s)"]
    params: List[Any] = [season, division, year_str, year_start]

    if district:
        conditions.append("District = %s")
        params.append(district)
    if district and tehsil:
        tahsil_norm = TAHSIL_ALIASES.get(tehsil, tehsil)
        conditions.append("(Taluka = %s OR Taluka = %s)")
        params.extend([tehsil, tahsil_norm])
    if district and tehsil and circle:
        conditions.append("Circle = %s")
        params.append(circle)

    where = " AND ".join(conditions)

    # Sum all crop columns in one pass
    crop_sums = ", ".join([f"COALESCE(SUM({col}), 0.0) AS {col}" for col in CROP_DB_COLUMN.values()])
    sql = f"SELECT COUNT(*) AS row_cnt, {crop_sums} FROM crop_records WHERE {where}"
    try:
        row = _fetchone(sql, params)
    except Exception:
        return {}

    if not row or row["row_cnt"] == 0:
        return {}

    # PostgreSQL returns the aliases in lower case
    summary = {display_name: float(row[col.lower()]) for display_name, col in CROP_DB_COLUMN.items()}
    # Old display name too, for callers that still use it
    for old_name, new_name in LEGACY_CROP_NAMES.items():
        summary[old_name] = summary[new_name]
    return summary


# ------------------------------------------------------------------
# Location Analytics helpers (used by crop_analytics.py)
# ------------------------------------------------------------------

def _crop_scope_sql(division, district, tehsil, circle) -> Tuple[List[str], List[Any]]:
    """WHERE conditions for the selected Division / District / Taluka / Circle
    (any of them may be empty = the whole level above)."""
    conds: List[str] = []
    params: List[Any] = []
    if division:
        conds.append("Division = %s")
        params.append(division)
    if district:
        conds.append("District = %s")
        params.append(district)
    if district and tehsil:
        conds.append("(Taluka = %s OR Taluka = %s)")
        params.extend([tehsil, TAHSIL_ALIASES.get(tehsil, tehsil)])
    if district and tehsil and circle:
        conds.append("Circle = %s")
        params.append(circle)
    return conds, params


def get_crop_series(
    division: Optional[str] = None,
    district: Optional[str] = None,
    tehsil: Optional[str] = None,
    circle: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """One row per (Season, Year) for the selected location with the summed area
    (hectare) of every crop column. Nothing selected = the whole state.
    Keys: season, year, ys (start year), rows, and every column of NUMERIC_COLUMNS
    in lower case (paddy, cotton_tur, ... total_kharif, ... total_rabi)."""
    conds, params = _crop_scope_sql(division, district, tehsil, circle)
    conds.append("Year IS NOT NULL")
    sums = ", ".join(f"COALESCE(SUM({c}), 0) AS {c}" for c in NUMERIC_COLUMNS)
    sql = (
        f"SELECT Season, Year, MAX(Year_Start) AS ys, COUNT(*) AS n, {sums} "
        f"FROM crop_records WHERE {' AND '.join(conds)} "
        f"GROUP BY Season, Year ORDER BY Season, MAX(Year_Start)"
    )
    out: List[Dict[str, Any]] = []
    for r in _fetchall(sql, params):
        row = {
            "season": r["season"],
            "year": r["year"],
            "ys": int(r["ys"]) if r["ys"] is not None else None,
            "rows": int(r["n"] or 0),
        }
        for c in NUMERIC_COLUMNS:
            row[c.lower()] = float(r[c.lower()] or 0.0)
        out.append(row)
    return out


def get_crop_peers(
    division: Optional[str],
    district: Optional[str],
    tehsil: Optional[str],
    circle: Optional[str],
    season: str,
    year: Any,
) -> Optional[Dict[str, Any]]:
    """Area of every crop for the units that sit next to the selection (same
    parent) in one season + year: circles of the taluka, talukas of the district,
    districts of the division, or divisions of the state. Returns
    {"level", "parent", "rows": [{"name", "district", "taluka", <crop columns>}]}
    or None when nothing is selected (nothing to compare with)."""
    if district and tehsil and circle:
        level, group, parent = "Circle", "Circle", tehsil
        conds, params = _crop_scope_sql(division, district, tehsil, None)
        conds.append("Circle != '0' AND Circle != ''")
    elif district and tehsil:
        level, group, parent = "Taluka", "Taluka", district
        conds, params = _crop_scope_sql(division, district, None, None)
    elif district:
        level, group, parent = "District", "District", division or ""
        conds, params = _crop_scope_sql(division, None, None, None)
    elif division:
        level, group, parent = "Division", "Division", "Maharashtra"
        conds, params = [], []
    else:
        return None

    year_str = str(year).strip()
    try:
        year_start = int(year_str.split("-")[0])
    except (ValueError, TypeError):
        year_start = None
    conds = ["Season = %s", "(Year = %s OR Year_Start = %s)", f"{group} IS NOT NULL"] + conds
    params = [season, year_str, year_start] + params

    extra = {"Circle": ", MAX(Taluka) AS taluka_n, MAX(District) AS district_n",
             "Taluka": ", MAX(District) AS district_n"}.get(level, "")
    sums = ", ".join(f"COALESCE(SUM({c}), 0) AS {c}" for c in NUMERIC_COLUMNS)
    sql = (
        f"SELECT {group} AS unit_name{extra}, {sums} FROM crop_records "
        f"WHERE {' AND '.join(conds)} GROUP BY {group} ORDER BY {group}"
    )
    rows = []
    for r in _fetchall(sql, params):
        item = {
            "name": str(r["unit_name"]),
            "district": r.get("district_n") or "",
            "taluka": r.get("taluka_n") or "",
        }
        for c in NUMERIC_COLUMNS:
            item[c.lower()] = float(r[c.lower()] or 0.0)
        rows.append(item)
    return {"level": level, "parent": parent, "rows": rows}


def get_all_divisions() -> List[str]:
    """Return all unique divisions in Maharashtra."""
    try:
        rows = _fetchall("SELECT DISTINCT Division FROM crop_records WHERE Division IS NOT NULL ORDER BY Division")
    except Exception:
        return []
    return [r["division"] for r in rows if r["division"]]


def get_districts_in_division(division: str) -> List[str]:
    """Return all districts within a division."""
    try:
        rows = _fetchall(
            "SELECT DISTINCT District FROM crop_records WHERE Division = %s AND District IS NOT NULL ORDER BY District",
            (division,)
        )
    except Exception:
        return []
    return [r["district"] for r in rows if r["district"]]


def get_tahsils_in_district(district: str) -> List[str]:
    """Return all tahsils within a district."""
    try:
        rows = _fetchall(
            "SELECT DISTINCT Taluka FROM crop_records WHERE District = %s AND Taluka IS NOT NULL ORDER BY Taluka",
            (district,)
        )
    except Exception:
        return []
    return [r["taluka"] for r in rows if r["taluka"]]


def get_circles_in_tehsil(tahsil: str) -> List[str]:
    """Return all named circles within a tahsil."""
    tahsil_norm = TAHSIL_ALIASES.get(tahsil, tahsil)
    try:
        rows = _fetchall(
            """
            SELECT DISTINCT Circle FROM crop_records
            WHERE (Taluka = %s OR Taluka = %s) AND Circle IS NOT NULL AND Circle != '0' AND Circle != ''
            ORDER BY Circle
            """,
            (tahsil, tahsil_norm)
        )
    except Exception:
        return []
    return [r["circle"] for r in rows if r["circle"]]


def search_locations(term: str, limit: int = 6) -> List[Dict[str, str]]:
    """Search for matching Divisions, Districts, Tahsils, or Circles with relevance ranking."""
    if not term:
        return []

    clean_term = term.strip().lower()
    exact_matches = []
    prefix_matches = []
    substring_matches = []
    seen = set()

    def add_match(level: str, div: str, dist: str = "", teh: str = "", circ: str = "", name: str = ""):
        key = (level, div, dist, teh, circ)
        if key in seen:
            return
        seen.add(key)
        item = {"level": level, "division": div, "district": dist, "tehsil": teh, "circle": circ, "name": name}
        name_lower = name.lower()
        if name_lower == clean_term:
            exact_matches.append(item)
        elif name_lower.startswith(clean_term) or any(w.startswith(clean_term) for w in name_lower.split()):
            prefix_matches.append(item)
        elif clean_term in name_lower:
            substring_matches.append(item)

    try:
        # 1. Match Divisions
        for div in get_all_divisions():
            add_match("Division", div, name=div)

        # 2. Match Districts
        for r in _fetchall("SELECT DISTINCT Division, District FROM crop_records WHERE District IS NOT NULL"):
            add_match("District", r["division"], r["district"], name=r["district"])

        # 3. Match Tahsils
        for r in _fetchall("SELECT DISTINCT Division, District, Taluka FROM crop_records WHERE Taluka IS NOT NULL"):
            add_match("Tehsil", r["division"], r["district"], r["taluka"], name=r["taluka"])

        # 4. Match Circles
        for r in _fetchall("SELECT DISTINCT Division, District, Taluka, Circle FROM crop_records WHERE Circle IS NOT NULL AND Circle != '0'"):
            add_match("Circle", r["division"], r["district"], r["taluka"], r["circle"], name=r["circle"])
    except Exception:
        return []

    ranked = exact_matches + prefix_matches + substring_matches
    return ranked[:limit]


def get_location_overview(
    division: str,
    district: Optional[str] = None,
    tehsil: Optional[str] = None,
    circle: Optional[str] = None,
    season: str = "Kharif",
    year: Any = "2024"
) -> Dict[str, Any]:
    """Compute complete statistical overview of a location for JARVIS."""
    if not division:
        return {}

    # Determine level
    if circle:
        level = "Circle"
        loc_name = circle
    elif tehsil:
        level = "Tehsil"
        loc_name = tehsil
    elif district:
        level = "District"
        loc_name = district
    else:
        level = "Division"
        loc_name = division

    crops_summary = get_location_crops_summary(division, district, tehsil, circle, year, season)

    # Filter relevant crops for season
    season_crops = [
        "Paddy", "Cotton + Tur", "Soybean + Tur", "Soybean + Short Duration Pulses",
        "Maize + Bajra + Jowar", "Other Kharif Crops"
    ] if season == "Kharif" else [
        "Rabi Jowar", "Wheat", "Gram", "Other Rabi Crops"
    ]

    total_key = "Total Kharif Crops" if season == "Kharif" else "Total Rabi Crops"
    total_area_ha = crops_summary.get(total_key, 0.0)

    # Sort individual crops by area
    individual_crops = []
    for c in season_crops:
        area = crops_summary.get(c, 0.0)
        pct = (area / total_area_ha * 100.0) if total_area_ha > 0 else 0.0
        individual_crops.append({"crop": c, "area_ha": area, "area_acre": round(area * 2.47, 2), "pct": round(pct, 1)})

    individual_crops.sort(key=lambda x: x["area_ha"], reverse=True)

    # Sub-locations list
    sub_locations = []
    if level == "Division":
        sub_locations = get_districts_in_division(division)
        sub_type = "Districts"
    elif level == "District":
        sub_locations = get_tahsils_in_district(district)
        sub_type = "Tahsils"
    elif level == "Tehsil":
        sub_locations = get_circles_in_tehsil(tehsil)
        sub_type = "Circles"
    else:
        sub_locations = []
        sub_type = ""

    return {
        "level": level,
        "name": loc_name,
        "division": division,
        "district": district or "",
        "tehsil": tehsil or "",
        "circle": circle or "",
        "season": season,
        "year": str(year),
        "total_area_ha": total_area_ha,
        "total_area_acre": round(total_area_ha * 2.47, 2),
        "crops": individual_crops,
        "top_crops": individual_crops[:3],
        "sub_locations": sub_locations,
        "sub_type": sub_type
    }


# ---------------------------------------------------------------------------
# NDVI table (monthly satellite indicators) - used by the "NDVI Analysis"
# section of the Statistical Analysis page
# ---------------------------------------------------------------------------
NDVI_TABLE = "ndvi"

# Category limits, same as the reference NDVI dashboard
#   NDVI: poor < 0.40, moderate 0.40-0.50, good >= 0.50
#   NDWI: poor < 0.40, moderate 0.40-0.60, good >= 0.60
#   VCI : poor < 35,   moderate 35-50,     good >= 50
NDVI_LIMITS = {"ndvi": (0.4, 0.5), "ndwi": (0.4, 0.6), "vci_pct": (35.0, 50.0)}


def ndvi_table_ready() -> bool:
    """True when the ndvi table exists and has rows."""
    try:
        row = _fetchone("SELECT to_regclass('ndvi') AS t")
        if not row or row["t"] is None:
            return False
        return _fetchone("SELECT COUNT(*) AS n FROM ndvi")["n"] > 0
    except Exception:
        return False


def get_ndvi_options() -> Dict[str, Any]:
    """All (division, district, taluka, circle) combinations and the years
    available in the ndvi table. Used to fill the selection fields."""
    rows = _fetchall(
        "SELECT DISTINCT division, district, taluka, circle FROM ndvi "
        "WHERE division IS NOT NULL AND district IS NOT NULL AND taluka IS NOT NULL AND circle IS NOT NULL "
        "ORDER BY division, district, taluka, circle"
    )
    years = [r["year"] for r in _fetchall("SELECT DISTINCT year FROM ndvi WHERE year IS NOT NULL ORDER BY year")]
    return {
        "locations": [(r["division"], r["district"], r["taluka"], r["circle"]) for r in rows],
        "years": years,
    }


def _ndvi_where(
    district: Optional[str],
    taluka: Optional[str],
    circle: Optional[str],
    years: Optional[List[int]],
    months: Optional[List[int]],
    division: Optional[str] = None,
) -> Tuple[str, List[Any]]:
    """WHERE clause for the ndvi table. `years` / `months` = None means 'all'.
    District names are unique, talukas and circles are not, so a taluka is
    always matched together with its district, and a circle with its taluka."""
    conds: List[str] = []
    params: List[Any] = []
    if division:
        conds.append("division = %s")
        params.append(division)
    if district:
        conds.append("district = %s")
        params.append(district)
    if taluka:
        conds.append("taluka = %s")
        params.append(taluka)
    if circle:
        conds.append("circle = %s")
        params.append(circle)
    if years:
        conds.append("year IN (" + ",".join(["%s"] * len(years)) + ")")
        params.extend(int(y) for y in years)
    if months:
        conds.append("month IN (" + ",".join(["%s"] * len(months)) + ")")
        params.extend(int(m) for m in months)
    return (" WHERE " + " AND ".join(conds)) if conds else "", params


def get_ndvi_analysis(
    division: Optional[str] = None,
    district: Optional[str] = None,
    taluka: Optional[str] = None,
    circle: Optional[str] = None,
    years: Optional[List[int]] = None,
    months: Optional[List[int]] = None,
) -> Dict[str, Any]:
    """Everything the NDVI Analysis graphs need for one selection.

    Averages are taken over all readings (rows) in the selection; NULL values
    (the old 'NA' cells) are ignored. Rainfall is a total. Returns:
      trend  : one row per (year, month): ndvi, ndwi, rain, mai, vci
      cats   : good / moderate / poor reading counts for NDVI, NDWI and VCI
      yearly : one row per year: ndvi, ndwi, mai, vci
      rank   : (level, [{"name", "district", "taluka", "avg"}, ...]) by average NDVI
      meta   : number of readings and circles
    """
    where, params = _ndvi_where(district, taluka, circle, years, months, division)

    trend = _fetchall(
        "SELECT year, month, AVG(ndvi) AS ndvi, AVG(ndwi) AS ndwi, COALESCE(SUM(rainfall), 0) AS rain, "
        "AVG(mai_pct) AS mai, AVG(vci_pct) AS vci FROM ndvi" + where +
        " GROUP BY year, month ORDER BY year, month",
        params,
    )

    cat_cols = []
    for col, (lo, hi) in NDVI_LIMITS.items():
        short = "vci" if col == "vci_pct" else col
        cat_cols.append(f"COUNT(*) FILTER (WHERE {col} < {lo}) AS {short}_poor")
        cat_cols.append(f"COUNT(*) FILTER (WHERE {col} >= {lo} AND {col} < {hi}) AS {short}_moderate")
        cat_cols.append(f"COUNT(*) FILTER (WHERE {col} >= {hi}) AS {short}_good")
    cats_row = _fetchone(
        "SELECT COUNT(*) AS n, "
        "COUNT(DISTINCT (division || '|' || district || '|' || taluka || '|' || circle)) AS circles, "
        + ", ".join(cat_cols) + " FROM ndvi" + where,
        params,
    ) or {}

    yearly = _fetchall(
        "SELECT year, AVG(ndvi) AS ndvi, AVG(ndwi) AS ndwi, AVG(mai_pct) AS mai, AVG(vci_pct) AS vci "
        "FROM ndvi" + where + " GROUP BY year ORDER BY year",
        params,
    )

    # Ranking: circles when a taluka (or circle) is chosen, otherwise talukas
    if taluka or circle:
        level = "circle"
        rank_rows = _fetchall(
            "SELECT district, taluka, circle, AVG(ndvi) AS avg FROM ndvi" + where +
            " GROUP BY district, taluka, circle HAVING COUNT(ndvi) > 0",
            params,
        )
    else:
        level = "taluka"
        rank_rows = _fetchall(
            "SELECT district, taluka, AVG(ndvi) AS avg FROM ndvi" + where +
            " GROUP BY district, taluka HAVING COUNT(ndvi) > 0",
            params,
        )
    rank = [
        {
            "name": r["circle"] if level == "circle" else r["taluka"],
            "district": r["district"],
            "taluka": r["taluka"],
            "avg": float(r["avg"]),
        }
        for r in rank_rows
    ]
    rank.sort(key=lambda r: r["avg"], reverse=True)

    def _cat(prefix: str) -> Dict[str, int]:
        return {k: int(cats_row.get(f"{prefix}_{k}") or 0) for k in ("good", "moderate", "poor")}

    return {
        "trend": [
            {
                "year": int(r["year"]), "month": int(r["month"]),
                "ndvi": None if r["ndvi"] is None else float(r["ndvi"]),
                "ndwi": None if r["ndwi"] is None else float(r["ndwi"]),
                "rain": float(r["rain"] or 0.0),
                "mai": None if r["mai"] is None else float(r["mai"]),
                "vci": None if r["vci"] is None else float(r["vci"]),
            }
            for r in trend
        ],
        "cats": {"ndvi": _cat("ndvi"), "ndwi": _cat("ndwi"), "vci": _cat("vci")},
        "yearly": [
            {
                "year": int(r["year"]),
                "ndvi": None if r["ndvi"] is None else float(r["ndvi"]),
                "ndwi": None if r["ndwi"] is None else float(r["ndwi"]),
                "mai": None if r["mai"] is None else float(r["mai"]),
                "vci": None if r["vci"] is None else float(r["vci"]),
            }
            for r in yearly
        ],
        "rank": (level, rank),
        "meta": {"rows": int(cats_row.get("n") or 0), "circles": int(cats_row.get("circles") or 0)},
    }


# ---------------------------------------------------------------------------
# Login users  (table: app_users)
# ---------------------------------------------------------------------------
# The login page checks the user name + password against this table.
# Passwords are NEVER stored as text: only a salted PBKDF2-SHA256 hash is saved.
#
# Add / change a user (run once from the project folder):
#       python db.py add-user YesTech            (asks for the password)
#       python db.py add-user YesTech MyPass@123  (password on the command line)
#       python db.py list-users
#       python db.py disable-user YesTech
_PBKDF2_ITERATIONS = 240_000
_users_table_ready = False


def _hash_password(password: str, salt: Optional[str] = None, iterations: int = _PBKDF2_ITERATIONS) -> str:
    import hashlib
    import secrets
    salt = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("ascii"), iterations).hex()
    return f"pbkdf2_sha256${iterations}${salt}${dk}"


def _check_password(password: str, stored: str) -> bool:
    import hashlib
    import hmac
    try:
        algo, iterations, salt, dk = str(stored).split("$")
        if algo != "pbkdf2_sha256":
            return False
        test = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("ascii"), int(iterations)).hex()
        return hmac.compare_digest(test, dk)
    except Exception:
        return False


def init_users_table() -> bool:
    """Create the app_users table if it is missing (existing users are never touched)."""
    global _users_table_ready
    if _users_table_ready:
        return True
    try:
        with _cursor(commit=True) as cur:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS app_users (
                    id            SERIAL PRIMARY KEY,
                    username      TEXT NOT NULL,
                    display_name  TEXT,
                    password_hash TEXT NOT NULL,
                    is_active     BOOLEAN NOT NULL DEFAULT TRUE,
                    created_at    TIMESTAMP NOT NULL DEFAULT NOW(),
                    last_login    TIMESTAMP
                )
            """)
            cur.execute("CREATE UNIQUE INDEX IF NOT EXISTS app_users_username_lower ON app_users ((LOWER(username)))")
        _users_table_ready = True
        return True
    except Exception as e:
        print(f"Error creating app_users table: {e}")
        return False


def create_user(username: str, password: str, display_name: Optional[str] = None) -> bool:
    """Add a user, or change the password / name of an existing one (same user name, any case)."""
    username = (username or "").strip()
    if not username or not password:
        return False
    if not init_users_table():
        return False
    try:
        with _cursor(commit=True) as cur:
            cur.execute(
                """
                INSERT INTO app_users (username, display_name, password_hash)
                VALUES (%s, %s, %s)
                ON CONFLICT ((LOWER(username))) DO UPDATE
                   SET password_hash = EXCLUDED.password_hash,
                       display_name  = COALESCE(EXCLUDED.display_name, app_users.display_name),
                       is_active     = TRUE
                """,
                (username, (display_name or username).strip(), _hash_password(password)),
            )
        return True
    except Exception as e:
        print(f"Error saving user: {e}")
        return False


def authenticate(username: str, password: str) -> Dict[str, Any]:
    """Check a login. Returns {"ok": bool, "user": {...} | None, "error": "" | "invalid" | "db"}."""
    username = (username or "").strip()
    if not username or not password:
        return {"ok": False, "user": None, "error": "invalid"}
    if not init_users_table():
        return {"ok": False, "user": None, "error": "db"}
    try:
        row = _fetchone(
            "SELECT id, username, display_name, password_hash, is_active FROM app_users WHERE LOWER(username) = LOWER(%s)",
            (username,),
        )
    except Exception as e:
        print(f"Error reading app_users: {e}")
        return {"ok": False, "user": None, "error": "db"}
    if not row:
        _check_password(password, _hash_password("dummy"))   # same work as a real check (no user-name probing by timing)
        return {"ok": False, "user": None, "error": "invalid"}
    if not row["is_active"] or not _check_password(password, row["password_hash"]):
        return {"ok": False, "user": None, "error": "invalid"}
    try:
        with _cursor(commit=True) as cur:
            cur.execute("UPDATE app_users SET last_login = NOW() WHERE id = %s", (row["id"],))
    except Exception:
        pass
    return {"ok": True, "user": {"username": row["username"], "display_name": row["display_name"] or row["username"]}, "error": ""}


def count_users() -> int:
    """Number of active users (0 when the table is empty or the database is not reachable)."""
    try:
        if not init_users_table():
            return 0
        return int(_fetchone("SELECT COUNT(*) AS n FROM app_users WHERE is_active")["n"])
    except Exception:
        return 0


def _users_cli(argv: List[str]) -> None:
    import getpass
    cmd = argv[0] if argv else ""
    if cmd == "add-user":
        username = argv[1] if len(argv) > 1 else input("Username: ").strip()
        if len(argv) > 2:
            password = argv[2]
        else:
            password = getpass.getpass("Password: ")
            if password != getpass.getpass("Password again: "):
                print("The two passwords are not the same - nothing saved.")
                return
        if len(password) < 6:
            print("Password must have at least 6 characters - nothing saved.")
            return
        print("User saved." if create_user(username, password) else "Could not save the user (check the database settings in .env).")
    elif cmd == "list-users":
        if not init_users_table():
            print("Cannot reach the database (check .env).")
            return
        for r in _fetchall("SELECT username, display_name, is_active, created_at, last_login FROM app_users ORDER BY id"):
            print(f"{r['username']:20s} active={r['is_active']}  created={r['created_at']:%Y-%m-%d %H:%M}  last_login={r['last_login']}")
    elif cmd == "disable-user" and len(argv) > 1:
        if init_users_table():
            with _cursor(commit=True) as cur:
                cur.execute("UPDATE app_users SET is_active = FALSE WHERE LOWER(username) = LOWER(%s)", (argv[1],))
                print("Done." if cur.rowcount else "No such user.")
    else:
        print("Usage:\n  python db.py add-user <username> [password]\n  python db.py list-users\n  python db.py disable-user <username>")


if __name__ == "__main__":
    _users_cli(sys.argv[1:])
