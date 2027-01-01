"""
YES-TECH | Location Analytics  (Statistical Analysis page, Layer 2)
====================================================================

Real analytics (calculation + insight), not only graphs. The user searches or
picks ANY place (Maharashtra / Division / District / Taluka / Circle), chooses
Season (Both / Kharif / Rabi), Year (All Years / one year) and optionally one
crop. Everything below is calculated for that place:

  * Growth & trend  : YoY %, CAGR, mean / median / std dev / CV, peak & low,
                      linear trend (slope, R2), next-year projection,
                      z-score anomaly years
  * Crop mix        : % share per crop, mix shift (percentage points),
                      crop-wise growth, diversification index
  * Benchmark       : rank among sister units (talukas of the district, ...),
                      share of the parent, vs peer median, growth vs peers
  * Rainfall <-> NDVI : monthly lag correlation (seasonality removed),
                      crop area vs season rainfall / NDVI, season health status
  * Auto insights   : plain-language findings and alerts

Data: db.get_crop_series / db.get_crop_peers (crop_records) and
db.get_ndvi_analysis (ndvi table). Nothing here changes the database.

Used by statistical_analysis.page_five() -> render_crop_analytics().
"""

from __future__ import annotations

import html
import math
import threading
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import db

# --------------------------------------------------------------------------
# Constants
# --------------------------------------------------------------------------
SEASONS = ["Kharif", "Rabi"]
SEASON_CROPS = {
    "Kharif": [
        "Paddy", "Cotton + Tur", "Soybean + Tur",
        "Soybean + Short Duration Pulses", "Maize + Bajra + Jowar", "Other Kharif Crops",
    ],
    "Rabi": ["Rabi Jowar", "Wheat", "Gram", "Other Rabi Crops"],
}
TOTAL_NAME = {"Kharif": "Total Kharif Crops", "Rabi": "Total Rabi Crops"}
TOTAL_COL = {"Kharif": "total_kharif", "Rabi": "total_rabi"}
SHORT = {
    "Soybean + Short Duration Pulses": "Soybean + SDP",
    "Maize + Bajra + Jowar": "Maize+Bajra+Jowar",
    "Other Kharif Crops": "Other Kharif",
    "Other Rabi Crops": "Other Rabi",
}
SEASON_ICON = {"Kharif": "🌾", "Rabi": "❄️"}
ALL_YEARS = "All Years"
ALL_CROPS = "All crops (total)"
PH_DIV, PH_DIST, PH_TAL, PH_CIR = "All Maharashtra", "All districts", "All talukas", "All circles"
NO_PICK = "— pick a match —"

TH = dict(
    navy="#0B1930", blue="#244A78", teal="#3E789A", sage="#6FA287",
    gold="#DDA83A", gold_dk="#B98220", gold_lt="#F3D48B",
    up="#2E8B5E", down="#C8472F", down_dk="#8F2F1E",
    ink="#17202D", muted="#667180", grid="#ECE6D8", panel="#FCFAF4",
)
SEASON_CLR = {
    "Kharif": dict(main=TH["gold"], dark=TH["gold_dk"], light=TH["gold_lt"]),
    "Rabi": dict(main=TH["teal"], dark=TH["blue"], light="#9CC3D8"),
}
PALETTE = {
    "Kharif": ["#0B1930", "#DDA83A", "#3E789A", "#6FA287", "#B98220", "#9CC3D8"],
    "Rabi": ["#244A78", "#DDA83A", "#3E789A", "#6FA287"],
}
FONT = "Inter, Segoe UI, system-ui, sans-serif"


def _col(crop: str) -> str:
    """Name of the crop_records column of a crop (lower case, as db returns it)."""
    return db.CROP_DB_COLUMN[crop].lower()


# --------------------------------------------------------------------------
# Formatting helpers
# --------------------------------------------------------------------------
def _isnum(v) -> bool:
    return v is not None and not (isinstance(v, float) and math.isnan(v))


def fmt_ha(v) -> str:
    if not _isnum(v):
        return "–"
    return f"{v / 1e5:.2f} L ha" if abs(v) >= 1e5 else f"{v:,.0f} ha"


def fmt_short(v) -> str:
    if not _isnum(v):
        return ""
    a = abs(v)
    if a >= 1e5:
        return f"{v / 1e5:.2f}L"
    if a >= 1e3:
        return f"{v / 1e3:.1f}k"
    return f"{v:.0f}"


def fmt_pct(v, nd: int = 1, sign: bool = True) -> str:
    if not _isnum(v):
        return "–"
    return f"{v:+.{nd}f}%" if sign else f"{v:.{nd}f}%"


def arrow(v) -> str:
    if not _isnum(v) or v == 0:
        return "●"
    return "▲" if v > 0 else "▼"


def esc(s) -> str:
    return html.escape(str(s))


def _nn(seq) -> List[Optional[float]]:
    """List with NaN replaced by None (a gap in the chart)."""
    return [None if (v is None or (isinstance(v, float) and math.isnan(v))) else float(v) for v in seq]


# --------------------------------------------------------------------------
# DATA  (cached database reads)
# --------------------------------------------------------------------------
@st.cache_data(show_spinner=False, ttl=300)
def _tree():
    return db.get_location_tree()


@st.cache_data(show_spinner=False, ttl=300)
def _search(term: str):
    return db.search_locations(term, 8)


@st.cache_data(show_spinner=False, ttl=300)
def _series(dv, di, te, ci):
    return db.get_crop_series(dv, di, te, ci)


@st.cache_data(show_spinner=False, ttl=300)
def _peers(dv, di, te, ci, season, year):
    return db.get_crop_peers(dv, di, te, ci, season, year)


@st.cache_data(show_spinner=False, ttl=300)
def _ndvi(dv, di, te, ci):
    if not db.ndvi_table_ready():
        return None
    return db.get_ndvi_analysis(dv, di, te, ci, None, None)


def build_frame(rows: List[Dict[str, Any]]) -> pd.DataFrame:
    """Series rows -> DataFrame with an effective 'total' per season/year.
    total = the larger of the database total and the sum of the individual crops;
    0 means 'no data' (the old NA cells) and becomes NaN."""
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    df["total"] = np.nan
    for season in SEASONS:
        m = df["season"] == season
        if not m.any():
            continue
        ind = df.loc[m, [_col(c) for c in SEASON_CROPS[season]]].sum(axis=1)
        df.loc[m, "total"] = np.maximum(df.loc[m, TOTAL_COL[season]].astype(float), ind)
    df["total"] = df["total"].where(df["total"] > 0)
    return df.sort_values(["season", "ys"]).reset_index(drop=True)


def season_frame(df: pd.DataFrame, season: str) -> pd.DataFrame:
    return df[df["season"] == season].sort_values("ys").reset_index(drop=True)


def metric_values(sdf: pd.DataFrame, crop: Optional[str]) -> pd.Series:
    """Area per year (index = year label). crop None = season total."""
    s = sdf.set_index("year")["total" if crop is None else _col(crop)].astype(float)
    if crop is not None:
        s[sdf.set_index("year")["total"].isna()] = np.nan      # a year without data stays empty
    return s


# --------------------------------------------------------------------------
# ANALYTICS  (pure calculations, no Streamlit / Plotly)
# --------------------------------------------------------------------------
def growth_stats(values: List[float], ys: List[int], years: List[str]) -> Dict[str, Any]:
    """Descriptive statistics, growth, trend line and z-scores of one series."""
    pts = [(y, s, float(v)) for y, s, v in zip(years, ys, values) if _isnum(v)]
    n = len(pts)
    if n == 0:
        return {"n": 0}
    labels = [p[0] for p in pts]
    x = np.array([p[1] for p in pts], dtype=float)
    v = np.array([p[2] for p in pts], dtype=float)
    out: Dict[str, Any] = {
        "n": n, "years": labels, "ys": x.tolist(), "values": v.tolist(),
        "first_year": labels[0], "last_year": labels[-1], "first": float(v[0]), "last": float(v[-1]),
        "change_abs": float(v[-1] - v[0]),
        "change_pct": float((v[-1] / v[0] - 1) * 100) if v[0] > 0 else None,
    }
    span = x[-1] - x[0]
    out["cagr"] = (
        float(((v[-1] / v[0]) ** (1.0 / span) - 1) * 100) if span > 0 and v[0] > 0 and v[-1] > 0 else None
    )
    yoy: List[Optional[float]] = [None]
    gaps = [False]
    for i in range(1, n):
        yoy.append(float((v[i] / v[i - 1] - 1) * 100) if v[i - 1] > 0 else None)
        gaps.append(bool(x[i] - x[i - 1] > 1))
    out["yoy"], out["gaps"] = yoy, gaps
    # comparison with the average of the (up to) 5 earlier years - needs at least 2 earlier years
    avg5: List[Optional[float]] = []
    vs5: List[Optional[float]] = []
    n_prior: List[int] = []
    for i in range(n):
        prior = v[max(0, i - 5):i]
        n_prior.append(int(len(prior)))
        if len(prior) >= 2 and float(prior.mean()) > 0:
            a5 = float(prior.mean())
            avg5.append(a5)
            vs5.append(float((v[i] / a5 - 1) * 100))
        else:
            avg5.append(None)
            vs5.append(None)
    out["avg5"], out["vs_avg5"], out["n_prior"] = avg5, vs5, n_prior
    out["prev_year"] = labels[-2] if n > 1 else None
    out["yoy_pct"] = yoy[-1]
    out["mean"] = float(v.mean())
    out["median"] = float(np.median(v))
    out["std"] = float(v.std(ddof=1)) if n > 1 else 0.0
    out["cv"] = float(out["std"] / out["mean"] * 100) if out["mean"] > 0 else None
    out["peak_year"], out["peak"] = labels[int(v.argmax())], float(v.max())
    out["low_year"], out["low"] = labels[int(v.argmin())], float(v.min())
    out["z"] = ((v - v.mean()) / out["std"]).tolist() if out["std"] > 0 else [0.0] * n
    # linear trend + next-year projection
    out["slope"] = out["r2"] = out["slope_pct"] = out["proj"] = out["proj_year"] = None
    out["fit"] = None
    if n >= 3 and (x.max() - x.min()) > 0:
        slope, intercept = np.polyfit(x, v, 1)
        pred = slope * x + intercept
        ss_res = float(((v - pred) ** 2).sum())
        ss_tot = float(((v - v.mean()) ** 2).sum())
        proj_ys = int(x[-1] + 1)
        out.update(
            slope=float(slope), intercept=float(intercept),
            r2=float(1 - ss_res / ss_tot) if ss_tot > 0 else 0.0,
            slope_pct=float(slope / out["mean"] * 100) if out["mean"] > 0 else None,
            fit=pred.tolist(), proj_ys=proj_ys,
            proj_year=f"{proj_ys}-{str(proj_ys + 1)[-2:]}",
            proj=float(max(0.0, slope * proj_ys + intercept)),
        )
    return out


