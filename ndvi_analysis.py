"""
Indices Analysis (NDVI, NDWI, MAI, VCI, rainfall) - section of the Statistical Analysis page (statistical_analysis.py).

It is drawn BELOW the four crop-pattern graphs and does not touch them.
The graphs follow the reference dashboard (Final_Dashboard_NDVI_NDWI_MAI_
Rainfall_VCI_v5.html): same selection fields (Division / District / Taluka /
Circle, Years, Months) and the same graphs, but the numbers come live from the
`ndvi` table of the PostgreSQL database (through db.py).

Called from page_five() in statistical_analysis.py:

    import ndvi_analysis
    ndvi_analysis.render_ndvi_analysis()
"""

import threading
from collections import Counter
from typing import Any, Dict, List, Optional

import streamlit as st

import db

MONTH_NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

# Colours of the reference dashboard (so the graphs read the same way)
C_NDVI = "#3c6a34"      # vegetation
C_NDWI = "#2e6e8e"      # moisture
C_RAIN = "#8fbdd2"      # rainfall bars
C_MAI = "#c98a2b"
C_VCI = "#8a5fb0"
C_GOOD = "#6f9b4f"
C_MODERATE = "#c98a2b"
C_POOR = "#a4482c"
SEASON_PALETTE = ["#a4482c", "#c98a2b", "#3c6a34", "#2e6e8e", "#8a5fb0", "#c65c9a"]

# Colours of the YES-TECH page
INK = "#17202D"
MUTED = "#667180"
GRID = "#ECE6D8"
LINE = "#DED7C8"
FONT = "Inter, Segoe UI, system-ui, sans-serif"

_CSS = """
<style>
/* Same box as the "Statistical Analysis" header (classes come from test1.py), slightly lower */
.dash-hero.stat-hero { padding: 16px 28px; }
.dash-hero.stat-hero .dash-title { font-size: 1.55rem; margin: 0 0 3px; }
.dash-hero.stat-hero .dash-sub { line-height: 1.45; }
.nd-short { margin: -2px 0 18px; padding: 9px 14px; border-left: 4px solid #DDA83A; background: #FBF8EE; border-radius: 8px; color: #17202D; font-size: .92rem; line-height: 1.45; }
.nd-line { height: 3px; border-radius: 3px; margin: 56px 0 26px; background: linear-gradient(90deg,#0B1930,#244A78 50%,#DDA83A); }
.nd-h3 { font-size: 1.02rem; font-weight: 700; color: #0B1930; margin: 0 0 2px 0; }
.nd-note { font-size: .84rem; color: #667180; margin: 0 0 6px 0; line-height: 1.45; }
.nd-legend { display: flex; flex-wrap: wrap; gap: 6px 16px; justify-content: center; font-size: .86rem; color: #17202D; margin-top: 2px; }
.nd-dot { display: inline-block; width: 10px; height: 10px; border-radius: 50%; margin-right: 6px; }
.nd-meta { font-size: .86rem; color: #667180; margin: 4px 0 10px 0; }
.nd-foot { font-size: .8rem; color: #667180; margin-top: 6px; line-height: 1.5; }
@media (max-width: 700px) {
    .dash-hero.stat-hero { padding: 13px 16px; }
    .dash-hero.stat-hero .dash-title { font-size: 1.3rem; }
}
</style>
"""



def _chart_config() -> Dict[str, Any]:
    return {
        "responsive": True,
        "displaylogo": False,
        "scrollZoom": False,
        "modeBarButtonsToRemove": ["lasso2d", "select2d", "autoScale2d"],
        "toImageButtonOptions": {"format": "png", "filename": "yes-tech-ndvi-analysis", "scale": 2},
    }


# ---------------------------------------------------------------------------
# Cached database access
# ---------------------------------------------------------------------------
@st.cache_data(ttl=60, show_spinner=False)
def _table_ready() -> bool:
    return db.ndvi_table_ready()


@st.cache_data(ttl=3600, show_spinner=False)
def _options() -> Dict[str, Any]:
    return db.get_ndvi_options()


@st.cache_data(ttl=900, show_spinner="Reading NDVI data ...")
def _analysis(division, district, taluka, circle, years, months) -> Dict[str, Any]:
    return db.get_ndvi_analysis(
        division, district, taluka, circle,
        list(years) if years else None,
        list(months) if months else None,
    )


