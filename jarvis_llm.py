# -*- coding: utf-8 -*-
"""
jarvis_llm.py - JARVIS powered by Groq (Llama) for the YES-TECH Crop Monitoring System.

How it works (no training needed):
  * The model (Llama on Groq) already understands language - English / Hindi / Marathi / Hinglish.
  * Your data stays in PostgreSQL. The model gets a few read-only TOOLS (find a place, overview,
    crop area, average / std-dev, comparison, trend, NDVI ...). It decides which tool to call,
    the tool runs a query through db.py and returns the real numbers.
  * Tables are built by code (exact numbers, no typing mistakes); the model only writes the
    short explanation around them.

Same interface as the old jarvis.py, so the dashboard only has to change its import:
    answer_query(query, user_name, history=None) -> {"text": str, "location_data": dict | None}
    get_greeting(user_name) -> str
    stream_text(text)  /  follow_latest(seconds)      (typing effect + auto-scroll helpers)

Settings (put in the same .env file as the database settings):
    GROQ_API_KEY=gsk_...                 (required)
    GROQ_MODEL=openai/gpt-oss-120b       (optional - first model to try)
"""
from __future__ import annotations

import html
import json
import os
import re
import statistics
import time
from datetime import datetime
from functools import lru_cache
from typing import Any, Dict, List, Optional, Tuple

import db      # loads the .env file (database + GROQ_API_KEY) and gives access to PostgreSQL

# ----------------------------------------------------------------------------------------------
# Settings
# ----------------------------------------------------------------------------------------------
# NOTE: Groq shut down llama-3.3-70b-versatile and llama-3.1-8b-instant on 16 Aug 2026 (free / developer tier),
# so they are no longer in this list. If your .env still has GROQ_MODEL=llama-..., change or delete that line.
_MODEL_CHAIN = [os.getenv("GROQ_MODEL", "").strip(), "openai/gpt-oss-120b", "openai/gpt-oss-20b"]
MODELS: List[str] = []
for _m in _MODEL_CHAIN:
    if _m and _m not in MODELS:
        MODELS.append(_m)
_DEAD_MODELS: set = set()    # models Groq answered "does not exist": skipped for the rest of this run

MAX_TOOL_ROUNDS = 5          # how many tool-call rounds one question may use
MAX_TOOL_CHARS = 3500        # a tool result sent back to the model is cut at this size (free-tier token limit)
HA_TO_ACRE = 2.47            # same factor the dashboard uses

KHARIF_CROPS = ["Paddy", "Cotton + Tur", "Soybean + Tur", "Soybean + Short Duration Pulses",
                "Maize + Bajra + Jowar", "Other Kharif Crops"]
RABI_CROPS = ["Rabi Jowar", "Wheat", "Gram", "Other Rabi Crops"]
TOTAL_CROP = {"Kharif": "Total Kharif Crops", "Rabi": "Total Rabi Crops"}
SEASON_CROPS = {"Kharif": KHARIF_CROPS, "Rabi": RABI_CROPS}
LEVELS = ["Division", "District", "Tehsil", "Circle"]
_DB_GROUP_COL = ["Division", "District", "Taluka", "Circle"]          # column names in crop_records
_CROP_ALIASES = {
    "rice": "Paddy", "dhan": "Paddy", "cotton": "Cotton + Tur", "kapus": "Cotton + Tur", "tur": "Cotton + Tur",
    "soybean": "Soybean + Tur", "soyabean": "Soybean + Tur", "soya": "Soybean + Tur",
    "maize": "Maize + Bajra + Jowar", "bajra": "Maize + Bajra + Jowar", "kharif jowar": "Maize + Bajra + Jowar",
    "jowar": "Rabi Jowar", "rabi jowar": "Rabi Jowar", "wheat": "Wheat", "gehu": "Wheat", "gehun": "Wheat",
    "chana": "Gram", "harbhara": "Gram", "gram": "Gram",
}


# ----------------------------------------------------------------------------------------------
# Small helpers
# ----------------------------------------------------------------------------------------------
def _clean(v: Any) -> Optional[str]:
    """Text or None. The model sometimes sends '', 'null', 'Select district' ... for 'not given'."""
    if v is None:
        return None
    s = str(v).strip()
    if not s or s.lower() in ("none", "null", "all", "any", "n/a", "na", "-") or s.lower().startswith("select "):
        return None
    return s


def _scope(a: Dict[str, Any]) -> Dict[str, Optional[str]]:
    """{'division','district','tehsil','circle'} from tool arguments (taluka / tahsil accepted too)."""
    sc = {
        "division": _clean(a.get("division")),
        "district": _clean(a.get("district")),
        "tehsil": _clean(a.get("tehsil") or a.get("tahsil") or a.get("taluka")),
        "circle": _clean(a.get("circle")),
    }
    # the model may give only a district: find its division
    if sc["district"] and not sc["division"]:
        r = _q("SELECT Division FROM crop_records WHERE District = %s AND Division IS NOT NULL LIMIT 1",
               (sc["district"],))
        if r:
            sc["division"] = r[0]["division"]
    # a tehsil without a district: find it
    if sc["tehsil"] and not sc["district"]:
        r = _q("SELECT Division, District FROM crop_records WHERE Taluka = %s AND District IS NOT NULL LIMIT 1",
               (sc["tehsil"],))
        if r:
            sc["division"], sc["district"] = r[0]["division"], r[0]["district"]
    return sc


def _scope_level(sc: Dict[str, Optional[str]]) -> int:
    """-1 = whole Maharashtra, 0 = Division, 1 = District, 2 = Tehsil, 3 = Circle."""
    if sc.get("circle"):
        return 3
    if sc.get("tehsil"):
        return 2
    if sc.get("district"):
        return 1
    if sc.get("division"):
        return 0
    return -1


def _scope_name(sc: Dict[str, Optional[str]]) -> str:
    return sc.get("circle") or sc.get("tehsil") or sc.get("district") or sc.get("division") or "Maharashtra"


def _scope_label(sc: Dict[str, Optional[str]]) -> str:
    lv = _scope_level(sc)
    return f"{_scope_name(sc)} ({LEVELS[lv]})" if lv >= 0 else "Maharashtra"


def _q(sql: str, params: Optional[Any] = None) -> List[Dict[str, Any]]:
    return db._fetchall(sql, params)


def _scope_sql(sc: Dict[str, Optional[str]]) -> Tuple[List[str], List[Any]]:
    conds: List[str] = []
    params: List[Any] = []
    if sc.get("division"):
        conds.append("Division = %s")
        params.append(sc["division"])
    if sc.get("district"):
        conds.append("District = %s")
        params.append(sc["district"])
    if sc.get("tehsil"):
        conds.append("(Taluka = %s OR Taluka = %s)")
        params.extend([sc["tehsil"], db.TAHSIL_ALIASES.get(sc["tehsil"], sc["tehsil"])])
    if sc.get("circle"):
        conds.append("Circle = %s")
        params.append(sc["circle"])
    return conds, params