def at_year(stats: Dict[str, Any], year: Optional[str]) -> Dict[str, Any]:
    """Value / YoY / z-score of one year taken from growth_stats()."""
    if not stats.get("n") or year not in stats["years"]:
        return {}
    i = stats["years"].index(year)
    prev = stats["years"][i - 1] if i > 0 else None
    return {
        "year": year, "value": stats["values"][i], "yoy": stats["yoy"][i], "prev_year": prev,
        "avg5": stats["avg5"][i], "vs_avg5": stats["vs_avg5"][i], "avg5_n": stats["n_prior"][i],
        "avg5_from": stats["years"][max(0, i - 5)], "avg5_to": stats["years"][i - 1] if i > 0 else None,
        "prev": stats["values"][i - 1] if i > 0 else None, "z": stats["z"][i],
        "vs_mean": (stats["values"][i] / stats["mean"] - 1) * 100 if stats["mean"] > 0 else None,
    }


def mix_tables(sdf: pd.DataFrame, season: str) -> Optional[Dict[str, Any]]:
    """Crop area and % share per year, diversification index, crop-wise growth."""
    crops = SEASON_CROPS[season]
    d = sdf[sdf["total"].notna()]
    if d.empty:
        return None
    area = d.set_index("year")[[_col(c) for c in crops]].astype(float)
    area.columns = crops
    rowsum = area.sum(axis=1).replace(0, np.nan)
    share = area.div(rowsum, axis=0) * 100
    hhi = ((share / 100) ** 2).sum(axis=1)
    div_idx = (1 - hhi)
    eff_n = 1 / hhi.replace(0, np.nan)
    ys = d.set_index("year")["ys"]
    rows = []
    for c in crops:
        a0, a1 = float(area[c].iloc[0]), float(area[c].iloc[-1])
        s0, s1 = share[c].iloc[0], share[c].iloc[-1]
        span = float(ys.iloc[-1] - ys.iloc[0])
        rows.append({
            "crop": c, "first": a0, "last": a1, "change_abs": a1 - a0,
            "change_pct": (a1 / a0 - 1) * 100 if a0 > 0 else None,
            "cagr": ((a1 / a0) ** (1 / span) - 1) * 100 if a0 > 0 and a1 > 0 and span > 0 else None,
            "share_first": float(s0) if _isnum(s0) else None,
            "share_last": float(s1) if _isnum(s1) else None,
            "shift_pp": float(s1 - s0) if _isnum(s0) and _isnum(s1) else None,
        })
    return {"area": area, "share": share, "div": div_idx, "effn": eff_n, "ys": ys,
            "table": pd.DataFrame(rows), "first_year": area.index[0], "last_year": area.index[-1]}


def peer_values(peers: Optional[Dict[str, Any]], season: str, crop: Optional[str]) -> Dict[str, float]:
    if not peers:
        return {}
    out: Dict[str, float] = {}
    for r in peers["rows"]:
        if crop is None:
            ind = sum(r.get(_col(c), 0.0) for c in SEASON_CROPS[season])
            v = max(r.get(TOTAL_COL[season], 0.0), ind)
        else:
            v = r.get(_col(crop), 0.0)
        out[r["name"]] = float(v)
    return out


def rank_info(values: Dict[str, float], selected: Optional[str]) -> Optional[Dict[str, Any]]:
    """Rank / share / percentile of the selected unit among its sister units."""
    items = sorted(((n, v) for n, v in values.items() if v and v > 0), key=lambda t: -t[1])
    if not items or not selected:
        return None
    names = [n for n, _ in items]
    sel = selected if selected in names else db.TAHSIL_ALIASES.get(selected, selected)
    if sel not in names:
        return None
    rank = names.index(sel) + 1
    n = len(items)
    total = float(sum(v for _, v in items))
    value = dict(items)[sel]
    median = float(np.median([v for _, v in items]))
    return {
        "rank": rank, "n": n, "value": value, "total": total, "selected": sel, "items": items,
        "share": value / total * 100 if total > 0 else None, "median": median,
        "vs_median": (value / median - 1) * 100 if median > 0 else None,
        "percentile": (n - rank) / (n - 1) * 100 if n > 1 else 100.0,
    }


def peer_growth(first: Dict[str, float], last: Dict[str, float], selected: Optional[str]) -> Optional[Dict[str, Any]]:
    growth = {n: (last[n] / first[n] - 1) * 100 for n in last if first.get(n, 0) > 0 and last[n] > 0}
    if len(growth) < 2 or not selected:
        return None
    sel = selected if selected in growth else db.TAHSIL_ALIASES.get(selected, selected)
    if sel not in growth:
        return None
    items = sorted(growth.items(), key=lambda t: -t[1])
    names = [n for n, _ in items]
    rank = names.index(sel) + 1
    return {"items": items, "selected": sel, "value": growth[sel], "rank": rank, "n": len(items),
            "median": float(np.median(list(growth.values()))),
            "percentile": (len(items) - rank) / (len(items) - 1) * 100}


def _pearson(a, b, min_n: int = 8) -> Tuple[Optional[float], int]:
    a = np.asarray(a, dtype=float)
    b = np.asarray(b, dtype=float)
    m = ~(np.isnan(a) | np.isnan(b))
    a, b = a[m], b[m]
    if len(a) < min_n or a.std() == 0 or b.std() == 0:
        return None, int(len(a))
    return float(np.corrcoef(a, b)[0, 1]), int(len(a))