# ---------------------------------------------------------------------------
# Selection fields
# ---------------------------------------------------------------------------
def _reset_filters() -> None:
    # New widget keys (they contain this counter) => every field starts again
    st.session_state["nd_reset"] = st.session_state.get("nd_reset", 0) + 1


def _multi_pick(label: str, options: List[int], fmt, key: str) -> List[int]:
    """Clickable chips (st.pills) where several values can be on at once.
    Falls back to a multiselect on older Streamlit versions."""
    default = list(options)
    try:
        picked = st.pills(label, options, selection_mode="multi", default=default, format_func=fmt, key=key)
    except Exception:  # noqa: BLE001
        picked = st.multiselect(label, options, default=default, format_func=fmt, key=key)
    return list(picked or [])


def _render_filters(options: Dict[str, Any]) -> Dict[str, Any]:
    locs = options["locations"]          # (division, district, taluka, circle)
    all_years = list(options["years"])
    rc = st.session_state.get("nd_reset", 0)

    with st.container(border=True):
        c1, c2, c3, c4, c5 = st.columns([1, 1, 1, 1, 0.62])

        with c1:
            divisions = sorted({l[0] for l in locs})
            div = st.selectbox("Division", [None] + divisions, key=f"nd_div_{rc}",
                               format_func=lambda v: "All divisions" if v is None else v)

        with c2:
            districts = sorted({l[1] for l in locs if div is None or l[0] == div})
            dist = st.selectbox("District", [None] + districts, key=f"nd_dist_{rc}_{div}",
                                format_func=lambda v: "All districts" if v is None else v)

        with c3:
            talukas = sorted(
                {(l[1], l[2]) for l in locs if (div is None or l[0] == div) and (dist is None or l[1] == dist)},
                key=lambda t: (t[1], t[0]),
            )

            def _fmt_taluka(v):
                if v is None:
                    return "All talukas"
                return v[1] if dist else f"{v[1]} ({v[0]})"

            tal = st.selectbox("Taluka", [None] + talukas, key=f"nd_tal_{rc}_{div}_{dist}",
                               format_func=_fmt_taluka)

        with c4:
            circles = sorted(
                {
                    (l[1], l[2], l[3]) for l in locs
                    if (div is None or l[0] == div)
                    and (dist is None or l[1] == dist)
                    and (tal is None or (l[1], l[2]) == tal)
                },
                key=lambda t: (t[2], t[1], t[0]),
            )

            def _fmt_circle(v):
                if v is None:
                    return f"All circles ({len(circles)})" if len(circles) > 400 else "All circles"
                if tal:
                    return v[2]
                return f"{v[2]} — {v[1]}" if dist else f"{v[2]} — {v[1]}, {v[0]}"

            cir = st.selectbox("Circle", [None] + circles, key=f"nd_cir_{rc}_{div}_{dist}_{tal}",
                               format_func=_fmt_circle)

        with c5:
            st.markdown("<div style='height:1.78rem'></div>", unsafe_allow_html=True)
            st.button("Reset filters", key="nd_reset_btn", on_click=_reset_filters, width="stretch")

        y_col, m_col = st.columns([1, 1.7])
        with y_col:
            years_sel = _multi_pick("Years", all_years, lambda v: str(v), f"nd_years_{rc}")
        with m_col:
            months_sel = _multi_pick("Months", list(range(1, 13)), lambda v: MONTH_NAMES[v - 1], f"nd_months_{rc}")

    note = None
    if not years_sel:
        years_sel, note = all_years, "Select at least one year - showing all years."
    if not months_sel:
        months_sel, note = list(range(1, 13)), "Select at least one month - showing all months."
    if note:
        st.caption(note)

    # Resolve the chosen taluka / circle to names (taluka and circle names repeat in the state)
    district_f, taluka_f, circle_f = dist, None, None
    if cir:
        district_f, taluka_f, circle_f = cir
    elif tal:
        district_f, taluka_f = tal

    return {
        "division": div,
        "district": district_f,
        "taluka": taluka_f,
        "circle": circle_f,
        "years": None if len(years_sel) == len(all_years) else sorted(years_sel),
        "months": None if len(months_sel) == 12 else sorted(months_sel),
        "years_shown": sorted(years_sel),
    }