def _year_start(year: Any) -> Optional[int]:
    try:
        return int(str(year).strip().split("-")[0])
    except (ValueError, TypeError):
        return None


def _norm_season(s: Any) -> Optional[str]:
    t = (_clean(s) or "").lower()
    if t.startswith("kh"):
        return "Kharif"
    if t.startswith("ra"):
        return "Rabi"
    return None


def _crop_season(crop: Optional[str]) -> Optional[str]:
    if not crop:
        return None
    if crop in RABI_CROPS or "Rabi" in crop:
        return "Rabi"
    if crop in KHARIF_CROPS or "Kharif" in crop:
        return "Kharif"
    return None


def _match_crop(text: Any) -> Optional[str]:
    """Exact crop name used in the database (accepts 'wheat', 'cotton', 'chana' ...). None if unknown."""
    t = (_clean(text) or "").lower()
    if not t:
        return None
    names = list(db.CROP_DB_COLUMN.keys())
    for n in names:
        if n.lower() == t:
            return n
    if t in _CROP_ALIASES:
        return _CROP_ALIASES[t]
    for n in names:
        if t in n.lower():
            return n
    return None


@lru_cache(maxsize=16)
def _latest_year_cached(season: str, stamp: int) -> Optional[str]:
    r = _q("SELECT Year FROM crop_records WHERE Season = %s AND Year IS NOT NULL "
           "ORDER BY Year_Start DESC LIMIT 1", (season,))
    return r[0]["year"] if r else None