def climate_tables(ndvi: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Monthly NDVI / rainfall -> season table (Kharif Jun-Oct, Rabi Nov-Mar)
    and the lag correlation between rainfall and NDVI (seasonality removed)."""
    if not ndvi or not ndvi.get("trend"):
        return None
    t = pd.DataFrame(ndvi["trend"])
    circles = max(int((ndvi.get("meta") or {}).get("circles") or 1), 1)
    for c in ("ndvi", "rain", "vci"):
        t[c] = pd.to_numeric(t[c], errors="coerce")
    t["rain_pc"] = t["rain"] / circles                    # average rainfall per circle (mm)
    t["t"] = t["year"] * 12 + t["month"]
    t = t.sort_values("t").reset_index(drop=True)

    def season_of(row):
        m, y = int(row["month"]), int(row["year"])
        if 6 <= m <= 10:
            return "Kharif", y
        if m >= 11:
            return "Rabi", y
        if m <= 3:
            return "Rabi", y - 1
        return None, None

    sy = t.apply(lambda r: pd.Series(season_of(r), index=["season", "ys"]), axis=1)
    t = pd.concat([t, sy], axis=1)
    seas = (
        t.dropna(subset=["season"])
        .groupby(["season", "ys"])
        .agg(ndvi=("ndvi", "mean"), rain=("rain_pc", "sum"), vci=("vci", "mean"), n=("month", "count"))
        .reset_index()
    )
    seas = seas[seas["n"] >= 4].copy()                    # complete seasons only
    seas["ys"] = seas["ys"].astype(int)
    seas["year"] = seas["ys"].map(lambda y: f"{y}-{str(y + 1)[-2:]}")

    # seasonality removed: subtract the average of the same calendar month
    t["rain_a"] = t["rain_pc"] - t.groupby("month")["rain_pc"].transform("mean")
    t["ndvi_a"] = t["ndvi"] - t.groupby("month")["ndvi"].transform("mean")
    lags = []
    r_idx = t.set_index("t")
    for lag in range(0, 4):
        shifted_ndvi_a = r_idx["ndvi_a"].reindex(r_idx.index + lag).to_numpy()
        shifted_ndvi = r_idx["ndvi"].reindex(r_idx.index + lag).to_numpy()
        r_a, n_a = _pearson(r_idx["rain_a"].to_numpy(), shifted_ndvi_a)
        r_raw, n_raw = _pearson(r_idx["rain_pc"].to_numpy(), shifted_ndvi)
        lags.append({"lag": lag, "r_anom": r_a, "r_raw": r_raw, "n": n_a})
    valid = [l for l in lags if l["r_anom"] is not None]
    best = max(valid, key=lambda l: abs(l["r_anom"])) if valid else None
    scatter = None
    if best:
        sh = r_idx["ndvi_a"].reindex(r_idx.index + best["lag"]).to_numpy()
        x, y = r_idx["rain_a"].to_numpy(), sh
        m = ~(np.isnan(x) | np.isnan(y))
        if m.sum() >= 8:
            slope, icpt = np.polyfit(x[m], y[m], 1)
            scatter = {"x": x[m].tolist(), "y": y[m].tolist(), "slope": float(slope), "icpt": float(icpt)}
    return {"monthly": t, "season": seas, "lags": lags, "best": best, "scatter": scatter, "circles": circles}


def _avg_label(at: Dict[str, Any]) -> str:
    """e.g. '5-year average (2019 to 2023)'."""
    n = at.get("avg5_n") or 0
    return f"{n}-year average ({at.get('avg5_from')} to {at.get('avg5_to')})"


def season_health(season: str, focus_ys: Optional[int], climate: Optional[Dict[str, Any]],
                  area_at: Dict[str, Any]) -> Dict[str, Any]:
    """Transparent rule-based status of one season: Normal / Watch / Alert."""
    pts, reasons = 0, []
    if climate is not None and focus_ys is not None:
        c = climate["season"]
        c = c[c["season"] == season].set_index("ys")
        if focus_ys in c.index:
            others = c.drop(index=focus_ys)
            if len(others) >= 3 and others["rain"].mean() > 0:
                dev = (c.loc[focus_ys, "rain"] / others["rain"].mean() - 1) * 100
                if dev <= -20:
                    pts += 1
                    reasons.append(("bad", f"Season rainfall {dev:+.0f}% vs the usual (other years)"))
                elif dev >= 20:
                    reasons.append(("info", f"Season rainfall {dev:+.0f}% above the usual"))
                else:
                    reasons.append(("good", f"Season rainfall {dev:+.0f}% vs the usual — near normal"))
            nd = c["ndvi"].dropna()
            if len(nd) >= 4 and nd.std(ddof=1) > 0 and _isnum(c.loc[focus_ys, "ndvi"]):
                z = (c.loc[focus_ys, "ndvi"] - nd.mean()) / nd.std(ddof=1)
                if z <= -1:
                    pts += 1
                    reasons.append(("bad", f"Crop greenness (NDVI) is low: {z:+.1f} standard deviations vs usual"))
                elif z >= 1:
                    reasons.append(("good", f"Crop greenness (NDVI) is high: {z:+.1f} standard deviations vs usual"))
                else:
                    reasons.append(("good", f"Crop greenness (NDVI) is near normal ({z:+.1f} SD)"))
    vs5 = area_at.get("vs_avg5") if area_at else None
    if _isnum(vs5):
        lab = _avg_label(area_at)
        if vs5 <= -10:
            pts += 1
            reasons.append(("bad", f"Sown area is {abs(vs5):.0f}% below the {lab}"))
        elif vs5 >= 10:
            reasons.append(("info", f"Sown area is {vs5:.0f}% above the {lab}"))
        else:
            reasons.append(("good", f"Sown area is close to the {lab} ({vs5:+.0f}%)"))
    if not reasons:
        return {"status": "No data", "emoji": "⚪", "color": TH["muted"], "reasons": [], "points": 0}
    status, emoji, color = (
        ("Normal", "🟢", TH["up"]) if pts == 0 else ("Watch", "🟡", TH["gold_dk"]) if pts == 1 else ("Alert", "🔴", TH["down"])
    )
    return {"status": status, "emoji": emoji, "color": color, "reasons": reasons, "points": pts}


# --------------------------------------------------------------------------
# AUTO INSIGHTS
# --------------------------------------------------------------------------
def build_insights(ctx: Dict[str, Any]) -> List[Dict[str, str]]:
    ins: List[Dict[str, str]] = []

    def add(kind: str, group: str, text: str):
        ins.append({"kind": kind, "group": group, "text": text})

    crop_txt = f" ({ctx['crop']})" if ctx["crop"] else ""
    for season in ctx["seasons"]:
        a = ctx["per"][season]
        st_ = a["stats"]
        sl = f"{SEASON_ICON[season]} {season}{crop_txt}"
        if st_.get("n", 0) < 2:
            add("info", "Trend", f"{sl}: only {st_.get('n', 0)} year of data — trend analysis needs at least 2 years.")
            continue
        chg = st_["change_pct"]
        txt = (f"{sl}: sown area moved from {fmt_ha(st_['first'])} ({st_['first_year']}) to "
               f"{fmt_ha(st_['last'])} ({st_['last_year']}), {fmt_pct(chg)} overall")
        if st_["cagr"] is not None:
            txt += f" ({fmt_pct(st_['cagr'])} per year, CAGR)"
        add("warn" if (chg is not None and chg <= -10) else "info", "Trend", txt + ".")
        fy = a["focus_at"]
        if fy and _isnum(fy.get("vs_avg5")):
            v5 = fy["vs_avg5"]
            kind = "warn" if abs(v5) >= 10 else "info"
            word = "close to normal" if abs(v5) < 10 else ("much higher than usual" if v5 > 0 else "much lower than usual")
            add(kind, "Trend", f"{sl} {fy['year']}: area is {abs(v5):.0f}% {'above' if v5 > 0 else 'below'} "
                               f"the {_avg_label(fy)} - {word}.")
        if st_["r2"] is not None and st_["slope"] is not None:
            if st_["r2"] >= 0.6:
                d = "upward" if st_["slope"] > 0 else "downward"
                add("info", "Trend", f"{sl}: a clear {d} trend of about {st_['slope']:+,.0f} ha per year "
                                     f"(R² {st_['r2']:.2f}). If it continues, {st_['proj_year']} would be near {fmt_ha(st_['proj'])} "
                                     f"(indicative only).")
            elif st_["r2"] < 0.3:
                add("info", "Trend", f"{sl}: no consistent direction — the area moves up and down (trend fit R² {st_['r2']:.2f}).")
        if st_["cv"] is not None:
            if st_["cv"] >= 20:
                add("warn", "Trend", f"{sl}: highly variable from year to year (variation {st_['cv']:.0f}% of the average). "
                                     f"Peak {st_['peak_year']}, lowest {st_['low_year']}.")
            elif st_["cv"] < 8:
                add("good", "Trend", f"{sl}: very stable (variation only {st_['cv']:.0f}% of the average).")
        odd = [y for y, z in zip(st_["years"], st_["z"]) if abs(z) >= 1.5]
        if odd:
            add("warn", "Trend", f"{sl}: unusual year(s) far from this place's normal level: {', '.join(odd)}.")
        miss = [y for y in ctx["all_years"] if y not in st_["years"]]
        if miss:
            add("info", "Data", f"{season}: no records for {', '.join(miss)} here; averages use only the years that have data.")
        # mix
        mx = a.get("mix")
        if mx is not None and ctx["crop"] is None:
            last_share = mx["share"].iloc[-1].dropna().sort_values(ascending=False)
            if len(last_share):
                top, share = last_share.index[0], float(last_share.iloc[0])
                if share >= 50:
                    add("warn", "Crop mix", f"{sl}: depends heavily on {top} ({share:.0f}% of the crop area in {mx['last_year']}).")
                else:
                    add("info", "Crop mix", f"{sl}: largest crop is {top} ({share:.0f}% of the crop area in {mx['last_year']}).")
            tb = mx["table"].dropna(subset=["shift_pp"])
            if len(tb) and mx["first_year"] != mx["last_year"]:
                up, dn = tb.loc[tb["shift_pp"].idxmax()], tb.loc[tb["shift_pp"].idxmin()]
                parts = []
                if up["shift_pp"] >= 2:
                    parts.append(f"{up['crop']} gained {up['shift_pp']:+.1f} percentage points")
                if dn["shift_pp"] <= -2:
                    parts.append(f"{dn['crop']} lost {dn['shift_pp']:.1f} percentage points")
                if parts:
                    add("info", "Crop mix", f"{sl}: since {mx['first_year']}, " + " and ".join(parts) + ".")
            e0, e1 = mx["effn"].iloc[0], mx["effn"].iloc[-1]
            if _isnum(e0) and _isnum(e1) and abs(e1 - e0) >= 0.3:
                word = "more diverse" if e1 > e0 else "more concentrated"
                add("info", "Crop mix", f"{sl}: the cropping pattern became {word} "
                                        f"(effective number of crops {e0:.1f} → {e1:.1f}).")
        # benchmark
        rk = a.get("rank")
        if rk:
            lvl = ctx["peer_level"]
            add("good" if rk["percentile"] >= 66 else "info", "Benchmark",
                f"{sl} {a['focus_year']}: ranks #{rk['rank']} of {rk['n']} {lvl}s in {ctx['peer_parent']} "
                f"with {rk['share']:.1f}% of the area; {fmt_pct(rk['vs_median'], 0)} vs the typical {lvl}.")
        pg = a.get("peer_growth")
        if pg:
            kind = "good" if pg["percentile"] >= 66 else ("warn" if pg["percentile"] <= 25 else "info")
            a_first = a["peer_first_year"]
            add(kind, "Benchmark", f"{sl}: area changed by {fmt_pct(pg['value'])} since {a_first} - "
                                   f"{'more' if pg['value'] > pg['median'] else 'less'} than the typical "
                                   f"{ctx['peer_level']} ({fmt_pct(pg['median'])}); #{pg['rank']} of {pg['n']}.")
        # health
        h = a.get("health")
        if h and h["status"] != "No data":
            why = "; ".join(t for k, t in h["reasons"] if k == "bad") or "no warning signals"
            add("bad" if h["status"] == "Alert" else "warn" if h["status"] == "Watch" else "good", "Alerts",
                f"{sl} {a['focus_year']}: status {h['emoji']} {h['status']} — {why}.")
    cl = ctx.get("climate")
    if cl and cl.get("best"):
        b = cl["best"]
        strength = "strong" if abs(b["r_anom"]) >= 0.5 else "moderate" if abs(b["r_anom"]) >= 0.3 else "weak"
        when = "in the same month" if b["lag"] == 0 else f"{b['lag']} month(s) later"
        sign = "more rain goes with greener crops" if b["r_anom"] > 0 else "more rain goes with lower greenness"
        add("info", "Rainfall ↔ NDVI", f"Rainfall and NDVI show a {strength} link {when} (r = {b['r_anom']:+.2f}, {b['n']} months, "
                                       f"seasonal pattern removed): {sign}.")
    elif ctx.get("climate_note"):
        add("info", "Rainfall ↔ NDVI", ctx["climate_note"])
    for note in ctx.get("notes", []):
        add("info", "Data", note)
    return ins


# --------------------------------------------------------------------------
# CHARTS
# --------------------------------------------------------------------------
def chart_config() -> Dict[str, Any]:
    return {
        "responsive": True, "displaylogo": False, "scrollZoom": False,
        "modeBarButtonsToRemove": ["lasso2d", "select2d", "autoScale2d"],
        "toImageButtonOptions": {"format": "png", "filename": "yes-tech-analytics", "scale": 2},
    }


def _round_bars(fig):
    try:
        fig.update_traces(marker_cornerradius=6, selector=dict(type="bar"))
    except Exception:
        pass


def style_fig(fig, height: int, title: Optional[str] = None, margin: Optional[Dict[str, int]] = None):
    fig.update_layout(
        height=height, autosize=True,
        font=dict(family=FONT, size=12, color=TH["ink"]),
        paper_bgcolor="white", plot_bgcolor=TH["panel"],
        hoverlabel=dict(bgcolor=TH["navy"], bordercolor=TH["gold"], font=dict(family=FONT, size=13, color="#FFFFFF")),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0,
                    font=dict(size=12, color=TH["ink"]), bgcolor="rgba(255,255,255,0)", borderwidth=0),
        modebar=dict(bgcolor="rgba(0,0,0,0)", color=TH["muted"], activecolor=TH["navy"]),
        margin=margin or dict(t=90, b=56, l=20, r=26),
    )
    if title:
        fig.update_layout(title=dict(text=f"<b>{title}</b>", font=dict(size=15, color=TH["navy"], family=FONT),
                                     x=0.01, xanchor="left"))
    ax = dict(gridcolor=TH["grid"], zeroline=False, showline=False, automargin=True,
              tickfont=dict(color=TH["muted"], size=11), title_font=dict(color=TH["muted"], size=12))
    fig.update_xaxes(**ax)
    fig.update_yaxes(**ax)
    return fig


def _bar_text(v) -> str:
    return fmt_short(v)


def fig_trend(per: Dict[str, Dict[str, Any]], seasons: List[str], highlight: Optional[str],
              title: str, unit: str = "Area (hectares)"):
    fig = go.Figure()
    all_years: List[str] = []
    for s in seasons:
        for y in per[s]["stats"].get("years", []):
            if y not in all_years:
                all_years.append(y)
    all_years.sort(key=lambda y: int(y[:4]))
    proj_years = []
    top = 1.0
    for s in seasons:
        st_ = per[s]["stats"]
        if not st_.get("n"):
            continue
        sc = SEASON_CLR[s]
        years, vals = st_["years"], st_["values"]
        top = max(top, max(vals))
        fig.add_trace(go.Bar(
            x=years, y=vals, name=s, legendgroup=s,
            marker=dict(color=[sc["main"] if (highlight is None or y == highlight) else sc["light"] for y in years],
                        line=dict(color=[TH["navy"] if (highlight and y == highlight) else sc["dark"] for y in years],
                                  width=[2.6 if (highlight and y == highlight) else 1.0 for y in years])),
            text=[_bar_text(v) for v in vals], textposition="outside", textfont=dict(size=10, color=TH["ink"]),
            cliponaxis=False, customdata=[fmt_ha(v) for v in vals],
            hovertemplate="<b>%{x}</b><br>" + s + ": %{customdata}<extra></extra>",
        ))
        if st_["n"] >= 2:
            ma = _nn(pd.Series(vals).rolling(3, min_periods=2).mean().tolist())
            fig.add_trace(go.Scatter(
                x=years, y=ma, mode="lines", name=f"{s} – 3-year average", legendgroup=s,
                line=dict(color=sc["dark"], width=2.4, shape="spline", smoothing=0.6),
                hovertemplate="<b>%{x}</b><br>3-yr average: %{y:,.0f} ha<extra></extra>",
            ))
        if st_["fit"] is not None:
            fx = years + [st_["proj_year"]]
            fy = st_["fit"] + [st_["proj"]]
            proj_years.append(st_["proj_year"])
            fig.add_trace(go.Scatter(
                x=fx, y=fy, mode="lines", name=f"{s} – trend line", legendgroup=s,
                line=dict(color=TH["navy"], width=1.6, dash="dash"),
                hovertemplate="<b>%{x}</b><br>Trend: %{y:,.0f} ha<extra></extra>",
            ))
            fig.add_trace(go.Scatter(
                x=[st_["proj_year"]], y=[st_["proj"]], mode="markers+text", name=f"{s} projection", legendgroup=s,
                showlegend=False, text=[f"≈{fmt_short(st_['proj'])}"], textposition="top center",
                marker=dict(size=12, symbol="diamond-open", color=TH["navy"], line=dict(width=2, color=TH["navy"])),
                hovertemplate="<b>%{x}</b><br>Projection (indicative): %{y:,.0f} ha<extra></extra>",
            ))
            top = max(top, st_["proj"])
    style_fig(fig, 520, title=title, margin=dict(t=100, b=60, l=20, r=26))
    cats = all_years + [p for p in dict.fromkeys(proj_years) if p not in all_years]
    fig.update_layout(
        barmode="group", bargap=0.26, bargroupgap=0.06, hovermode="x unified",
        xaxis=dict(title="Year", type="category", categoryorder="array", categoryarray=cats),
        yaxis=dict(title=unit, tickformat=",.0f", range=[0, top * 1.22]),
    )
    _round_bars(fig)
    return fig


def fig_vs_avg(season: str, st_: Dict[str, Any], highlight: Optional[str]):
    """Each year compared with the average of the (up to) 5 years before it."""
    pairs = [(y, v, n, a) for y, v, n, a in zip(st_["years"], st_["vs_avg5"], st_["n_prior"], st_["avg5"]) if _isnum(v)]
    if not pairs:
        return None
    years = [p[0] for p in pairs]
    vals = [p[1] for p in pairs]
    fig = go.Figure()
    fig.add_hrect(y0=-10, y1=10, fillcolor=TH["muted"], opacity=0.07, line_width=0, layer="below",
                  annotation_text="±10% = normal", annotation_position="top left",
                  annotation_font=dict(size=10, color=TH["muted"]))
    fig.add_trace(go.Bar(
        x=years, y=vals, showlegend=False,
        marker=dict(color=[TH["up"] if v > 0 else TH["down"] if v < 0 else TH["muted"] for v in vals],
                    line=dict(color=[TH["navy"] if (highlight and y == highlight) else "rgba(0,0,0,0)" for y in years],
                              width=[2.6 if (highlight and y == highlight) else 0 for y in years])),
        text=[f"{arrow(v)} {v:+.0f}%" for v in vals], textposition="outside", textfont=dict(size=11, color=TH["ink"]),
        cliponaxis=False,
        customdata=[[p[2], fmt_ha(p[3])] for p in pairs],
        hovertemplate="<b>%{x}</b><br>%{y:+.1f}% compared with the average of the previous %{customdata[0]} years"
                      " (%{customdata[1]})<extra></extra>",
    ))
    lim = max([abs(v) for v in vals] + [15]) * 1.35
    style_fig(fig, 380, title=f"{SEASON_ICON[season]} {season} — change vs 5-year average",
              margin=dict(t=70, b=50, l=20, r=20))
    fig.update_layout(xaxis=dict(type="category", title="Year"),
                      yaxis=dict(title="Change vs previous 5-year average (%)", range=[-lim, lim],
                                 zeroline=True, zerolinecolor=TH["navy"], zerolinewidth=1.5))
    _round_bars(fig)
    return fig


def fig_mix_stack(season: str, mx: Dict[str, Any]):
    share, area = mx["share"], mx["area"]
    fig = go.Figure()
    for i, c in enumerate(SEASON_CROPS[season]):
        sv = _nn(share[c].tolist())
        fig.add_trace(go.Bar(
            x=share.index.tolist(), y=sv, name=SHORT.get(c, c),
            marker=dict(color=PALETTE[season][i % len(PALETTE[season])], line=dict(color="#FFFFFF", width=1)),
            text=[f"{v:.0f}%" if _isnum(v) and v >= 7 else "" for v in sv], textposition="inside",
            insidetextanchor="middle", textfont=dict(size=11, color="#FFFFFF"),
            customdata=[fmt_ha(a) for a in area[c].tolist()],
            hovertemplate="<b>%{x}</b><br>" + SHORT.get(c, c) + ": %{y:.1f}% (%{customdata})<extra></extra>",
        ))
    style_fig(fig, 430, title=f"{SEASON_ICON[season]} {season} — crop share by year", margin=dict(t=100, b=50, l=20, r=20))
    fig.update_layout(barmode="stack", bargap=0.22, xaxis=dict(type="category", title="Year"),
                      yaxis=dict(title="Share of crop area (%)", range=[0, 100]))
    _round_bars(fig)
    return fig


def fig_crop_growth(season: str, mx: Dict[str, Any]):
    tb = mx["table"].dropna(subset=["change_pct"]).sort_values("change_pct")
    fig = go.Figure(go.Bar(
        y=[SHORT.get(c, c) for c in tb["crop"]], x=tb["change_pct"], orientation="h", showlegend=False,
        marker=dict(color=[TH["up"] if v > 0 else TH["down"] for v in tb["change_pct"]]),
        text=[f"{arrow(v)} {v:+.0f}%" for v in tb["change_pct"]], textposition="outside",
        textfont=dict(size=11, color=TH["ink"]), cliponaxis=False,
        customdata=[[fmt_ha(a), fmt_ha(b), (f"{g:+.1f}%" if _isnum(g) else "–")]
                    for a, b, g in zip(tb["first"], tb["last"], tb["cagr"])],
        hovertemplate=("<b>%{y}</b><br>Change: %{x:+.1f}%<br>First year: %{customdata[0]}"
                       "<br>Last year: %{customdata[1]}<br>CAGR: %{customdata[2]} per year<extra></extra>"),
    ))
    lo, hi = min(list(tb["change_pct"]) + [0]), max(list(tb["change_pct"]) + [0])
    pad = max((hi - lo) * 0.3, 10)
    style_fig(fig, 90 + 56 * len(tb) + 40, title=f"{SEASON_ICON[season]} {season} — crop-wise change {mx['first_year']} → {mx['last_year']}",
              margin=dict(t=70, b=50, l=20, r=30))
    fig.update_layout(bargap=0.3, xaxis=dict(title="Change in area (%)", range=[lo - pad, hi + pad],
                                             zeroline=True, zerolinecolor=TH["navy"], zerolinewidth=1.5),
                      yaxis=dict(autorange="reversed", title="Crop"))
    _round_bars(fig)
    return fig


def fig_snapshot(season: str, year: str, crops: List[str], cur: List[float], prev: List[Optional[float]],
                 prev_year: Optional[str]):
    yoy = [((c / p - 1) * 100) if (p and p > 0) else None for c, p in zip(cur, prev)]
    labels = [f"{fmt_short(c)}  ({arrow(y)} {y:+.0f}%)" if _isnum(y) else fmt_short(c) for c, y in zip(cur, yoy)]
    order = sorted(range(len(crops)), key=lambda i: cur[i])
    fig = go.Figure(go.Bar(
        y=[SHORT.get(crops[i], crops[i]) for i in order], x=[cur[i] for i in order], orientation="h", showlegend=False,
        marker=dict(color=[SEASON_CLR[season]["main"] for _ in order], line=dict(color=SEASON_CLR[season]["dark"], width=1)),
        text=[labels[i] for i in order], textposition="outside", textfont=dict(size=11, color=TH["ink"]), cliponaxis=False,
        customdata=[[fmt_ha(cur[i]), (f"{yoy[i]:+.1f}% vs {prev_year}" if _isnum(yoy[i]) else "needs 3+ years of data")] for i in order],
        hovertemplate="<b>%{y}</b><br>Area: %{customdata[0]}<br>%{customdata[1]}<extra></extra>",
    ))
    top = max(cur + [1])
    style_fig(fig, 90 + 56 * len(crops) + 40, title=f"{SEASON_ICON[season]} {season} {year} — crop-wise area",
              margin=dict(t=70, b=50, l=20, r=30))
    fig.update_layout(bargap=0.3, xaxis=dict(title="Area (hectares)", range=[0, top * 1.45], tickformat=",.0f"),
                      yaxis=dict(title="Crop"))
    _round_bars(fig)
    return fig


def fig_peers(rk: Dict[str, Any], season: str, level: str, title: str, unit_fmt=fmt_short):
    items = rk["items"]
    show = items[:14]
    if rk["selected"] not in [n for n, _ in show]:
        show = show[:13] + [(rk["selected"], rk["value"])]
    names = [n for n, _ in show]
    vals = [v for _, v in show]
    sel = rk["selected"]
    sc = SEASON_CLR[season]
    fig = go.Figure(go.Bar(
        y=names, x=vals, orientation="h", showlegend=False,
        marker=dict(color=[TH["gold"] if n == sel else sc["light"] for n in names],
                    line=dict(color=[TH["navy"] if n == sel else sc["dark"] for n in names],
                              width=[2.6 if n == sel else 1 for n in names])),
        text=[unit_fmt(v) for v in vals], textposition="outside", textfont=dict(size=11, color=TH["ink"]), cliponaxis=False,
        customdata=[[fmt_ha(v), f"{v / rk['total'] * 100:.1f}%"] for v in vals],
        hovertemplate="<b>%{y}</b><br>Area: %{customdata[0]}<br>Share of parent: %{customdata[1]}<extra></extra>",
    ))
    style_fig(fig, 110 + 38 * len(names) + 30, title=title, margin=dict(t=70, b=50, l=20, r=30))
    fig.update_layout(bargap=0.28, xaxis=dict(title="Area (hectares)", range=[0, max(vals) * 1.2], tickformat=",.0f"),
                      yaxis=dict(autorange="reversed", title="Crop"))
    fig.add_annotation(xref="paper", yref="paper", x=1, y=1.0, xanchor="right", yanchor="bottom", showarrow=False,
                       text=f"<b>#{rk['rank']} of {rk['n']}</b> · {rk['share']:.1f}% of {level} total",
                       font=dict(size=12, color=TH["navy"]))
    _round_bars(fig)
    return fig


def fig_peer_growth(pg: Dict[str, Any], season: str, title: str, level: str = "Place"):
    items = pg["items"]
    show = items[:10] + ([] if len(items) <= 10 else items[-3:])
    if pg["selected"] not in [n for n, _ in show]:
        show = show[:-1] + [(pg["selected"], pg["value"])]
    seen, uniq = set(), []
    for n, v in show:
        if n not in seen:
            seen.add(n)
            uniq.append((n, v))
    uniq.sort(key=lambda t: -t[1])
    names, vals = [n for n, _ in uniq], [v for _, v in uniq]
    fig = go.Figure(go.Bar(
        y=names, x=vals, orientation="h", showlegend=False,
        marker=dict(color=[TH["gold"] if n == pg["selected"] else (TH["up"] if v >= 0 else TH["down"]) for n, v in uniq],
                    line=dict(color=[TH["navy"] if n == pg["selected"] else "rgba(0,0,0,0)" for n in names],
                              width=[2.6 if n == pg["selected"] else 0 for n in names])),
        text=[f"{arrow(v)} {v:+.0f}%" for v in vals], textposition="outside", textfont=dict(size=11, color=TH["ink"]),
        cliponaxis=False, hovertemplate="<b>%{y}</b><br>Growth: %{x:+.1f}%<extra></extra>",
    ))
    lo, hi = min(vals + [0]), max(vals + [0])
    pad = max((hi - lo) * 0.3, 10)
    style_fig(fig, 110 + 38 * len(names) + 30, title=title, margin=dict(t=70, b=50, l=20, r=30))
    fig.update_layout(bargap=0.28, xaxis=dict(title="Growth in area (%)", range=[lo - pad, hi + pad],
                                              zeroline=True, zerolinecolor=TH["navy"], zerolinewidth=1.5),
                      yaxis=dict(autorange="reversed", title="Crop"))
    _round_bars(fig)
    return fig


def fig_climate(season: str, seas: pd.DataFrame, area_years: Dict[str, float]):
    d = seas[seas["season"] == season].sort_values("ys")
    sc = SEASON_CLR[season]
    fig = go.Figure()
    fig.add_trace(go.Bar(
        x=d["year"], y=_nn(d["rain"].tolist()), name="Rainfall (mm)",
        marker=dict(color=TH["teal"], opacity=0.75, line=dict(color=TH["blue"], width=1)),
        text=[f"{v:.0f}" for v in d["rain"]], textposition="outside", textfont=dict(size=10, color=TH["muted"]),
        cliponaxis=False, hovertemplate="<b>%{x}</b><br>Rainfall: %{y:,.0f} mm<extra></extra>",
    ))
    fig.add_trace(go.Scatter(
        x=d["year"], y=_nn(d["ndvi"].tolist()), name="Crop greenness (NDVI)", mode="lines+markers", yaxis="y2",
        line=dict(color=sc["dark"], width=3, shape="spline", smoothing=0.5),
        marker=dict(size=11, color=sc["main"], line=dict(color="#FFFFFF", width=2)),
        hovertemplate="<b>%{x}</b><br>NDVI: %{y:.3f}<extra></extra>",
    ))
    style_fig(fig, 400, title=f"{SEASON_ICON[season]} {season} — rainfall and crop greenness", margin=dict(t=100, b=50, l=20, r=20))
    nd = d["ndvi"].dropna()
    lo = float(nd.min()) if len(nd) else 0.2
    hi = float(nd.max()) if len(nd) else 0.8
    fig.update_layout(
        hovermode="x unified", bargap=0.35,
        xaxis=dict(type="category", title="Season year"),
        yaxis=dict(title="Rainfall (mm)", range=[0, max(d["rain"].max(), 1) * 1.25]),
        yaxis2=dict(title="NDVI", overlaying="y", side="right", showgrid=False, range=[max(0, lo - 0.08), hi + 0.08]),
    )
    _round_bars(fig)
    return fig


def fig_scatter(sc: Dict[str, Any], lag: int, r: float):
    xs = np.array(sc["x"])
    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=sc["x"], y=sc["y"], mode="markers", name="Months",
        marker=dict(size=9, color=TH["teal"], opacity=0.75, line=dict(color="#FFFFFF", width=1)),
        hovertemplate="Rain vs usual: %{x:+.0f} mm<br>NDVI vs usual: %{y:+.3f}<extra></extra>",
    ))
    gx = np.array([xs.min(), xs.max()])
    fig.add_trace(go.Scatter(x=gx.tolist(), y=(sc["slope"] * gx + sc["icpt"]).tolist(), mode="lines", name="Best-fit line",
                             line=dict(color=TH["gold_dk"], width=3), hoverinfo="skip"))
    when = "same month" if lag == 0 else f"{lag} month(s) later"
    style_fig(fig, 380, title=f"Rainfall vs NDVI ({when}, r = {r:+.2f})", margin=dict(t=90, b=50, l=20, r=20))
    fig.update_layout(xaxis=dict(title="Rainfall compared with the usual for that month (mm)"),
                      yaxis=dict(title="NDVI compared with the usual (difference)",
                                 zeroline=True, zerolinecolor=TH["navy"], zerolinewidth=1))
    return fig


# --------------------------------------------------------------------------
# UI building blocks
# --------------------------------------------------------------------------
_CSS = """
<style>
.ca-head{margin:6px 0 4px;font-weight:800;font-size:1.35rem;color:#0B1930;letter-spacing:.01em}
.ca-sub{color:#667180;font-size:.92rem;margin-bottom:10px}
.ca-place{display:inline-block;background:linear-gradient(135deg,#0B1930,#244A78);color:#fff;border-radius:999px;
  padding:7px 18px;font-weight:700;font-size:.95rem;margin:4px 0 12px;box-shadow:0 4px 14px rgba(11,25,48,.18)}
.ca-place b{color:#F3D48B}
.ca-seas{font-weight:800;color:#0B1930;font-size:1.02rem;margin:14px 0 6px}
.ca-card{background:#fff;border:1px solid #ECE6D8;border-radius:16px;padding:14px 16px;height:100%;
  box-shadow:0 6px 18px rgba(11,25,48,.06);border-top:4px solid #DDA83A}
.ca-card.rabi{border-top-color:#3E789A}
.ca-card .l{font-size:.74rem;letter-spacing:.07em;text-transform:uppercase;color:#667180;font-weight:700}
.ca-card .v{font-size:1.55rem;font-weight:800;color:#0B1930;line-height:1.2;margin:4px 0 2px}
.ca-card .d{display:inline-block;font-size:.8rem;font-weight:700;border-radius:999px;padding:2px 10px;margin-top:2px}
.ca-card .d.up{background:#E4F4EB;color:#1F7048}.ca-card .d.dn{background:#FBE7E2;color:#A63A25}
.ca-card .d.nt{background:#EEF0F3;color:#51606F}
.ca-card .s{font-size:.78rem;color:#667180;margin-top:5px}
.ca-take{background:linear-gradient(135deg,#FFF9EA,#FFFFFF);border:1px solid #F0DDAA;border-left:6px solid #DDA83A;
  border-radius:14px;padding:14px 18px;margin:12px 0 6px}
.ca-take h4{margin:0 0 8px;color:#0B1930;font-size:1.02rem}
.ca-take li{margin:4px 0;color:#17202D;font-size:.93rem}
.ca-ins{border-left:5px solid #667180;background:#fff;border-radius:10px;padding:9px 14px;margin:7px 0;
  box-shadow:0 2px 8px rgba(11,25,48,.05);font-size:.93rem;color:#17202D}
.ca-ins.good{border-left-color:#2E8B5E}.ca-ins.warn{border-left-color:#DDA83A}
.ca-ins.bad{border-left-color:#C8472F}.ca-ins.info{border-left-color:#3E789A}
.ca-grp{font-weight:800;color:#0B1930;margin:16px 0 4px;font-size:1rem}
.ca-health{border-radius:14px;padding:14px 18px;margin:8px 0;background:#fff;border:1px solid #ECE6D8;
  box-shadow:0 6px 18px rgba(11,25,48,.06)}
.ca-health .st{font-weight:800;font-size:1.15rem}
.ca-note{color:#667180;font-size:.82rem;margin:6px 0}
.ca-short{margin:-4px 0 16px;padding:9px 14px;border-left:4px solid #DDA83A;background:#FBF8EE;border-radius:8px;color:#17202D;font-size:.92rem;line-height:1.45}
</style>
"""


def _card(label: str, value: str, delta: Optional[str] = None, kind: str = "nt", sub: str = "", season: str = "Kharif") -> str:
    d = f'<div class="d {kind}">{esc(delta)}</div>' if delta else ""
    s = f'<div class="s">{esc(sub)}</div>' if sub else ""
    return (f'<div class="ca-card {"rabi" if season == "Rabi" else ""}"><div class="l">{esc(label)}</div>'
            f'<div class="v">{esc(value)}</div>{d}{s}</div>')


def _kind(v: Optional[float]) -> str:
    return "nt" if not _isnum(v) or abs(v) < 0.05 else ("up" if v > 0 else "dn")


_REPORT = threading.local()          # list that collects graphs / tables for the PDF report


def _tidy_legend(fig) -> None:
    """Legend goes UNDER the graph (never on top of title / bars), with room reserved for it."""
    try:
        d = fig.to_dict()
        traces = d.get("data", [])
        pie = any(t.get("type") == "pie" for t in traces)
        n_leg = sum(1 for t in traces if t.get("showlegend") is not False and t.get("name"))
        if not pie and n_leg < 2:
            fig.update_layout(showlegend=False)
            return
        m = (d.get("layout") or {}).get("margin") or {}
        bottom = 150 if n_leg > 4 else 120
        fig.update_layout(
            showlegend=True,
            margin=dict(t=m.get("t") or 70, l=m.get("l") or 20, r=m.get("r") or 26,
                        b=max(m.get("b") or 0, bottom)),
        )
        try:
            fig.update_layout(legend=dict(orientation="h", yref="container", y=0.0, yanchor="bottom",
                                          xanchor="center", x=0.5, title_text="",
                                          font=dict(size=12, color=TH["ink"])))
        except Exception:                      # older plotly without yref="container"
            fig.update_layout(legend=dict(orientation="h", yanchor="top", y=-0.3, xanchor="center", x=0.5,
                                          title_text=""))
    except Exception:                          # noqa: BLE001 - never break a graph for styling
        pass


def _plot(fig, key: str, summary: str = ""):
    """Draw one graph with a one-line plain-language summary under it."""
    _tidy_legend(fig)
    st.plotly_chart(fig, width="stretch", config=chart_config(), key=key)
    if summary:
        st.markdown(f'<div class="ca-short">💡 <b>In short:</b> {esc(summary)}</div>', unsafe_allow_html=True)
    sink = getattr(_REPORT, "items", None)
    if sink is not None:
        sink.append(("fig", fig, summary))


def _table(df: pd.DataFrame, title: str = "", key: Optional[str] = None):
    """st.dataframe + remember it for the PDF report."""
    st.dataframe(df, width="stretch", hide_index=True)
    sink = getattr(_REPORT, "items", None)
    if sink is not None and len(df):
        sink.append(("table", df.copy(), title))


# ---- one-line explanations (very simple words, built from the numbers of each graph) ----
def sum_trend(per, seasons, crop_txt: str) -> str:
    parts = []
    for s in seasons:
        st_ = per[s]["stats"]
        if st_.get("n", 0) >= 2 and _isnum(st_.get("change_pct")):
            word = ("went up" if st_["change_pct"] > 0 else "went down" if st_["change_pct"] < 0 else "stayed the same")
            parts.append(f"{s}: area {word} from {fmt_short(st_['first'])} ha in {st_['first_year']} to "
                         f"{fmt_short(st_['last'])} ha in {st_['last_year']} ({fmt_pct(st_['change_pct'], 0)}). "
                         f"Highest year: {st_['peak_year']}.")
        elif st_.get("n"):
            parts.append(f"{s}: only one year of data ({st_['years'][0]}).")
    return " ".join(parts) or "Yearly sown area."


def sum_vs_avg(season: str, st_: Dict[str, Any]) -> str:
    pairs = [(y, v) for y, v in zip(st_["years"], st_["vs_avg5"]) if _isnum(v)]
    if not pairs:
        return f"Not enough years to compare {season} with its 5-year average."
    above = sum(1 for _, v in pairs if v > 0)
    below = sum(1 for _, v in pairs if v < 0)
    by, bv = max(pairs, key=lambda p: p[1])
    wy, wv = min(pairs, key=lambda p: p[1])
    return (f"In {above} of {len(pairs)} years the area was above its 5-year average, and in {below} it was below. "
            f"Best year: {by} ({bv:+.0f}%). Weakest year: {wy} ({wv:+.0f}%).")


def sum_snapshot(season: str, year: str, crops, cur) -> str:
    tot = sum(cur) or 1
    order = sorted(range(len(crops)), key=lambda i: -cur[i])
    a, b = order[0], order[-1]
    return (f"In {year}, {SHORT.get(crops[a], crops[a])} has the most area ({fmt_short(cur[a])} ha, "
            f"{cur[a] / tot * 100:.0f}% of {season}). {SHORT.get(crops[b], crops[b])} has the least ({cur[b] / tot * 100:.0f}%).")


def sum_stack(season: str, mx: Dict[str, Any]) -> str:
    share = mx["share"]
    last = share.iloc[-1].dropna()
    if last.empty:
        return f"How the {season} crop mix changed year by year."
    c = last.idxmax()
    return (f"Each bar is 100% of {season} area. {SHORT.get(c, c)} is the biggest crop in {share.index[-1]} "
            f"({last[c]:.0f}%). In {share.index[0]} it was {share[c].iloc[0]:.0f}%.")


def sum_crop_growth(season: str, mx: Dict[str, Any]) -> str:
    tb = mx["table"].dropna(subset=["change_pct"])
    if tb.empty:
        return f"Change in each {season} crop's area."
    up, dn = tb.loc[tb["change_pct"].idxmax()], tb.loc[tb["change_pct"].idxmin()]
    if up["crop"] == dn["crop"]:
        return f"From {mx['first_year']} to {mx['last_year']}, {SHORT.get(up['crop'], up['crop'])} changed {up['change_pct']:+.0f}%."
    low_word = "went down the most" if dn["change_pct"] < 0 else "went up the least"
    return (f"From {mx['first_year']} to {mx['last_year']}, {SHORT.get(up['crop'], up['crop'])} went up the most "
            f"({up['change_pct']:+.0f}%). {SHORT.get(dn['crop'], dn['crop'])} {low_word} ({dn['change_pct']:+.0f}%).")


def sum_peers(rk: Dict[str, Any], level: str, parent: str) -> str:
    diff = rk["vs_median"] or 0
    more = "more" if diff >= 0 else "less"
    return (f"{rk['selected']} is number {rk['rank']} among {rk['n']} {level}s of {parent}. It has {rk['share']:.1f}% of the "
            f"total area, which is {abs(diff):.0f}% {more} than a typical {level}.")


def sum_peer_growth(pg: Dict[str, Any], level: str, y0: str, y1: str) -> str:
    return (f"From {y0} to {y1}, the area of {pg['selected']} changed by {pg['value']:+.0f}%. "
            f"A typical {level} changed by {pg['median']:+.0f}%. Rank: {pg['rank']} of {pg['n']}.")


def sum_climate(season: str, seas: pd.DataFrame) -> str:
    d = seas[seas["season"] == season].sort_values("ys")
    if d.empty:
        return ""
    wet = d.loc[d["rain"].idxmax()]
    txt = (f"Bars = {season} rainfall, line = how green the crops were (higher is greener). "
           f"Most rain: {wet['year']} ({wet['rain']:.0f} mm).")
    nd = d.dropna(subset=["ndvi"])
    if len(nd):
        g = nd.loc[nd["ndvi"].idxmax()]
        txt += f" Greenest year: {g['year']}."
    return txt


def sum_scatter(r: float, lag: int) -> str:
    strength = "weak" if abs(r) < 0.3 else "moderate" if abs(r) < 0.5 else "strong"
    when = "in the same month" if lag == 0 else f"{lag} month(s) later"
    if abs(r) < 0.3:
        return f"Each dot is one month. Rain and crop greenness show only a weak link, so rain alone does not explain greenness here."
    trend = "greener" if r > 0 else "less green"
    return (f"Each dot is one month. There is a {strength} link: months with more rain than usual tend to have {trend} "
            f"crops {when}.")


def _place_label(dv, di, te, ci) -> str:
    if not any((ci, te, di, dv)):
        return "Maharashtra (whole state)"
    names = [ci and f"{ci} circle", te and f"{te} taluka", di and f"{di} district", dv and f"{dv} division"]
    return " · ".join(n for n in names if n)


def _on_search_pick():
    items = st.session_state.get("_ca_items") or {}
    it = items.get(st.session_state.get("ca_pick"))
    if it:
        st.session_state["ca_div"] = it["division"] or PH_DIV
        st.session_state["ca_dist"] = it["district"] or PH_DIST
        st.session_state["ca_tal"] = it["tehsil"] or PH_TAL
        st.session_state["ca_cir"] = it["circle"] or PH_CIR
        st.session_state["ca_search"] = ""
    st.session_state["ca_pick"] = NO_PICK


def _init_location_state(tree):
    """First visit: start from the place chosen on Page 3 (if any)."""
    if "ca_div" in st.session_state:
        return
    try:
        d = st.session_state.get("division_select")
        di = st.session_state.get("district_select")
        te = st.session_state.get("tehsil_select")
        ci = st.session_state.get("circle_select")
        d = d if d in tree else PH_DIV
        di = di if d != PH_DIV and di in tree.get(d, {}) else PH_DIST
        te = te if di != PH_DIST and te in tree[d][di] else PH_TAL
        ci = ci if te != PH_TAL and ci in tree[d][di][te] else PH_CIR
    except Exception:
        d, di, te, ci = PH_DIV, PH_DIST, PH_TAL, PH_CIR
    st.session_state.update(ca_div=d, ca_dist=di, ca_tal=te, ca_cir=ci)


def _location_controls(tree) -> Tuple[Optional[str], Optional[str], Optional[str], Optional[str]]:
    _init_location_state(tree)
    s1, s2 = st.columns([1.5, 1.5], vertical_alignment="bottom")
    with s1:
        term = st.text_input("🔎 Search any place", key="ca_search",
                             placeholder="Type a taluka, district, division or circle — e.g. Mohadi, Bhandara")
    matches = _search(term.strip()) if term and term.strip() else []
    items = {}
    for m in matches:
        lvl = {"Tehsil": "Taluka"}.get(m["level"], m["level"])
        where = ", ".join(x for x in (
            f"{m['tehsil']} taluka" if m["level"] == "Circle" else "",
            f"{m['district']} district" if m["level"] in ("Tehsil", "Circle") else "",
            f"{m['division']} division" if m["level"] != "Division" else "",
        ) if x)
        items[f"{m['name']} — {lvl}" + (f" ({where})" if where else "")] = m
    st.session_state["_ca_items"] = items
    with s2:
        if term and term.strip():
            if items:
                opts = [NO_PICK] + list(items)
                if st.session_state.get("ca_pick") not in opts:
                    st.session_state["ca_pick"] = NO_PICK
                st.selectbox("Matches", opts, key="ca_pick", on_change=_on_search_pick)
            else:
                st.caption("No place matches this text — try another spelling.")
        else:
            st.caption("…or choose step by step below.")
    c1, c2, c3, c4 = st.columns(4)
    divs = [PH_DIV] + sorted(tree)
    if st.session_state.get("ca_div") not in divs:
        st.session_state["ca_div"] = PH_DIV
    with c1:
        dv = st.selectbox("Division", divs, key="ca_div")
    dists = [PH_DIST] + (sorted(tree.get(dv, {})) if dv != PH_DIV else [])
    if st.session_state.get("ca_dist") not in dists:
        st.session_state["ca_dist"] = PH_DIST
    with c2:
        di = st.selectbox("District", dists, key="ca_dist")
    tals = [PH_TAL] + (sorted(tree[dv][di]) if dv != PH_DIV and di != PH_DIST and di in tree.get(dv, {}) else [])
    if st.session_state.get("ca_tal") not in tals:
        st.session_state["ca_tal"] = PH_TAL
    with c3:
        te = st.selectbox("Taluka", tals, key="ca_tal")
    cirs = [PH_CIR] + (sorted(tree[dv][di][te]) if te != PH_TAL and te in tree.get(dv, {}).get(di, {}) else [])
    if st.session_state.get("ca_cir") not in cirs:
        st.session_state["ca_cir"] = PH_CIR
    with c4:
        ci = st.selectbox("Circle", cirs, key="ca_cir")
    return (None if dv == PH_DIV else dv, None if di == PH_DIST else di,
            None if te == PH_TAL else te, None if ci == PH_CIR else ci)


# --------------------------------------------------------------------------
# MAIN
# --------------------------------------------------------------------------
def _analyze(df: pd.DataFrame, sel, seasons: List[str], year_sel: str, crop: Optional[str]) -> Dict[str, Any]:
    dv, di, te, ci = sel
    all_years = list(dict.fromkeys(df.sort_values("ys")["year"]))
    ctx: Dict[str, Any] = {
        "seasons": seasons, "crop": crop, "per": {}, "all_years": all_years, "notes": [],
        "highlight": None if year_sel == ALL_YEARS else year_sel, "peer_level": "", "peer_parent": "",
        "sel": sel, "place": _place_label(dv, di, te, ci),
    }
    if ci and df["ys"].min() >= 2024:
        ctx["notes"].append("Circle-level records exist only from 2024-25; earlier years are taluka-level, so they are not shown for a circle.")
    elif ci:
        pass
    selected_name = ci or te or di or dv
    ndvi_data, climate, climate_note = None, None, ""
    try:
        ndvi_data = _ndvi(dv, di, te, ci)
        climate = climate_tables(ndvi_data)
        if ndvi_data is None:
            climate_note = "The NDVI table is not available, so the rainfall ↔ NDVI analysis is skipped."
        elif climate is None:
            climate_note = "No NDVI / rainfall readings were found for this exact place, so the rainfall ↔ NDVI analysis is skipped."
        elif climate["best"] is None:
            climate_note = "Not enough NDVI / rainfall months at this place for a reliable correlation."
    except Exception as exc:  # noqa: BLE001
        climate_note = f"Rainfall ↔ NDVI analysis could not be prepared ({exc})."
    ctx["climate"], ctx["climate_note"] = climate, climate_note
    for s in seasons:
        sdf = season_frame(df, s)
        vals = metric_values(sdf, crop if crop and crop in SEASON_CROPS[s] else None)
        stats = growth_stats(vals.tolist(), sdf.set_index("year")["ys"].reindex(vals.index).tolist(), vals.index.tolist())
        valid_years = stats.get("years", [])
        if year_sel != ALL_YEARS:
            fy = year_sel if year_sel in valid_years else None
        else:
            fy = valid_years[-1] if valid_years else None
        a: Dict[str, Any] = {"sdf": sdf, "vals": vals, "stats": stats, "focus_year": fy,
                             "focus_at": at_year(stats, fy) if fy else {}, "mix": mix_tables(sdf, s)}
        # peers
        a["rank"] = a["peer_growth"] = None
        peer_crop = crop if crop and crop in SEASON_CROPS[s] else None
        if fy and selected_name:
            try:
                peers = _peers(dv, di, te, ci, s, fy)
                if peers:
                    ctx["peer_level"] = peers["level"].lower()
                    ctx["peer_parent"] = peers["parent"]
                    a["peers"] = peers
                    a["rank"] = rank_info(peer_values(peers, s, peer_crop), selected_name)
                    first_y = valid_years[0]
                    if first_y != fy:
                        p0 = _peers(dv, di, te, ci, s, first_y)
                        a["peer_first_year"] = first_y
                        a["peer_growth"] = peer_growth(peer_values(p0, s, peer_crop), peer_values(peers, s, peer_crop), selected_name)
            except Exception as exc:  # noqa: BLE001
                ctx["notes"].append(f"Peer comparison for {s} could not be prepared ({exc}).")
        # health
        focus_ys = None
        if fy and stats.get("n"):
            focus_ys = int(stats["ys"][stats["years"].index(fy)])
        a["health"] = season_health(s, focus_ys, climate, a["focus_at"]) if fy else None
        ctx["per"][s] = a
    return ctx


def _kpi_strip(ctx):
    for s in ctx["seasons"]:
        a = ctx["per"][s]
        st_, fy, at = a["stats"], a["focus_year"], a["focus_at"]
        crop_txt = f" · {ctx['crop']}" if ctx["crop"] and ctx["crop"] in SEASON_CROPS[s] else ""
        st.markdown(f'<div class="ca-seas">{SEASON_ICON[s]} {s}{esc(crop_txt)}</div>', unsafe_allow_html=True)
        if not st_.get("n") or not fy:
            if ctx["highlight"]:
                st.info(f"No {s} data for {ctx['highlight']} at this place.")
            else:
                st.info(f"No {s} data at this place.")
            continue
        cols = st.columns(4)
        yoy = at.get("vs_avg5")
        with cols[0]:
            st.markdown(_card(f"Area · {fy}", fmt_ha(at["value"]),
                              f"{arrow(yoy)} {fmt_pct(yoy, 0)} vs {at['avg5_n']}-yr average" if _isnum(yoy) else "needs 3+ years of data",
                              _kind(yoy), f"{st_['n']} years of data ({st_['first_year']} → {st_['last_year']})", s),
                        unsafe_allow_html=True)
        with cols[1]:
            cg = st_.get("cagr")
            st.markdown(_card("Growth per year (CAGR)", fmt_pct(cg) if _isnum(cg) else "–",
                              f"{arrow(st_['change_pct'])} {fmt_pct(st_['change_pct'])} overall" if _isnum(st_.get("change_pct")) else None,
                              _kind(st_.get("change_pct")), f"{st_['first_year']} → {st_['last_year']}", s), unsafe_allow_html=True)
        with cols[2]:
            vm = at.get("vs_mean")
            st.markdown(_card("Vs own average", fmt_pct(vm, 0) if _isnum(vm) else "–",
                              None, "nt", f"average {fmt_ha(st_['mean'])} · variation {st_['cv']:.0f}%" if _isnum(st_.get("cv")) else "", s),
                        unsafe_allow_html=True)
        with cols[3]:
            rk = a.get("rank")
            if rk:
                st.markdown(_card(f"Rank among {ctx['peer_level']}s", f"#{rk['rank']} of {rk['n']}",
                                  f"{rk['share']:.1f}% of {ctx['peer_parent']}", "nt",
                                  f"{fmt_pct(rk['vs_median'], 0)} vs typical {ctx['peer_level']}", s), unsafe_allow_html=True)
            else:
                h = a.get("health")
                st.markdown(_card("Status", f"{h['emoji']} {h['status']}" if h else "–", None, "nt",
                                  "rule-based: rainfall, NDVI and area change" if h else "", s), unsafe_allow_html=True)


def _takeaways(ins: List[Dict[str, str]]):
    pri = {"bad": 0, "warn": 1, "good": 2, "info": 3}
    order = sorted(ins, key=lambda i: (pri[i["kind"]], i["group"] != "Alerts"))
    pick = [i for i in order if i["group"] != "Data"][:4]
    if not pick:
        return
    li = "".join(f"<li>{esc(i['text'])}</li>" for i in pick)
    st.markdown(f'<div class="ca-take"><h4>💡 Key takeaways</h4><ul style="margin:0;padding-left:20px">{li}</ul></div>',
                unsafe_allow_html=True)


def _tab_trend(ctx):
    seasons = ctx["seasons"]
    have = [s for s in seasons if ctx["per"][s]["stats"].get("n")]
    if not have:
        st.info("No data to analyse for this selection.")
        return
    crop_txt = f" — {ctx['crop']}" if ctx["crop"] else " — total sown area"
    st.markdown("##### 1. How much area was sown each year?")
    _plot(fig_trend(ctx["per"], have, ctx["highlight"], f"{ctx['place']}{crop_txt}"), "ca_trend",
          sum_trend(ctx["per"], have, crop_txt))
    st.caption("Bars = sown area · solid line = 3-year average · dashed line = overall direction (◇ = rough guess for next year).")
    if any(ctx["per"][s]["stats"]["n"] >= 3 for s in have):
        st.markdown("##### 2. Is each year above or below the 5-year average?")
        cols = st.columns(len(have))
        for col, s in zip(cols, have):
            st_ = ctx["per"][s]["stats"]
            if st_["n"] >= 3:
                with col:
                    fig = fig_vs_avg(s, st_, ctx["highlight"])
                    if fig is not None:
                        _plot(fig, f"ca_vsavg_{s}", sum_vs_avg(s, st_))
        st.caption("Each bar compares that year with the average of the (up to) 5 years before it. "
                   "At least 2 earlier years are needed.")
    rows = []
    for s in have:
        st_ = ctx["per"][s]["stats"]
        rows.append({
            "Season": s, "Years": st_["n"], "Average (ha)": round(st_["mean"]), "Median (ha)": round(st_["median"]),
            "Std dev (ha)": round(st_["std"]), "Variation (CV %)": round(st_["cv"], 1) if _isnum(st_["cv"]) else None,
            "Peak": f"{st_['peak_year']} ({fmt_short(st_['peak'])})", "Lowest": f"{st_['low_year']} ({fmt_short(st_['low'])})",
            "Overall change %": round(st_["change_pct"], 1) if _isnum(st_["change_pct"]) else None,
            "CAGR %/yr": round(st_["cagr"], 2) if _isnum(st_["cagr"]) else None,
            "Trend (ha/yr)": round(st_["slope"]) if _isnum(st_["slope"]) else None,
            "Trend R²": round(st_["r2"], 2) if _isnum(st_["r2"]) else None,
            "Next year (indicative)": f"{st_['proj_year']}: {fmt_short(st_['proj'])}" if st_["proj"] is not None else None,
        })
    with st.expander("📐 Detailed numbers (average, variation, trend…)"):
        _table(pd.DataFrame(rows), "Statistics")


def _tab_mix(ctx):
    if ctx["crop"] is not None:
        st.caption(f"This tab always shows all crops of the season (your crop filter “{ctx['crop']}” applies to the first tab).")
    for s in ctx["seasons"]:
        a = ctx["per"][s]
        mx = a.get("mix")
        if mx is None:
            st.info(f"No {s} crop-mix data at this place.")
            continue
        fy = a["focus_year"]
        st.markdown(f'<div class="ca-seas">{SEASON_ICON[s]} {s}</div>', unsafe_allow_html=True)
        if fy and fy in mx["area"].index:
            crops = SEASON_CROPS[s]
            cur = [float(mx["area"].loc[fy, c]) for c in crops]
            idx = list(mx["area"].index).index(fy)
            prior = mx["area"].iloc[max(0, idx - 5):idx]
            if len(prior) >= 2:
                prev = [float(prior[c].mean()) for c in crops]
                prev_year = f"the average of the previous {len(prior)} years"
            else:
                prev, prev_year = [None] * len(crops), None
            st.markdown(f"##### Which crops are grown most in {fy}?")
            _plot(fig_snapshot(s, fy, crops, cur, prev, prev_year), f"ca_snap_{s}", sum_snapshot(s, fy, crops, cur))
            st.caption("The arrow and % next to each bar compare the crop with the average of the previous 5 years (when available).")
        if len(mx["area"]) >= 2:
            st.markdown("##### How did the crop mix change over the years?")
            _plot(fig_mix_stack(s, mx), f"ca_stack_{s}", sum_stack(s, mx))
            st.markdown("##### Which crops went up or down?")
            _plot(fig_crop_growth(s, mx), f"ca_growth_{s}", sum_crop_growth(s, mx))


def _tab_benchmark(ctx):
    if not ctx["peer_level"]:
        st.info("Pick a Division, District, Taluka or Circle to compare it with its sister units "
                "(a whole-state view has nothing to be compared with).")
        return
    lvl, parent = ctx["peer_level"], ctx["peer_parent"]
    st.caption(f"Compared with the other {lvl}s of {parent}.")
    for s in ctx["seasons"]:
        a = ctx["per"][s]
        st.markdown(f'<div class="ca-seas">{SEASON_ICON[s]} {s} · {esc(a["focus_year"] or "–")}</div>', unsafe_allow_html=True)
        rk = a.get("rank")
        if not rk:
            st.info(f"No {s} comparison available (no data for this selection or its sister units).")
            continue
        crop_txt = f" — {ctx['crop']}" if ctx["crop"] and ctx["crop"] in SEASON_CROPS[s] else " — total area"
        c1, c2, c3 = st.columns(3)
        with c1:
            st.markdown(_card("Rank", f"#{rk['rank']} of {rk['n']}", f"top {100 - rk['percentile']:.0f}%" if rk["n"] > 1 else None,
                              "up" if rk["percentile"] >= 66 else "nt", f"{lvl}s of {parent}", s), unsafe_allow_html=True)
        with c2:
            st.markdown(_card(f"Share of {parent}", f"{rk['share']:.1f}%", None, "nt", f"{fmt_ha(rk['value'])} of {fmt_ha(rk['total'])}", s),
                        unsafe_allow_html=True)
        with c3:
            st.markdown(_card(f"Vs typical {lvl}", fmt_pct(rk["vs_median"], 0), None, _kind(rk["vs_median"]),
                              f"typical (median) {fmt_ha(rk['median'])}", s), unsafe_allow_html=True)
        st.markdown(f"##### Where does it stand among the {lvl}s?")
        fig = fig_peers(rk, s, lvl, f"{SEASON_ICON[s]} {s} {a['focus_year']}{crop_txt}")
        fig.update_yaxes(title=lvl.title())
        _plot(fig, f"ca_peers_{s}", sum_peers(rk, lvl, parent))
        pg = a.get("peer_growth")
        if pg:
            st.markdown(f"##### Is it growing faster or slower than other {lvl}s?")
            fig = fig_peer_growth(pg, s, f"{SEASON_ICON[s]} {s} — growth {a['peer_first_year']} → {a['focus_year']}", lvl.title())
            fig.update_yaxes(title=lvl.title())
            _plot(fig, f"ca_pgrowth_{s}", sum_peer_growth(pg, lvl, a["peer_first_year"], a["focus_year"]))
        else:
            st.caption("Growth comparison needs at least two years of data at this place and its sister units.")


def _tab_climate(ctx):
    cl = ctx.get("climate")
    if cl is None:
        st.info(ctx.get("climate_note") or "No NDVI / rainfall data for this place.")
        return
    st.caption(f"Based on {cl['circles']} circle(s) with NDVI readings. Kharif = Jun–Oct, Rabi = Nov–Mar. "
               "NDVI is a satellite measure of how green the crops are. Rainfall is the average per circle.")
    for s in ctx["seasons"]:
        a = ctx["per"][s]
        seas = cl["season"]
        if seas[seas["season"] == s].empty:
            continue
        st.markdown(f'<div class="ca-seas">{SEASON_ICON[s]} {s}</div>', unsafe_allow_html=True)
        h = a.get("health")
        if h and h["status"] != "No data":
            items = "".join(f"<li>{'✅' if k == 'good' else '⚠️' if k == 'bad' else 'ℹ️'} {esc(t)}</li>" for k, t in h["reasons"])
            st.markdown(
                f'<div class="ca-health" style="border-left:6px solid {h["color"]}"><div class="st" style="color:{h["color"]}">'
                f'{h["emoji"]} {esc(s)} {esc(a["focus_year"])}: {h["status"]}</div>'
                f'<ul style="margin:6px 0 0;padding-left:20px">{items}</ul>'
                f'<div class="ca-note">Rule: +1 point for each of — rainfall 20%+ below usual, NDVI 1+ SD below usual, '
                f'sown area down 10%+. 0 = Normal, 1 = Watch, 2+ = Alert.</div></div>', unsafe_allow_html=True)
        st.markdown("##### Rainfall and crop greenness by year")
        _plot(fig_climate(s, seas, {}), f"ca_clim_{s}", sum_climate(s, seas))
    if cl["scatter"] and cl["best"]:
        st.markdown("##### Does more rain make the crops greener?")
        _plot(fig_scatter(cl["scatter"], cl["best"]["lag"], cl["best"]["r_anom"]), "ca_scatter",
              sum_scatter(cl["best"]["r_anom"], cl["best"]["lag"]))
        st.caption("r goes from −1 to +1 (0 = no link). The normal monsoon cycle is removed, so the link is not fake. "
                   "A link is not proof of cause.")
    rows = []
    for s in ctx["seasons"]:
        a = ctx["per"][s]
        seas = cl["season"]
        d = seas[seas["season"] == s].set_index("year")
        area = pd.Series(dict(zip(a["stats"].get("years", []), a["stats"].get("values", []))))
        j = pd.concat([area.rename("area"), d[["rain", "ndvi"]]], axis=1, join="inner")
        for name in ("rain", "ndvi"):
            r, n = _pearson(j["area"].to_numpy(), j[name].to_numpy(), min_n=5)
            rows.append({"Season": s, "Crop area vs": "Season rainfall" if name == "rain" else "Season NDVI",
                         "Years (n)": n, "Correlation r": round(r, 2) if r is not None else None,
                         "Reading": ("not enough years (need 5+)" if r is None else
                                     "weak" if abs(r) < 0.3 else "moderate" if abs(r) < 0.5 else "strong")})
    if rows:
        st.markdown("**🔗 Crop area vs season climate** (few years → treat as a hint only)")
        _table(pd.DataFrame(rows), "Crop area vs season climate")


def _tab_insights(ctx, ins):
    if not ins:
        st.info("No insights for this selection.")
        return
    order = ["Alerts", "Trend", "Crop mix", "Benchmark", "Rainfall ↔ NDVI", "Data"]
    for g in order:
        gi = [i for i in ins if i["group"] == g]
        if not gi:
            continue
        icon = {"Alerts": "🚨", "Trend": "📈", "Crop mix": "🌾", "Benchmark": "🏆", "Rainfall ↔ NDVI": "🌧️", "Data": "🗂️"}[g]
        st.markdown(f'<div class="ca-grp">{icon} {g}</div>', unsafe_allow_html=True)
        for i in gi:
            st.markdown(f'<div class="ca-ins {i["kind"]}">{esc(i["text"])}</div>', unsafe_allow_html=True)
    st.markdown('<div class="ca-note">Insights are generated automatically from the numbers on this page with fixed rules '
                '(e.g. ±10% = notable change, |z| ≥ 1.5 = unusual year). Projections are straight-line extrapolations, '
                'not forecasts.</div>', unsafe_allow_html=True)


def _tab_data(ctx, df: pd.DataFrame):
    rows = []
    for s in ctx["seasons"]:
        a = ctx["per"][s]
        sdf, st_ = a["sdf"], a["stats"]
        if not st_.get("n"):
            continue
        v5 = dict(zip(st_["years"], st_["vs_avg5"]))
        for _, r in sdf.iterrows():
            if not _isnum(r["total"]):
                continue
            row = {"Season": s, "Year": r["year"], "Total area (ha)": round(r["total"], 1),
                   "Vs 5-yr avg %": round(v5[r["year"]], 2) if _isnum(v5.get(r["year"])) else None}
            for c in SEASON_CROPS[s]:
                row[c] = round(r[_col(c)], 1)
            rows.append(row)
    if rows:
        table = pd.DataFrame(rows)
        st.markdown("**📋 Year-wise area (hectares)**")
        _table(table, "Year-wise area (hectares)")
        st.download_button("⬇️ Download this table (CSV)", data=table.to_csv(index=False).encode("utf-8-sig"),
                           file_name="yes-tech-location-analytics.csv", mime="text/csv", key="ca_dl")
    for s in ctx["seasons"]:
        mx = ctx["per"][s].get("mix")
        if mx is not None:
            t = mx["table"].copy()
            t.columns = ["Crop", "First year (ha)", "Last year (ha)", "Change (ha)", "Change %", "CAGR %/yr",
                         "Share first %", "Share last %", "Shift (pp)"]
            st.markdown(f"**🌾 {s} — crop-wise growth ({mx['first_year']} → {mx['last_year']})**")
            _table(t.round(2), f"{s} - crop-wise growth ({mx['first_year']} to {mx['last_year']})")
        rk = ctx["per"][s].get("rank")
        if rk:
            t = pd.DataFrame([{"Rank": i + 1, ctx["peer_level"].title(): n, "Area (ha)": round(v, 1),
                               "Share %": round(v / rk["total"] * 100, 2)} for i, (n, v) in enumerate(rk["items"])])
            st.markdown(f"**🏆 {s} {ctx['per'][s]['focus_year']} — ranking among {ctx['peer_level']}s**")
            _table(t, f"{s} {ctx['per'][s]['focus_year']} - ranking among {ctx['peer_level']}s")


def render_crop_analytics(collect: Optional[list] = None) -> None:
    """The whole Location Analytics section (called from page_five).

    collect: optional list; every graph / table drawn is appended to it
    as ("fig", figure, summary) / ("table", dataframe, title) for the PDF report."""
    _REPORT.items = collect
    st.markdown(_CSS, unsafe_allow_html=True)
    st.markdown('<div class="ca-head">📍 Location Analytics</div>'
                '<div class="ca-sub">Pick a place, then a season and year. Every graph has a one-line summary under it.</div>',
                unsafe_allow_html=True)
    try:
        tree = _tree()
    except Exception as exc:  # noqa: BLE001
        st.warning(f"⚠️ The location list could not be read from the database: {exc}")
        return
    sel = _location_controls(tree)
    dv, di, te, ci = sel
    try:
        rows = _series(dv, di, te, ci)
    except Exception as exc:  # noqa: BLE001
        st.warning(f"⚠️ Could not read crop data from the database: {exc}")
        return
    df = build_frame(rows)
    st.markdown(f'<div class="ca-place">📍 <b>{esc(_place_label(dv, di, te, ci))}</b></div>', unsafe_allow_html=True)
    if df.empty or df["total"].notna().sum() == 0:
        st.warning("No crop-area records were found for this place. Try a larger area (district / division) "
                   "or another spelling. For a circle, data exists only from 2024-25.")
        return

    f1, f2, f3 = st.columns([1.1, 1, 1.4])
    with f1:
        season_sel = st.radio("Season", ["Both", "Kharif", "Rabi"], horizontal=True, key="ca_season")
    years = list(dict.fromkeys(df.sort_values("ys")["year"]))
    year_opts = [ALL_YEARS] + years
    if st.session_state.get("ca_year") not in year_opts:
        st.session_state["ca_year"] = ALL_YEARS
    with f2:
        year_sel = st.selectbox("Year", year_opts, key="ca_year")
    crop_pool = (SEASON_CROPS["Kharif"] + SEASON_CROPS["Rabi"]) if season_sel == "Both" else SEASON_CROPS[season_sel]
    crop_opts = [ALL_CROPS] + crop_pool
    if st.session_state.get("ca_crop") not in crop_opts:
        st.session_state["ca_crop"] = ALL_CROPS
    with f3:
        crop_sel = st.selectbox("Crop (optional)", crop_opts, key="ca_crop")
    crop = None if crop_sel == ALL_CROPS else crop_sel
    seasons = SEASONS if season_sel == "Both" else [season_sel]
    if crop:
        owner = "Kharif" if crop in SEASON_CROPS["Kharif"] else "Rabi"
        seasons = [owner]
        if season_sel == "Both":
            st.caption(f"{crop} is a {owner} crop, so only {owner} is analysed.")
    seasons = [s for s in seasons if not season_frame(df, s).empty]
    if not seasons:
        st.warning("No data for the chosen season at this place.")
        return

    with st.spinner("Calculating analytics…"):
        ctx = _analyze(df, sel, seasons, year_sel, crop)
        ins = build_insights(ctx)

    _kpi_strip(ctx)
    _takeaways(ins)
    t1, t2, t3, t4, t5, t6 = st.tabs(
        ["📈 Area over the years", "🌾 Crops", "🏆 Compare places", "🌧️ Rain & greenness", "🧠 Key findings", "📋 Tables"])
    with t1:
        _tab_trend(ctx)
    with t2:
        _tab_mix(ctx)
    with t3:
        _tab_benchmark(ctx)
    with t4:
        _tab_climate(ctx)
    with t5:
        _tab_insights(ctx, ins)
    with t6:
        _tab_data(ctx, df)