# ---------------------------------------------------------------------------
# Figures (same graph types as the reference dashboard)
# ---------------------------------------------------------------------------
def _style(fig, height: int, legend: bool = True) -> None:
    fig.update_layout(
        height=height,
        margin=dict(l=8, r=8, t=20, b=120 if legend else 50),
        font=dict(family=FONT, size=12, color=INK),
        paper_bgcolor="white",
        plot_bgcolor="white",
        showlegend=legend,
        legend=dict(orientation="h", yanchor="top", y=-0.3, xanchor="center", x=0.5, title_text="", font=dict(size=12)),
        hoverlabel=dict(font=dict(family=FONT, size=12)),
    )
    fig.update_xaxes(showgrid=False, linecolor=LINE, tickfont=dict(color=MUTED, size=11))
    fig.update_yaxes(gridcolor=GRID, zeroline=False, linecolor=LINE, tickfont=dict(color=MUTED, size=11))


def _ym_label(year: int, month: int) -> str:
    return f"{MONTH_NAMES[month - 1]} '{str(year)[2:]}"


def _fig_trend(trend: List[Dict[str, Any]]):
    import plotly.graph_objects as pgo

    x = [_ym_label(r["year"], r["month"]) for r in trend]
    fig = pgo.Figure()
    fig.add_trace(pgo.Scatter(
        x=x, y=[None if r["ndvi"] is None else round(r["ndvi"], 3) for r in trend],
        name="Crop greenness (NDVI)", mode="lines", line=dict(color=C_NDVI, width=2.4, shape="spline", smoothing=0.6),
        connectgaps=False, hovertemplate="NDVI: %{y:.3f}<extra></extra>",
    ))
    fig.add_trace(pgo.Scatter(
        x=x, y=[None if r["ndwi"] is None else round(r["ndwi"], 3) for r in trend],
        name="Moisture (NDWI)", mode="lines", line=dict(color=C_NDWI, width=2.4, shape="spline", smoothing=0.6),
        connectgaps=False, hovertemplate="NDWI: %{y:.3f}<extra></extra>",
    ))
    _style(fig, 380)
    fig.update_yaxes(range=[0, 1], dtick=0.2)
    fig.update_xaxes(type="category", nticks=14, tickangle=0)
    fig.update_layout(hovermode="x unified")
    return fig


def _fig_rain(trend: List[Dict[str, Any]]):
    import plotly.graph_objects as pgo

    x = [_ym_label(r["year"], r["month"]) for r in trend]
    fig = pgo.Figure()
    fig.add_trace(pgo.Bar(
        x=x, y=[round(r["rain"], 1) for r in trend], name="Rainfall (mm)", marker_color=C_RAIN,
        hovertemplate="Rainfall: %{y:,.1f} mm<extra></extra>",
    ))
    fig.add_trace(pgo.Scatter(
        x=x, y=[None if r["mai"] is None else round(r["mai"], 1) for r in trend], name="Moisture adequacy (MAI %)",
        mode="lines", line=dict(color=C_MAI, width=2.2, shape="spline", smoothing=0.6), yaxis="y2",
        connectgaps=False, hovertemplate="MAI: %{y:.1f}%<extra></extra>",
    ))
    fig.add_trace(pgo.Scatter(
        x=x, y=[None if r["vci"] is None else round(r["vci"], 1) for r in trend], name="Crop condition (VCI %)",
        mode="lines", line=dict(color=C_VCI, width=2.2, dash="dash", shape="spline", smoothing=0.6), yaxis="y2",
        connectgaps=False, hovertemplate="VCI: %{y:.1f}%<extra></extra>",
    ))
    _style(fig, 340)
    fig.update_layout(
        hovermode="x unified",
        yaxis=dict(title=dict(text="mm", font=dict(size=11, color=MUTED))),
        yaxis2=dict(title=dict(text="%", font=dict(size=11, color=MUTED)), overlaying="y", side="right",
                    showgrid=False, tickfont=dict(color=MUTED, size=11)),
    )
    fig.update_xaxes(type="category", nticks=12, tickangle=0)
    return fig


def _fig_compare(yearly: List[Dict[str, Any]]):
    import plotly.graph_objects as pgo

    x = [str(r["year"]) for r in yearly]

    def vals(key, scale=1.0):
        return [None if r[key] is None else round(r[key] * scale, 1) for r in yearly]

    series = [
        ("Greenness NDVI (×100)", vals("ndvi", 100), C_NDVI),
        ("Moisture NDWI (×100)", vals("ndwi", 100), C_NDWI),
        ("Moisture adequacy MAI (%)", vals("mai"), C_MAI),
        ("Crop condition VCI (%)", vals("vci"), C_VCI),
    ]
    fig = pgo.Figure()
    top = 100.0
    for name, y, colour in series:
        fig.add_trace(pgo.Bar(x=x, y=y, name=name, marker_color=colour,
                              hovertemplate=name + ": %{y:.1f}<extra></extra>"))
        top = max([top] + [v for v in y if v is not None])
    _style(fig, 380)
    fig.update_layout(barmode="group", bargap=0.22, bargroupgap=0.06, hovermode="x unified")
    fig.update_yaxes(range=[0, top * 1.04 if top > 100 else 100])
    fig.update_xaxes(type="category")
    return fig