def _latest_year(season: str) -> Optional[str]:
    return _latest_year_cached(season, int(time.time() // 300))      # re-read every 5 minutes


def _resolve(season: Any, year: Any, crop: Optional[str] = None) -> Tuple[str, str, bool]:
    """(season, year, assumed). Missing season -> from the crop, else Kharif; missing year -> latest in DB."""
    s = _norm_season(season) or _crop_season(crop)
    assumed = False
    if not s:
        s, assumed = "Kharif", True
    y = _clean(year)
    if y:
        y = y.replace("–", "-").replace("/", "-")
        # DB uses one pattern for both seasons: 2024 / 2024-2025 -> 2024-25
        _ys = _year_start(y)
        if _ys and re.fullmatch(r"\d{4}(-\d{2}|-\d{4})?", y):
            y = f"{_ys}-{str(_ys + 1)[-2:]}"
    else:
        y = _latest_year(s) or "2025-26"
        assumed = True
    return s, y, assumed


def _fmt(v: Optional[float], d: int = 2) -> str:
    return "—" if v is None else f"{v:,.{d}f}"


def _hier(sc: Dict[str, Optional[str]]) -> str:
    parts = []
    if sc.get("division"):
        parts.append(f"{sc['division']} Division")
    if sc.get("district"):
        parts.append(f"{sc['district']} District")
    if sc.get("tehsil"):
        parts.append(f"{sc['tehsil']} Tehsil")
    if sc.get("circle"):
        parts.append(f"{sc['circle']} Circle")
    return " ➜ ".join(parts) if parts else "Maharashtra"


def _payload(sc: Dict[str, Optional[str]], season: str, year: str, crop: str = "") -> Optional[Dict[str, Any]]:
    """What the dashboard's 'Load in 3D Record Book' button needs."""
    if not sc.get("division"):
        return None
    return {
        "division": sc["division"],
        "district": sc.get("district") or "Select district",
        "tehsil": sc.get("tehsil") or "Select tehsil",
        "circle": sc.get("circle") or "Select circle",
        "season": season, "year": year, "crop": crop,
    }


# ----------------------------------------------------------------------------------------------
# Grouped data for statistics / comparison / trend (one SQL query per level)
# ----------------------------------------------------------------------------------------------
def _needed_columns(season: str) -> List[Tuple[str, str]]:
    """[(crop display name, db column)] = the individual crops of the season + their total."""
    names = SEASON_CROPS[season] + [TOTAL_CROP[season]]
    return [(n, db.CROP_DB_COLUMN[n]) for n in names]


def _effective(vals: Dict[str, float], season: str) -> Dict[str, float]:
    """Total can never be smaller than the sum of the individual crops (same rule as the dashboard)."""
    out = dict(vals)
    ssum = sum(vals.get(c, 0.0) for c in SEASON_CROPS[season])
    t = TOTAL_CROP[season]
    out[t] = max(vals.get(t, 0.0), ssum)
    return out


def _group_level(level_idx: int, sc: Dict[str, Optional[str]], season: str, year: str
                 ) -> List[Tuple[str, Dict[str, float]]]:
    """[(unit name, {crop: area_ha})] for every unit of `level_idx` inside the scope."""
    cols = _needed_columns(season)
    gcols = _DB_GROUP_COL[: level_idx + 1]
    sums = ", ".join(f"COALESCE(SUM({c}), 0) AS s{i}" for i, (_n, c) in enumerate(cols))
    conds, params = _scope_sql(sc)
    conds = ["Season = %s", "(Year = %s OR Year_Start = %s)"] + conds
    params = [season, year, _year_start(year)] + params
    for g in gcols:
        conds.append(f"{g} IS NOT NULL")
    if level_idx == 3:
        conds.append("Circle != '0' AND Circle != ''")
    sql = (f"SELECT {', '.join(gcols)}, {sums} FROM crop_records WHERE {' AND '.join(conds)} "
           f"GROUP BY {', '.join(gcols)}")
    rows = _q(sql, params)
    out: List[Tuple[str, Dict[str, float]]] = []
    for r in rows:
        vals = {n: float(r[f"s{i}"] or 0.0) for i, (n, _c) in enumerate(cols)}
        name = str(r[gcols[-1].lower()])
        if level_idx in (2, 3):                                       # tehsil / circle names repeat
            name = f"{name} ({r['district']})" if level_idx == 2 else f"{name} ({r['taluka']})"
        out.append((name, _effective(vals, season)))
    return out


def _stat_block(vals: List[Tuple[str, float]]) -> Optional[Dict[str, Any]]:
    rep = [(n, v) for n, v in vals if v and v > 0]
    if not rep:
        return None
    nums = [v for _n, v in rep]
    mean = sum(nums) / len(nums)
    return {
        "n": len(nums), "total": sum(nums), "mean": mean,
        "std": statistics.pstdev(nums) if len(nums) > 1 else 0.0,
        "median": statistics.median(nums),
        "hi": max(rep, key=lambda r: r[1]), "lo": min(rep, key=lambda r: r[1]),
    }


_STATS_GUIDE = (
    "📘 **Column guide**\n\n"
    "- **Reporting / Total** - units with area > 0 ha, out of all units of that level "
    "(e.g. 6 / 8 = 6 of the 8 divisions grow this crop).\n"
    "- **Total (ha)** - sum of the area of all units.\n"
    "- **Average (ha)** - Total ÷ reporting units (typical size of one unit).\n"
    "- **Median (ha)** - the middle value; not pulled up by one very large unit.\n"
    "- **Std Dev (ha)** - how far the units differ from the average (bigger = more spread).\n"
    "- Units with 0 ha are left out of Average, Median and Std Dev (population σ)."
)


def _unit_list(level_idx: int, vals: List[Tuple[str, float]], mean: Optional[float], limit: int = 40) -> str:
    lvl = LEVELS[level_idx]
    ranked = sorted(vals, key=lambda r: r[1], reverse=True)
    if len(ranked) > limit:
        shown, note = ranked[:10], f" (top 10 of {len(ranked)})"
    else:
        shown, note = ranked, ""
    rows = [f"| # | {lvl} | Area (ha) | vs Average |", "| :-: | :--- | ---: | :-: |"]
    for k, (nm, v) in enumerate(shown, 1):
        if v > 0:
            vs = f"{(v - mean) / mean * 100:+.1f}%" if mean else "—"
            rows.append(f"| {k} | **{nm}** | {v:,.2f} | {vs} |")
        else:
            rows.append(f"| {k} | **{nm}** | — | not reported |")
    return f"#### 🧾 {lvl}-wise values, highest first{note}\n\n" + "\n".join(rows)


def _unit_matrix(level_idx: int, units: List[Tuple[str, Dict[str, float]]], crops: List[str],
                 limit: int = 40) -> str:
    lvl = LEVELS[level_idx]
    if len(units) > limit:
        return (f"#### 🧾 {lvl}-wise area (ha)\n\nℹ️ *{len(units)} units - too many for one table. "
                f"Ask for one crop to see the ranked list.*")
    order = sorted(units, key=lambda u: u[1].get(crops[-1], 0.0), reverse=True)
    rows = [f"| {lvl} | " + " | ".join(crops) + " |", "| :--- | " + " | ".join("---:" for _ in crops) + " |"]
    for nm, vals in order:
        cells = [(f"{vals.get(c, 0):,.0f}" if vals.get(c, 0) > 0 else "—") for c in crops]
        rows.append(f"| **{nm}** | " + " | ".join(cells) + " |")
    return f"#### 🧾 {lvl}-wise area in ha, highest total first\n\n" + "\n".join(rows)


# ----------------------------------------------------------------------------------------------
# TOOLS  (each returns a dict for the model; optional "_display" = markdown shown to the user as is)
# ----------------------------------------------------------------------------------------------
@lru_cache(maxsize=256)
def _search_cached(name: str, stamp: int) -> Tuple[Tuple[Tuple[str, str], ...], ...]:
    res = db.search_locations(name, limit=10)
    return tuple(tuple(sorted(r.items())) for r in res)


def t_find_location(a: Dict[str, Any]) -> Dict[str, Any]:
    name = _clean(a.get("name"))
    if not name:
        return {"error": "name is required"}
    rows = [dict(r) for r in _search_cached(name.lower(), int(time.time() // 600))]
    lvl = (_clean(a.get("level")) or "").lower()
    if lvl:
        rows = [r for r in rows if str(r.get("level", "")).lower() == lvl] or rows
    out = [{"level": r["level"], "name": r["name"], "division": r["division"], "district": r["district"],
            "tehsil": r["tehsil"], "circle": r["circle"]} for r in rows[:8]]
    if not out:
        return {"matches": [], "note": "No place with this name. Try another spelling."}
    return {"matches": out}


def t_list_units(a: Dict[str, Any]) -> Dict[str, Any]:
    sc = _scope(a)
    level = (_clean(a.get("level")) or "").lower()
    if level.startswith("division"):
        items = db.get_all_divisions()
    elif level.startswith("district"):
        items = db.get_districts_in_division(sc["division"]) if sc["division"] else \
            [r["district"] for r in _q("SELECT DISTINCT District FROM crop_records WHERE District IS NOT NULL ORDER BY District")]
    elif level.startswith(("tehsil", "tahsil", "taluka")):
        items = db.get_tahsils_in_district(sc["district"]) if sc["district"] else []
    elif level.startswith("circle"):
        items = db.get_circles_in_tehsil(sc["tehsil"]) if sc["tehsil"] else []
    else:
        return {"error": "level must be divisions, districts, tehsils or circles"}
    return {"count": len(items), "names": items[:60],
            "_display": f"**{level.title() if level else 'Units'} ({len(items)}):** " + ", ".join(items[:200]) if items else ""}


def t_periods(a: Dict[str, Any]) -> Dict[str, Any]:
    rows = _q("SELECT Season, Year, MAX(Year_Start) AS ys FROM crop_records WHERE Year IS NOT NULL "
              "GROUP BY Season, Year ORDER BY Season, MAX(Year_Start)")
    out: Dict[str, List[str]] = {}
    for r in rows:
        out.setdefault(r["season"], []).append(r["year"])
    return {"available": out}


def _period_rows(sc: Dict[str, Optional[str]]) -> List[Tuple[str, str, float]]:
    conds, params = _scope_sql(sc)
    where = ("WHERE Year IS NOT NULL" + "".join(f" AND {c}" for c in conds))
    sql = ("SELECT Season, Year, MAX(Year_Start) AS ys, "
           "SUM(CASE WHEN Season = 'Kharif' THEN COALESCE(Total_Kharif, 0) "
           "ELSE COALESCE(Total_Rabi, 0) END) AS total "
           f"FROM crop_records {where} GROUP BY Season, Year ORDER BY Season, MAX(Year_Start) DESC")
    out = []
    for r in _q(sql, params):
        if r["total"] and float(r["total"]) > 0:
            out.append((r["season"], r["year"], float(r["total"])))
    return out


def t_overview(a: Dict[str, Any]) -> Dict[str, Any]:
    sc = _scope(a)
    if not sc["division"]:
        return {"error": "division is required (use find_location first)"}
    season_in, year_in = _norm_season(a.get("season")), _clean(a.get("year"))
    periods_md, period_note = "", ""
    if not season_in and not year_in:
        periods = _period_rows(sc)
        if periods:
            kh = [p for p in periods if p[0] == "Kharif"] or periods
            season, year = kh[0][0], kh[0][1]
            rows = ["| Season | Year | Total area (ha) | Area (Acre) |", "| :-: | :-: | ---: | ---: |"]
            for s_, y_, v_ in sorted(periods, key=lambda p: (p[0] != "Kharif", -(_year_start(p[1]) or 0))):
                star = " ⭐" if (s_, y_) == (season, year) else ""
                rows.append(f"| {s_} | `{y_}`{star} | {v_:,.2f} | {v_ * HA_TO_ACRE:,.2f} |")
            periods_md = ("**🗓️ Season & year-wise total area:**\n\n" + "\n".join(rows)
                          + f"\n\n💡 *Crop details above are for the latest Kharif year ({year}). "
                            f"Ask for any other season / year.*")
            period_note = f"user gave no season/year; showing latest Kharif {year}; all periods table shown"
        else:
            season, year, _ = _resolve(None, None)
    else:
        season, year, _ = _resolve(season_in, year_in)
    ov = db.get_location_overview(sc["division"], sc["district"], sc["tehsil"], sc["circle"], season, year)
    if not ov or (not ov.get("total_area_ha") and not any(c["area_ha"] for c in ov.get("crops", []))):
        return {"error": f"No records for {_scope_label(sc)} in {season} {year}.", "_loc": (sc, season, year, "")}
    tbl = ["| Crop | Area (ha) | Area (Acre) | Share |", "| :--- | ---: | ---: | :-: |"]
    for c in ov["crops"]:
        tbl.append(f"| {c['crop']} | {c['area_ha']:,.2f} | {c['area_acre']:,.2f} | {c['pct']}% |")
    subs = ov.get("sub_locations") or []
    sub_txt = f"\n\n**{ov['sub_type']} ({len(subs)}):** " + ", ".join(subs[:60]) + (" …" if len(subs) > 60 else "") if subs else ""
    display = (f"### 📍 {ov['name']} ({ov['level']} Level)\n\n🏛️ **Hierarchy:** {_hier(sc)}\n\n"
               f"📅 **Season & Year:** `{season} {year}`\n\n"
               f"🌾 **Total Cultivated Area: {ov['total_area_ha']:,.2f} ha** ({ov['total_area_acre']:,.2f} acres)\n\n"
               f"**Major Crops Cultivated:**\n\n" + "\n".join(tbl) + sub_txt
               + (f"\n\n{periods_md}" if periods_md else ""))
    return {
        "level": ov["level"], "name": ov["name"], "season": season, "year": year,
        "total_ha": round(ov["total_area_ha"], 2),
        "top_crops": [(c["crop"], round(c["area_ha"], 2), c["pct"]) for c in ov["crops"][:3]],
        "sub_units": len(subs), "note": period_note, "table_shown_to_user": True,
        "_display": display, "_loc": (sc, season, year, ""),
    }


def t_crop_area(a: Dict[str, Any]) -> Dict[str, Any]:
    sc = _scope(a)
    crop = _match_crop(a.get("crop"))
    if not crop:
        return {"error": "unknown crop. Valid: " + ", ".join(db.CROP_DB_COLUMN.keys())}
    if not sc["division"]:
        return {"error": "division is required (use find_location first)"}
    season, year, assumed = _resolve(a.get("season"), a.get("year"), crop)
    area, level = db.get_crop_area(sc["division"], sc["district"], sc["tehsil"], sc["circle"], year, season, crop)
    if area is None:
        return {"error": f"No record for {crop} in {_scope_label(sc)} for {season} {year}.",
                "_loc": (sc, season, year, crop)}
    return {"crop": crop, "place": _scope_label(sc), "season": season, "year": year,
            "area_ha": round(area, 2), "area_acre": round(area * HA_TO_ACRE, 2),
            "period_was_assumed": assumed, "_loc": (sc, season, year, crop)}


def _loc_list(a: Dict[str, Any]) -> List[Dict[str, Optional[str]]]:
    out = []
    for loc in (a.get("locations") or [])[:4]:
        if isinstance(loc, dict):
            out.append(_scope(loc))
    return out


def t_compare_locations(a: Dict[str, Any]) -> Dict[str, Any]:
    locs = [l for l in _loc_list(a) if l["division"]]
    if len(locs) < 2:
        return {"error": "give at least two locations (division/district/tehsil/circle each)"}
    crop_in = _clean(a.get("crop"))
    crop = None if (not crop_in or crop_in.upper() == "ALL") else _match_crop(crop_in)
    if crop_in and crop_in.upper() != "ALL" and not crop:
        return {"error": "unknown crop. Valid: " + ", ".join(db.CROP_DB_COLUMN.keys())}
    season, year, assumed = _resolve(a.get("season"), a.get("year"), crop)
    names = [_scope_label(l) for l in locs]
    data = []
    for l in locs:
        sm = db.get_location_crops_summary(l["division"], l["district"], l["tehsil"], l["circle"], year, season)
        data.append(_effective(sm, season) if sm else {})
    crops = [crop] if crop else SEASON_CROPS[season] + [TOTAL_CROP[season]]
    two = len(locs) == 2
    head = "| Crop | " + " | ".join(f"{n} (ha)" for n in names) + (" | Difference (ha) | Higher in |" if two else " |")
    sep = "| :--- | " + " | ".join("---:" for _ in names) + (" | ---: | :-: |" if two else " |")
    rows = [head, sep]
    summary = {}
    for c in crops:
        v = [d.get(c) for d in data]
        cells = " | ".join(f"{x:,.2f}" if x else "—" for x in v)
        label = f"**{c}**"
        if two:
            diff = (v[0] or 0) - (v[1] or 0)
            higher = _scope_name(locs[0]) if diff > 0 else (_scope_name(locs[1]) if diff < 0 else "—")
            rows.append(f"| {label} | {cells} | {abs(diff):,.2f} | {higher} |")
        else:
            rows.append(f"| {label} | {cells} |")
        summary[c] = [round(x or 0, 2) for x in v]
    hier = "\n".join(f"- 🏛️ **{_scope_name(l)}:** {_hier(l)}" for l in locs)
    display = f"### ⚖️ Comparison — `{season} {year}`\n\n{hier}\n\n" + "\n".join(rows)
    return {"places": names, "season": season, "year": year, "values_ha": summary,
            "period_was_assumed": assumed, "table_shown_to_user": True,
            "_display": display, "_loc": (locs[0], season, year, crop or "")}


def t_crop_statistics(a: Dict[str, Any]) -> Dict[str, Any]:
    sc = _scope(a)
    crop_in = _clean(a.get("crop"))
    all_crops = (not crop_in) or crop_in.upper() == "ALL"
    crop = None if all_crops else _match_crop(crop_in)
    if not all_crops and not crop:
        return {"error": "unknown crop. Valid: " + ", ".join(db.CROP_DB_COLUMN.keys())}
    season, year, assumed = _resolve(a.get("season"), a.get("year"), crop)
    cur = _scope_level(sc)
    if cur >= 3:
        return {"error": f"{_scope_name(sc)} is a Circle - the lowest level, nothing smaller to compare."}
    asked = []
    for x in (a.get("levels") or []):
        t = str(x).strip().lower()
        for i, nm in enumerate(LEVELS):
            if t.startswith(nm.lower()[:4]) or (nm == "Tehsil" and t.startswith(("tah", "talu"))):
                asked.append(i)
    levels = [i for i in sorted(set(asked)) if i > cur] or list(range(cur + 1, 4))
    crops_list = SEASON_CROPS[season] + [TOTAL_CROP[season]]
    parts, model_out = [], {}
    place = _scope_label(sc)
    for i in levels:
        units = _group_level(i, sc, season, year)
        if not units:
            continue
        lvl = LEVELS[i]
        if all_crops:
            rows = ["| Crop | Reporting / Total | Total (ha) | Average (ha) | Median (ha) | Std Dev (ha) |",
                    "| :--- | :-: | ---: | ---: | ---: | ---: |"]
            for c in crops_list:
                st = _stat_block([(nm, v.get(c, 0.0)) for nm, v in units])
                if not st:
                    rows.append(f"| **{c}** | 0 / {len(units)} | — | — | — | — |")
                else:
                    rows.append(f"| **{c}** | {st['n']} / {len(units)} | {st['total']:,.2f} | {st['mean']:,.2f} | "
                                f"{st['median']:,.2f} | {st['std']:,.2f} |")
            parts.append(f"#### 📍 {lvl}-level statistics ({len(units)} units in {place})\n\n" + "\n".join(rows)
                         + "\n\n" + _unit_matrix(i, units, crops_list))
            tot = _stat_block([(nm, v.get(crops_list[-1], 0.0)) for nm, v in units])
            if tot:
                model_out[lvl] = {"units": len(units), "total_crops_avg": round(tot["mean"], 1),
                                  "std": round(tot["std"], 1), "highest": [tot["hi"][0], round(tot["hi"][1], 1)],
                                  "lowest": [tot["lo"][0], round(tot["lo"][1], 1)]}
        else:
            vals = [(nm, v.get(crop, 0.0)) for nm, v in units]
            st = _stat_block(vals)
            if not st:
                parts.append(f"#### 📍 {lvl}-level statistics\n\nℹ️ No unit reports {crop}.")
                continue
            parts.append(
                f"#### 📍 {lvl}-level statistics ({len(units)} units in {place})\n\n"
                "| Reporting / Total | Total (ha) | Average (ha) | Median (ha) | Std Dev (ha) |\n"
                "| :-: | ---: | ---: | ---: | ---: |\n"
                f"| {st['n']} / {len(units)} | {st['total']:,.2f} | {st['mean']:,.2f} | {st['median']:,.2f} | {st['std']:,.2f} |\n\n"
                + _unit_list(i, vals, st["mean"]))
            model_out[lvl] = {"units": len(units), "reporting": st["n"], "average": round(st["mean"], 1),
                              "median": round(st["median"], 1), "std": round(st["std"], 1),
                              "highest": [st["hi"][0], round(st["hi"][1], 1)],
                              "lowest": [st["lo"][0], round(st["lo"][1], 1)]}
    if not parts:
        return {"error": f"No records for {season} {year} under {place}."}
    title = f"### 📊 {'All crops' if all_crops else crop} — Average & Standard Deviation in {place}\n\n📅 `{season} {year}`"
    display = title + "\n\n" + "\n\n".join(parts) + "\n\n" + _STATS_GUIDE
    return {"place": place, "crop": crop or "ALL", "season": season, "year": year, "stats_ha": model_out,
            "period_was_assumed": assumed, "table_shown_to_user": True,
            "_display": display, "_loc": (sc, season, year, crop or "")}


def t_crop_trend(a: Dict[str, Any]) -> Dict[str, Any]:
    sc = _scope(a)
    crop = _match_crop(a.get("crop")) if _clean(a.get("crop")) and str(a.get("crop")).upper() != "ALL" else None
    seasons = [_norm_season(a.get("season")) or _crop_season(crop)]
    seasons = [s for s in seasons if s] or ["Kharif", "Rabi"]
    conds0, params0 = _scope_sql(sc)
    blocks, model_out, forecast_out = [], {}, {}
    for s in seasons:
        name = crop or TOTAL_CROP[s]
        col = db.CROP_DB_COLUMN[name]
        conds = ["Season = %s", "Year IS NOT NULL"] + conds0
        sql = (f"SELECT Year, MAX(Year_Start) AS ys, COALESCE(SUM({col}), 0) AS v, "
               + ", ".join(f"COALESCE(SUM({db.CROP_DB_COLUMN[c]}), 0) AS i{k}" for k, c in enumerate(SEASON_CROPS[s]))
               + f" FROM crop_records WHERE {' AND '.join(conds)} GROUP BY Year ORDER BY MAX(Year_Start)")
        rows = _q(sql, [s] + params0)
        series = []
        ys_pts = []
        for r in rows:
            v = float(r["v"] or 0.0)
            if name == TOTAL_CROP[s]:
                v = max(v, sum(float(r[f"i{k}"] or 0.0) for k in range(len(SEASON_CROPS[s]))))
            if v > 0:
                series.append((r["year"], v))
                ys_pts.append((r["ys"], v))
        if not series:
            continue
        tbl = ["| Year | Area (ha) | Change vs previous year |", "| :-: | ---: | :-: |"]
        prev = None
        for y, v in series:
            ch = f"{(v - prev) / prev * 100:+.1f}%" if prev else "—"
            tbl.append(f"| `{y}` | {v:,.2f} | {ch} |")
            prev = v
        blocks.append(f"#### 📈 {name} — {s} ({_scope_label(sc)})\n\n" + "\n".join(tbl))
        model_out[f"{s}: {name}"] = [(y, round(v, 1)) for y, v in series]
        # Estimate ONLY for a year that is NOT in the database (linear trend of the recorded years).
        pts = [(int(a_), b_) for a_, b_ in ys_pts if a_ is not None]
        if len(pts) >= 3:
            req_ys = _year_start(a.get("year")) if _clean(a.get("year")) else None
            target = req_ys if req_ys is not None else max(x for x, _ in pts) + 1
            if target not in {x for x, _ in pts}:
                n_ = len(pts)
                mx = sum(x for x, _ in pts) / n_
                my = sum(y_ for _, y_ in pts) / n_
                den = sum((x - mx) ** 2 for x, _ in pts)
                if den:
                    sl = sum((x - mx) * (y_ - my) for x, y_ in pts) / den
                    est = max(0.0, my + sl * (target - mx))
                    forecast_out[f"{s}: {name}"] = {
                        "year": f"{target}-{(target + 1) % 100:02d}",
                        "estimated_area_ha": round(est, 1),
                        "label": "ESTIMATE (linear trend of recorded years), NOT recorded data - this year is not in the database"}
    if not blocks:
        return {"error": f"No records found for {_scope_label(sc)}."}
    last_s = seasons[-1]
    if forecast_out:
        model_out["forecast_estimate"] = forecast_out
    return {"trend_ha": model_out, "table_shown_to_user": True,
            "_display": "### 📈 Year-wise trend\n\n" + "\n\n".join(blocks),
            "_loc": (sc, last_s, _latest_year(last_s) or "", crop or "")}


def t_ndvi_summary(a: Dict[str, Any]) -> Dict[str, Any]:
    if not db.ndvi_table_ready():
        return {"error": "The NDVI table is not loaded in the database."}
    sc = _scope(a)
    years = [int(y) for y in (a.get("years") or []) if str(y).isdigit()] or None
    months = [int(m) for m in (a.get("months") or []) if str(m).isdigit()] or None
    r = db.get_ndvi_analysis(sc["division"], sc["district"], sc["tehsil"], sc["circle"], years, months)
    if not r["meta"]["rows"]:
        return {"error": f"No NDVI readings for {_scope_label(sc)}."}

    def f(v, d=3):
        return "—" if v is None else f"{v:.{d}f}"
    yr = ["| Year | NDVI | NDWI | VCI % | MAI % |", "| :-: | ---: | ---: | ---: | ---: |"]
    for y in r["yearly"]:
        yr.append(f"| {y['year']} | {f(y['ndvi'])} | {f(y['ndwi'])} | {f(y['vci'], 1)} | {f(y['mai'], 1)} |")
    cats = ["| Index | Good | Moderate | Poor |", "| :--- | ---: | ---: | ---: |"]
    for k in ("ndvi", "ndwi", "vci"):
        c = r["cats"][k]
        cats.append(f"| {k.upper()} | {c['good']:,} | {c['moderate']:,} | {c['poor']:,} |")
    level, rank = r["rank"]
    rk = ""
    if rank:
        top, low = rank[:5], rank[-5:][::-1]
        rows = [f"| Rank | {level.title()} | District | Avg NDVI |", "| :-: | :--- | :--- | ---: |"]
        for i, x in enumerate(top, 1):
            rows.append(f"| {i} | {x['name']} | {x['district']} | {x['avg']:.3f} |")
        rows.append("| … | | | |")
        for x in low:
            rows.append(f"| {len(rank) - low.index(x)} | {x['name']} | {x['district']} | {x['avg']:.3f} |")
        rk = f"#### 🏅 {level.title()}s by average NDVI (best 5 and weakest 5)\n\n" + "\n".join(rows)
    display = (f"### 🛰️ Satellite indices — {_scope_label(sc)}\n\n"
               f"📊 {r['meta']['rows']:,} readings from {r['meta']['circles']:,} circles\n\n"
               "#### Year-wise averages\n\n" + "\n".join(yr) + "\n\n#### Reading categories (count)\n\n"
               + "\n".join(cats) + ("\n\n" + rk if rk else ""))
    return {"place": _scope_label(sc), "readings": r["meta"]["rows"],
            "yearly": [(y["year"], None if y["ndvi"] is None else round(y["ndvi"], 3),
                        None if y["vci"] is None else round(y["vci"], 1)) for y in r["yearly"][-8:]],
            "table_shown_to_user": True, "_display": display}


TOOL_FUNCS = {
    "find_location": t_find_location, "list_units": t_list_units, "available_periods": t_periods,
    "location_overview": t_overview, "crop_area": t_crop_area, "compare_locations": t_compare_locations,
    "crop_statistics": t_crop_statistics, "crop_trend": t_crop_trend, "ndvi_summary": t_ndvi_summary,
}

_S = {"type": "string"}


def _scope_props(extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    p = {"division": _S, "district": _S, "tehsil": _S, "circle": _S}
    p.update(extra or {})
    return p


_SEASON = {"type": "string", "enum": ["Kharif", "Rabi"]}
TOOLS = [
    {"type": "function", "function": {
        "name": "find_location", "description": "Find a Division/District/Tehsil/Circle by name. Always use first for any place.",
        "parameters": {"type": "object", "properties": {"name": _S, "level": {"type": "string", "enum": LEVELS}},
                       "required": ["name"]}}},
    {"type": "function", "function": {
        "name": "list_units", "description": "List divisions, districts, tehsils or circles (inside a place).",
        "parameters": {"type": "object", "properties": _scope_props(
            {"level": {"type": "string", "enum": ["divisions", "districts", "tehsils", "circles"]}}), "required": ["level"]}}},
    {"type": "function", "function": {
        "name": "available_periods", "description": "Seasons and years that have data.",
        "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {
        "name": "location_overview",
        "description": "Full overview of one place: total area + every crop + sub-units. Leave season and year empty if the user gave none.",
        "parameters": {"type": "object", "properties": _scope_props({"season": _SEASON, "year": _S}),
                       "required": ["division"]}}},
    {"type": "function", "function": {
        "name": "crop_area", "description": "Area (ha) of ONE crop in one place.",
        "parameters": {"type": "object", "properties": _scope_props({"crop": _S, "season": _SEASON, "year": _S}),
                       "required": ["division", "crop"]}}},
    {"type": "function", "function": {
        "name": "compare_locations",
        "description": "Compare 2-4 places crop by crop (crop=ALL or one crop). Each location = division/district/tehsil/circle.",
        "parameters": {"type": "object", "properties": {
            "locations": {"type": "array", "items": {"type": "object", "properties": _scope_props()}},
            "crop": _S, "season": _SEASON, "year": _S}, "required": ["locations"]}}},
    {"type": "function", "function": {
        "name": "crop_statistics",
        "description": "Average, median, std-dev, highest/lowest unit of a crop (or crop=ALL) at Division, District, Tehsil and Circle level inside a place (no place = all Maharashtra).",
        "parameters": {"type": "object", "properties": _scope_props(
            {"crop": _S, "season": _SEASON, "year": _S,
             "levels": {"type": "array", "items": {"type": "string", "enum": LEVELS}}})}}},
    {"type": "function", "function": {
        "name": "crop_trend", "description": "Area of a crop (or total) year by year for a place, with % change. Always returns recorded data from the database. Only if the asked year (e.g. 2026-27) is not in the database, also returns an ESTIMATE in forecast_estimate.",
        "parameters": {"type": "object", "properties": _scope_props({"crop": _S, "season": _SEASON, "year": _S})}}},
    {"type": "function", "function": {
        "name": "ndvi_summary", "description": "Satellite indices NDVI, NDWI, VCI, MAI, rainfall for a place (tehsil = taluka).",
        "parameters": {"type": "object", "properties": _scope_props(
            {"years": {"type": "array", "items": {"type": "integer"}},
             "months": {"type": "array", "items": {"type": "integer"}}})}}},
]


def _run_tool(name: str, args: Dict[str, Any]) -> Dict[str, Any]:
    fn = TOOL_FUNCS.get(name)
    if not fn:
        return {"error": f"unknown tool {name}"}
    try:
        return fn(args or {})
    except Exception as e:                                    # a bad query must never crash the chat
        return {"error": f"{type(e).__name__}: {str(e)[:160]}"}


# ----------------------------------------------------------------------------------------------
# Prompt
# ----------------------------------------------------------------------------------------------
def _system_prompt(user_name: str) -> str:
    return f"""You are JARVIS, the AI assistant of the YES-TECH Crop Monitoring System (MRSAC), Maharashtra. You are an expert on this system's crop and satellite data AND a helpful general-knowledge assistant who can answer any question. User: {user_name}. Today: {datetime.now():%d %b %Y}.
DATA: crop sown area in hectares (1 ha = 2.47 acre). Hierarchy: Division > District > Tehsil (Tahsil/Taluka) > Circle. Seasons: Kharif and Rabi - both use the same year pattern like 2024-25 (2019-20 ... 2025-26). Kharif crops: {', '.join(KHARIF_CROPS)}. Rabi crops: {', '.join(RABI_CROPS)}. Totals: "{TOTAL_CROP['Kharif']}", "{TOTAL_CROP['Rabi']}". Satellite: NDVI (greenness; <0.4 poor, 0.4-0.5 moderate, >=0.5 good), NDWI (water; <0.4 poor, 0.4-0.6 moderate, >=0.6 good), VCI % (<35 poor, 35-50 moderate, >=50 good), MAI (moisture adequacy), rainfall.
RULES:
1. Every crop-area, NDVI / NDWI / VCI / MAI and rainfall number of THIS system must come from a tool. Never guess or use memory for those. If a tool says no data, say so (except for the labelled trend-based estimate allowed in Rule 9).
2. For any place call find_location first, then pass the division/district/tehsil/circle it returns.
3. A name can exist at several levels (e.g. Nagpur = Division and District). Use the level the user said; if they did not say, use the District and add one line that a Division with the same name exists.
4. Average / std-dev / median / spread -> crop_statistics. Comparison of places -> compare_locations. Year-wise change -> crop_trend. NDVI/VCI/rain -> ndvi_summary.
5. If the user gives no season/year for a place overview, call location_overview without them. Never assume a year yourself.
6. Tables returned by tools are shown to the user automatically BELOW your text. Do not repeat the tables; write 2-5 short lines: the direct answer, key numbers, and one useful insight.
7. Reply in the user's language (English, Hindi, Marathi or Hinglish). Short, friendly, plain text with a little markdown. Say ha and acres.
8. YOU CAN ANSWER EVERYTHING ELSE TOO. Anything that is not about this system's data - general knowledge (India's population, geography, history, science, festivals and dates, health, technology, sports, maths, translation, writing help, general farming advice) and chit-chat - answer directly and helpfully from your own knowledge, WITHOUT tools. NEVER refuse such a question and never say that you can only talk about YES-TECH, crops or satellite data. Keep it short (2-5 lines). For facts that change over time (population, prices, records, office holders, upcoming dates) give your best known figure or date, say it is approximate / as per your latest knowledge, and suggest an official source if it matters. If you truly do not know, say so honestly instead of inventing. Do not present such general facts as coming from the MRSAC database.
9. Year availability check: If the requested year/season HAS data in the database, always return the actual recorded value from the tool. Never replace it with a trend or estimate. If the requested year/season has NO data in the database (e.g. a future year like 2026-27), then and only then give the trend-based estimate returned by crop_trend (forecast field). Say clearly: "This year is not in the database. Estimated (trend-based) value: X lakh ha. This is not recorded data." If no forecast is available from the tool, say "No recorded data or estimate is available for this year." Never calculate or guess the number yourself."""


# ----------------------------------------------------------------------------------------------
# Groq conversation loop
# ----------------------------------------------------------------------------------------------
def _api_key() -> Optional[str]:
    k = os.getenv("GROQ_API_KEY", "").strip().strip('"').strip("'")
    if k:
        return k
    try:
        import streamlit as st
        return str(st.secrets.get("GROQ_API_KEY", "")).strip() or None
    except Exception:
        return None


def _get_client():
    from groq import Groq
    return Groq(api_key=_api_key(), timeout=45.0, max_retries=1)


def _history_msgs(history: Optional[List[Dict[str, Any]]]) -> List[Dict[str, str]]:
    """Last few turns as plain short text (tables cut away) so follow-up questions work cheaply."""
    out: List[Dict[str, str]] = []
    for m in (history or [])[-8:]:
        if m.get("greeting") or m.get("role") not in ("user", "assistant"):
            continue
        txt = str(m.get("content", ""))
        if m["role"] == "assistant" and re.search(r"\bI can only (provide|help)\b.{0,80}(YES-TECH|crop)", txt, re.I | re.S):
            if out and out[-1]["role"] == "user":      # an old "I can only talk about crops" refusal:
                out.pop()                              # forget that question + refusal, so the model does not copy it
            continue
        if m["role"] == "assistant":
            txt = re.split(r"\n\n\|", txt)[0]                   # drop tables
            txt = re.sub(r"[#`*_]", "", txt).strip()[:300]
        else:
            txt = txt[:300]
        if txt:
            out.append({"role": m["role"], "content": txt})
    while out and out[0]["role"] != "user":
        out.pop(0)
    return out


def _err_kind(e: Exception) -> str:
    code = getattr(e, "status_code", None)
    msg = str(e).lower()
    if code == 429 or "rate limit" in msg or "rate_limit" in msg:
        return "rate"
    if "tool_use_failed" in msg or "failed to call a function" in msg or (code == 400 and "tool" in msg):
        return "tool"
    if code in (401, 403) and "model" not in msg:
        return "auth"
    if code in (400, 403, 404) or "decommission" in msg or "not found" in msg or "does not exist" in msg:
        return "model"
    return "other"


def _retry_after(e: Exception) -> Optional[int]:
    try:
        v = e.response.headers.get("retry-after")          # type: ignore[attr-defined]
        return int(float(v)) if v else None
    except Exception:
        return None


def _converse(client: Any, model: str, base: List[Dict[str, Any]], displays: List[str],
              locs: List[Tuple]) -> str:
    msgs = list(base)
    for round_no in range(MAX_TOOL_ROUNDS + 1):
        last = round_no == MAX_TOOL_ROUNDS
        kwargs: Dict[str, Any] = dict(model=model, messages=msgs, temperature=0.1, max_tokens=1100,
                                      tools=TOOLS, tool_choice="none" if last else "auto")
        if "gpt-oss" in model:
            # reasoning models: the thinking tokens count against max_tokens, so give more room and
            # keep the thinking short (faster answers, fewer empty replies)
            kwargs["max_tokens"] = 2500
            kwargs["extra_body"] = {"reasoning_effort": "low"}
        resp = client.chat.completions.create(**kwargs)
        m = resp.choices[0].message
        calls = getattr(m, "tool_calls", None) or []
        if not calls or last:
            return (m.content or "").strip()
        msgs.append({"role": "assistant", "content": m.content or "", "tool_calls": [
            {"id": c.id, "type": "function", "function": {"name": c.function.name, "arguments": c.function.arguments}}
            for c in calls]})
        for c in calls:
            try:
                args = json.loads(c.function.arguments or "{}")
            except Exception:
                args = {}
            res = _run_tool(c.function.name, args if isinstance(args, dict) else {})
            disp = res.pop("_display", None)
            loc = res.pop("_loc", None)
            if disp and disp not in displays:
                displays.append(disp)
            if loc:
                locs.append(loc)
            body = json.dumps(res, ensure_ascii=False, separators=(",", ":"), default=str)
            if len(body) > MAX_TOOL_CHARS:
                body = body[:MAX_TOOL_CHARS] + "...(cut)"
            msgs.append({"role": "tool", "tool_call_id": c.id, "content": body})
    return ""


def answer_query(query: str, user_name: str = "YesTech", history: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """Main entry point used by the dashboard."""
    q = (query or "").strip()[:600]
    if not q:
        return {"text": "Please type a question.", "location_data": None}
    if not _api_key():
        return {"text": "⚠️ **GROQ_API_KEY not found.** Add `GROQ_API_KEY=gsk_...` to the `.env` file "
                        "(next to db.py) and restart the app.", "location_data": None}
    try:
        client = _get_client()
    except ImportError:
        return {"text": "⚠️ The `groq` package is missing. Run `pip install groq` and restart the app.",
                "location_data": None}
    except Exception as e:
        return {"text": f"⚠️ Could not start the AI client: {str(e)[:150]}", "location_data": None}

    base = [{"role": "system", "content": _system_prompt(user_name)}] + _history_msgs(history) \
        + [{"role": "user", "content": q}]
    displays: List[str] = []
    locs: List[Tuple] = []
    final, last_err, wait, rate_hit = "", "", None, False
    tried: List[str] = []
    todo = [m for m in MODELS if m not in _DEAD_MODELS] or list(MODELS)
    for model in todo:
        for attempt in (1, 2):
            displays.clear()
            locs.clear()
            try:
                final = _converse(client, model, base, displays, locs)
                last_err = ""
                break
            except Exception as e:
                kind = _err_kind(e)
                last_err = f"{type(e).__name__}: {str(e)[:140]}"
                tried.append(f"{model} -> {type(e).__name__}: {str(e)[:70]}")
                if kind == "model" and (getattr(e, "status_code", None) == 404 or "does not exist" in str(e).lower()
                                        or "decommission" in str(e).lower()):
                    _DEAD_MODELS.add(model)
                if kind == "rate":
                    rate_hit = True
                    wait = _retry_after(e) or wait
                if kind == "tool" and attempt == 1:
                    continue                                   # one retry: the model formatted a tool call badly
                if kind == "auth":
                    return {"text": "⚠️ Groq rejected the API key. Check `GROQ_API_KEY` in the `.env` file.",
                            "location_data": None}
                break
        if not last_err:
            break
    if last_err:
        if rate_hit:
            msg = "⏳ The free Groq limit is reached for now. Please try again in " + \
                  (f"about {wait} seconds." if wait else "a minute.")
        else:
            msg = ("⚠️ JARVIS could not get an answer from the AI service right now. "
                   f"({'; '.join(dict.fromkeys(tried[-3:])) or last_err})")
        return {"text": msg, "location_data": None}

    text = final or "I could not form an answer. Please rephrase the question."
    if displays:
        text = text + "\n\n" + "\n\n".join(displays) + "\n\n🎯 *Verified from MRSAC records in the database.*"
    payload = None
    for sc, season, year, crop in reversed(locs):
        payload = _payload(sc, season, year, crop)
        if payload:
            break
    return {"text": text, "location_data": payload}


# ----------------------------------------------------------------------------------------------
# Greeting (big, centered, gold) + typing effect + auto-scroll helpers
# ----------------------------------------------------------------------------------------------
def _time_of_day() -> Tuple[str, str]:
    h = datetime.now().hour
    if h < 5:
        return "Hello", "🌙"
    if h < 12:
        return "Good morning", "🌅"
    if h < 17:
        return "Good afternoon", "☀️"
    if h < 21:
        return "Good evening", "🌆"
    return "Good evening", "🌙"


def _tex_safe(text: str) -> str:
    return re.sub(r"[\\{}$%&#_^~]", " ", html.unescape(text or "")).strip()


def get_greeting(user_name: str = "YesTech") -> str:
    """Time-aware welcome: centered big gold title (Streamlit math block, no HTML needed) + help text."""
    name = _tex_safe(user_name.strip() or "YesTech")
    wish, _icon = _time_of_day()
    return (
        f"## {_icon} {wish}, {name}!\n\n"
        "*JARVIS · YES-TECH Crop Monitoring System · MRSAC*\n\n"
        "I am **JARVIS**, your intelligent agricultural assistant.\n\n"
        "#### 💬 How can I help you today?"
    )


def stream_text(text: str, max_delay: float = 0.02, max_total: float = 3.5):
    """Yield the reply piece by piece (words; math blocks and table rows stay whole) for st.write_stream."""
    chunks = re.findall(r"\$\$.*?\$\$\s*|^\|[^\n]*\n\|[\s:|\-]*\n?|^\|[^\n]*\n?|\S+\s*|\s+", text or "", re.S | re.M)
    delay = min(max_delay, max_total / max(len(chunks), 1))
    for c in chunks:
        yield c
        time.sleep(delay)


def _run_js(js: str) -> None:
    """Run a small JavaScript snippet in the page (no deprecated st.components.v1.html)."""
    doc = "<script>" + js + "</script><!-- " + str(time.time_ns()) + " -->"      # unique -> runs on every rerun
    try:
        import inspect
        import streamlit as st
        if "unsafe_allow_javascript" in inspect.signature(st.html).parameters:
            st.html(doc, unsafe_allow_javascript=True)
            return
    except Exception:
        pass
    try:
        import streamlit as st
        if hasattr(st, "iframe"):
            st.iframe(doc, height=1)
            return
    except Exception:
        pass
    try:
        import streamlit.components.v1 as components      # old Streamlit versions only
        components.html(doc, height=0)
    except Exception:
        pass


_FOLLOW_JS = r"""
(function(){
  var W = window.parent || window;
  var D = W.document;
  var V = D.defaultView || W;
  var token = (W.__jxTok = (W.__jxTok || 0) + 1);       // only the newest run is allowed to scroll
  var start = Date.now(), end = start + __MS__;
  var userMoved = false;
  function msgs(){ return D.querySelectorAll('[data-testid="stChatMessage"]'); }
  function scroller(){
    var m = msgs();
    if(!m.length){ return null; }
    var el = m[m.length-1].parentElement;
    while(el && el !== D.body){
      var oy = V.getComputedStyle(el).overflowY;
      if(oy === 'auto' || oy === 'scroll'){ return el; }
      el = el.parentElement;
    }
    return null;
  }
  var count = msgs().length;
  var isNew = count !== (W.__jxCount || 0);              // a new message was added since the last run
  W.__jxCount = count;
  var sc0 = scroller();
  if(!sc0){ return; }
  var prevH = sc0.scrollHeight;
  function onUser(e){
    var s = scroller();
    if(s && e.target && s.contains(e.target)){ userMoved = true; }
  }
  var evs = ['wheel', 'touchstart', 'touchmove', 'mousedown', 'keydown'];
  evs.forEach(function(n){ D.addEventListener(n, onUser, true); });
  function cleanup(){ evs.forEach(function(n){ D.removeEventListener(n, onUser, true); }); }
  function tick(){
    try{
      if(token !== W.__jxTok || userMoved){ cleanup(); return; }
      var sc = scroller();
      if(sc){
        var wasAtBottom = (prevH - sc.scrollTop - sc.clientHeight) < 80;
        if((isNew && Date.now() - start < 700) || wasAtBottom){ sc.scrollTop = sc.scrollHeight; }
        prevH = sc.scrollHeight;
      }
      if(Date.now() < end){ setTimeout(tick, 100); } else { cleanup(); }
    }catch(e){ cleanup(); }
  }
  tick();
})();
"""


def follow_latest(seconds: float = 10.0) -> None:
    """Keeps ONLY the chat box scrolled to its newest message for `seconds` (page / dialog never move)."""
    _run_js(_FOLLOW_JS.replace("__MS__", str(int(seconds * 1000))))