def _unique_labels(rows: List[Dict[str, Any]], level: str) -> List[str]:
    counts = Counter(r["name"] for r in rows)
    labels: List[str] = []
    for r in rows:
        name = r["name"]
        if counts[name] > 1:
            name = f"{name} ({r['district']})" if level == "taluka" else f"{name} ({r['taluka']})"
        labels.append(name)
    seen: Counter = Counter()
    unique: List[str] = []
    for label in labels:           # last safety net: a bar chart needs unique category names
        seen[label] += 1
        unique.append(label if seen[label] == 1 else f"{label} #{seen[label]}")
    return unique


def _fig_rank(level: str, rank: List[Dict[str, Any]]):
    import plotly.graph_objects as pgo

    for r, label in zip(rank, _unique_labels(rank, level)):
        r["label"] = label
    if len(rank) <= 16:
        shown = list(rank)
    else:
        top = rank[:8]
        bottom = list(reversed(rank[-8:]))
        shown = top + [{"label": "…", "avg": None}] + bottom
    colours = [
        "rgba(0,0,0,0)" if r["avg"] is None
        else (C_POOR if r["avg"] < 0.4 else C_MODERATE if r["avg"] < 0.5 else C_GOOD)
        for r in shown
    ]
    fig = pgo.Figure(pgo.Bar(
        x=[r["avg"] if r["avg"] is None else round(r["avg"], 3) for r in shown],
        y=[r["label"] for r in shown], orientation="h", marker_color=colours,
        hovertemplate="%{y}: %{x:.3f}<extra></extra>", name="Average NDVI",
    ))
    _style(fig, max(320, 26 * len(shown) + 60), legend=False)
    fig.update_xaxes(range=[0, 1], gridcolor=GRID)
    fig.update_yaxes(autorange="reversed", showgrid=False, type="category", tickfont=dict(size=11, color=INK))
    return fig


def _fig_mix(cats: Dict[str, Dict[str, int]]):
    """One graph instead of three donuts: share of Good / Moderate / Poor readings for each index."""
    import plotly.graph_objects as pgo

    rows = [("NDVI", "Crop greenness (NDVI)"), ("NDWI", "Moisture (NDWI)"), ("VCI", "Crop condition (VCI)")]
    fig = pgo.Figure()
    for key, label, colour in (("good", "Good", C_GOOD), ("moderate", "Moderate", C_MODERATE), ("poor", "Poor", C_POOR)):
        xs, ys = [], []
        for idx, nice in rows:
            c = cats.get(idx.lower()) or {}
            tot = sum(c.get(k, 0) for k in ("good", "moderate", "poor"))
            xs.append(round(100 * c.get(key, 0) / tot, 1) if tot else 0.0)
            ys.append(nice)
        fig.add_trace(pgo.Bar(x=xs, y=ys, name=label, orientation="h", marker_color=colour,
                              text=[f"{v:.0f}%" for v in xs], textposition="outside", cliponaxis=False,
                              hovertemplate="%{y}: %{x:.1f}% " + label.lower() + " readings<extra></extra>"))
    _style(fig, 340)
    fig.update_layout(barmode="group", bargap=0.25, bargroupgap=0.05)
    fig.update_xaxes(range=[0, 110], ticksuffix="%")
    fig.update_yaxes(autorange="reversed", type="category")
    return fig


# ---------------------------------------------------------------------------
# One-line explanations + drawing helpers
# ---------------------------------------------------------------------------
_REPORT = threading.local()          # list that collects graphs / tables for the PDF report


def _tidy_legend(fig) -> None:
    """Legend under the graph (never over the title or lines); hidden when there is only one series."""
    try:
        traces = fig.to_dict().get("data", [])
        n_leg = sum(1 for t in traces if t.get("showlegend") is not False and t.get("name"))
        if n_leg < 2:
            fig.update_layout(showlegend=False, margin=dict(l=8, r=8, t=20, b=60))
            return
        fig.update_layout(showlegend=True, margin=dict(l=8, r=8, t=20, b=150 if n_leg > 3 else 125))
        try:
            fig.update_layout(legend=dict(orientation="h", yref="container", y=0.0, yanchor="bottom",
                                          xanchor="center", x=0.5, title_text="", font=dict(size=12)))
        except Exception:                      # older plotly without yref="container"
            fig.update_layout(legend=dict(orientation="h", yanchor="top", y=-0.3, xanchor="center", x=0.5,
                                          title_text=""))
    except Exception:                          # noqa: BLE001 - never break a graph for styling
        pass


def _show(fig, key: str, summary: str, x_title: str = "", y_title: str = "", y2_title: str = "") -> None:
    if x_title:
        fig.update_xaxes(title_text=x_title, title_standoff=12, automargin=True)
    if y_title:
        fig.update_yaxes(title_text=y_title, title_standoff=8, automargin=True)
    if y2_title:
        fig.update_layout(yaxis2=dict(title=dict(text=y2_title, font=dict(size=11, color=MUTED))))
    _tidy_legend(fig)
    st.plotly_chart(fig, width="stretch", config=_chart_config(), key=key)
    if summary:
        st.markdown(f"<div class='nd-short'>💡 <b>In short:</b> {summary}</div>", unsafe_allow_html=True)
    sink = getattr(_REPORT, "items", None)
    if sink is not None:
        sink.append(("fig", fig, summary))


def _q(title: str) -> None:
    st.markdown(f"##### {title}")


def _s_trend(trend) -> str:
    pts = [(_ym_label(r["year"], r["month"]), r["ndvi"]) for r in trend if r.get("ndvi") is not None]
    wet = [r["ndwi"] for r in trend if r.get("ndwi") is not None]
    if not pts:
        return "No NDVI readings in this selection."
    hi, lo = max(pts, key=lambda p: p[1]), min(pts, key=lambda p: p[1])
    txt = f"Crops were greenest in {hi[0]} (NDVI {hi[1]:.2f}) and least green in {lo[0]} ({lo[1]:.2f})."
    if wet:
        txt += f" Average moisture (NDWI) was {sum(wet) / len(wet):.2f}."
    return txt


def _s_rain(trend) -> str:
    rain = [(_ym_label(r["year"], r["month"]), r["rain"]) for r in trend if r.get("rain") is not None]
    if not rain:
        return "No rainfall readings in this selection."
    wet = max(rain, key=lambda p: p[1])
    return f"Total rainfall in the selected period was {sum(v for _, v in rain):,.0f} mm; the wettest month was {wet[0]} ({wet[1]:,.0f} mm)."


def _s_compare(yearly) -> str:
    pts = [(r["year"], r["ndvi"]) for r in yearly if r.get("ndvi") is not None]
    if len(pts) < 2:
        return "Only one year is selected, so there is nothing to compare."
    (y0, v0), (y1, v1) = pts[0], pts[-1]
    word = "went up" if v1 > v0 else "went down" if v1 < v0 else "stayed the same"
    best = max(pts, key=lambda p: p[1])
    return f"Average crop greenness (NDVI) {word}, from {v0:.2f} in {y0} to {v1:.2f} in {y1}; the greenest year was {best[0]}."


def _s_mix(cats) -> str:
    def pct(k, w="good"):
        c = cats.get(k) or {}
        t = sum(c.get(x, 0) for x in ("good", "moderate", "poor"))
        return 100 * c.get(w, 0) / t if t else None
    g, p = pct("ndvi"), pct("ndvi", "poor")
    if g is None:
        return "No readings in this selection."
    return f"{g:.0f}% of greenness (NDVI) readings are Good and {p:.0f}% are Poor; for moisture (NDWI), {pct('ndwi') or 0:.0f}% are Good."


def _s_rank(level: str, rank) -> str:
    vals = [r for r in rank if r.get("avg") is not None]
    if not vals:
        return ""
    top, bot = max(vals, key=lambda r: r["avg"]), min(vals, key=lambda r: r["avg"])
    return f"Greenest {level}: {top.get('label', top['name'])} (NDVI {top['avg']:.2f}); least green: {bot.get('label', bot['name'])} ({bot['avg']:.2f})."


# ---------------------------------------------------------------------------
# The section
# ---------------------------------------------------------------------------
def render_ndvi_analysis(collect: Optional[list] = None) -> None:
    """collect: optional list; every graph / table drawn is appended to it for the PDF report."""
    _REPORT.items = collect
    st.markdown(_CSS, unsafe_allow_html=True)
    st.markdown(
        "<div class='nd-note'>Satellite readings of crop greenness, moisture and rain for every revenue circle. "
        "Pick a place, years and months. Every graph has a one-line summary under it.</div>",
        unsafe_allow_html=True,
    )
    with st.expander("ℹ️ What do NDVI, NDWI, MAI and VCI mean?"):
        st.markdown(
            "- **NDVI** - how green the crops are (0 to 1, higher is better; 0.5+ is good).\n"
            "- **NDWI** - how much moisture the plants hold (0.6+ is good).\n"
            "- **MAI** - how well rainfall met the crop's water need (%).\n"
            "- **VCI** - how this month's greenness compares with the best and worst seen before (%, 50+ is good)."
        )

    if not _table_ready():
        st.info(
            "The NDVI table was not found in the database (or it is empty). "
            "Run `python import_ndvi.py` once, then reload this page."
        )
        return

    options = _options()
    if not options["locations"]:
        st.info("The NDVI table has no location data yet.")
        return

    f = _render_filters(options)
    data = _analysis(f["division"], f["district"], f["taluka"], f["circle"],
                     tuple(f["years"]) if f["years"] else None,
                     tuple(f["months"]) if f["months"] else None)

    meta, trend = data["meta"], data["trend"]
    if not meta["rows"] or not trend:
        st.info("No NDVI readings for this selection. Try other years, months or a wider area.")
        return

    first, last = trend[0], trend[-1]
    st.markdown(
        f"<div class='nd-meta'>{meta['rows']:,} readings from {meta['circles']:,} "
        f"circle{'s' if meta['circles'] != 1 else ''} &middot; "
        f"{_ym_label(first['year'], first['month'])} to {_ym_label(last['year'], last['month'])}</div>",
        unsafe_allow_html=True,
    )

    _q("1. How green and moist were the crops, month by month?")
    _show(_fig_trend(trend), "nd_trend", _s_trend(trend), "Month", "Index value (0 to 1)")
    st.caption("0.4 and above is moderate; 0.5 (NDVI) or 0.6 (NDWI) and above is good.")

    _q("2. How much rain did it get, and was it enough?")
    _show(_fig_rain(trend), "nd_rain", _s_rain(trend), "Month", "Rainfall (mm)", "MAI / VCI (%)")

    _q("3. How do the years compare?")
    _show(_fig_compare(data["yearly"]), "nd_compare", _s_compare(data["yearly"]), "Year", "Average value (0 to 100 scale)")

    _q("4. How healthy are the readings overall?")
    _show(_fig_mix(data["cats"]), "nd_mix", _s_mix(data["cats"]), "Share of readings (%)", "")

    level, rank = data["rank"]
    plural = "circles" if level == "circle" else "talukas"
    _q(f"5. Which {plural} are the greenest and the least green?")
    if rank:
        fig = _fig_rank(level, rank)
        _show(fig, "nd_rank", _s_rank(level, rank), "Average NDVI (0 to 1)", level.title())
        st.caption(f"Top and bottom by average NDVI ({len(rank)} {plural}). Green = good, orange = moderate, red = poor.")
    else:
        st.info("No NDVI values to rank in this selection.")

    rows = [{"Year": r["year"],
             "Greenness NDVI": None if r["ndvi"] is None else round(r["ndvi"], 3),
             "Moisture NDWI": None if r["ndwi"] is None else round(r["ndwi"], 3),
             "MAI %": None if r["mai"] is None else round(r["mai"], 1),
             "VCI %": None if r["vci"] is None else round(r["vci"], 1)} for r in data["yearly"]]
    if rows:
        import pandas as pd
        df = pd.DataFrame(rows)
        with st.expander("📋 Year-wise numbers"):
            st.dataframe(df, width="stretch", hide_index=True)
        sink = getattr(_REPORT, "items", None)
        if sink is not None:
            sink.append(("table", df, "Year-wise averages"))

    st.markdown(
        "<div class='nd-foot'>Averages are taken over every reading in the selection; blank and NA values "
        "are skipped. Rainfall is the total. Categories - NDVI: poor &lt; 0.40, moderate 0.40-0.50, good &ge; 0.50; "
        "NDWI: poor &lt; 0.40, moderate 0.40-0.60, good &ge; 0.60; VCI: poor &lt; 35, moderate 35-50, good &ge; 50.</div>",
        unsafe_allow_html=True,
    )