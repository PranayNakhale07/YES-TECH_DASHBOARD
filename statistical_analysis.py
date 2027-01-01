"""
YES-TECH | Statistical Analysis page (Page 5)

This file holds the whole Statistical Analysis page that used to sit inside
test1.py: the crop-pattern data loaders (database / data.csv), the PDF report
builder, the four crop-pattern graphs and page_five() itself, followed by the
Indices Analysis section (ndvi_analysis.py).

test1.py keeps a small page_five() that calls bind() and then this module's
page_five(), so the page behaves exactly as before.
"""

import html
import io
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

import db

# Helpers that stay in test1.py because other pages use them too. bind()
# receives them from test1.py every time the page is drawn.
#   (go = the page-navigation function of test1.py, not plotly's `go`.)
_SHARED_NAMES = (
    "CROP_PATTERN_KHARIF_CROPS",
    "CROP_PATTERN_RABI_CROPS",
    "CROP_SHORT_NAMES",
    "_crop_pattern_attach_dev",
    "_crop_pattern_overall",
    "_ensure_reportlab",
    "_pdf_logo_reader",
    "brand_logo_html",
    "footer",
    "get_crop_area",
    "go",
    "load_location_tree_from_db",
    "logout",
    "md",
    "top_strip_html",
    "years_for_season",
)


# These names are filled in by bind() every time the page is drawn. They are declared
# here only so the editor (Pylance) knows they exist and does not mark them as undefined.
CROP_PATTERN_KHARIF_CROPS: Any = None
CROP_PATTERN_RABI_CROPS: Any = None
CROP_SHORT_NAMES: Any = None
_crop_pattern_attach_dev: Any = None
_crop_pattern_overall: Any = None
_ensure_reportlab: Any = None
_pdf_logo_reader: Any = None
brand_logo_html: Any = None
footer: Any = None
get_crop_area: Any = None
go: Any = None
load_location_tree_from_db: Any = None
logout: Any = None
md: Any = None
top_strip_html: Any = None
years_for_season: Any = None


def bind(namespace: dict) -> None:
    """Receive the shared helpers from test1.py (pass globals())."""
    missing = [n for n in _SHARED_NAMES if n not in namespace]
    if missing:
        raise RuntimeError("test1.py does not provide: " + ", ".join(missing))
    globals().update({n: namespace[n] for n in _SHARED_NAMES})


# Slightly shorter version of the blue "dash-hero" box, used by the
# Statistical Analysis box and by the NDVI Analysis box below the graphs.
_STAT_HERO_CSS = """
<style>
.dash-hero.stat-hero { padding: 16px 28px; }
.dash-hero.stat-hero .dash-title { font-size: 1.55rem; margin: 0 0 3px; }
.dash-hero.stat-hero .dash-sub { line-height: 1.45; }
@media (max-width: 700px) {
    .dash-hero.stat-hero { padding: 13px 16px; }
    .dash-hero.stat-hero .dash-title { font-size: 1.3rem; }
}
</style>
"""


# ============================================================
# PAGE 5 — STATISTICAL ANALYSIS (live crop-pattern maps)
# ------------------------------------------------------------
# Opened from the "Statistical Analysis" button on Page 3. Same
# YES-TECH theme (top strip, brand header, footer) as the rest of
# the app. The Division / District / Tehsil / Circle filters here
# share session state with Page 3, so a location picked on either
# page stays selected on both. The maps themselves (all 4 tabs)
# are built from data.csv (get_crop_pattern_payload) - no direct database access.
# ============================================================


# ============================================================
# STATIC CROP-PATTERN DATA  (Statistical Analysis page / Page 5)
# ------------------------------------------------------------
# Built-in copy of the dataset used by crop_patterns_dashboard.py
# (2019-2025, Kharif + Rabi). Page 5 normally reads data.csv (see
# get_crop_pattern_payload below); this dictionary is only the fallback
# when data.csv is missing / unreadable. Nothing here touches the database.
# ============================================================
CROP_PATTERN_STATIC_PAYLOAD = {
    "pairs": [
        {
            "pair_id": "2019",
            "kharif": {
                "total": 12473212.2,
                "year_label": "2019",
                "crops": [
                    {"Crop": "Paddy", "Display": "Paddy", "Area": 1634978.8, "Pct": 13.11, "Dev": None},
                    {"Crop": "Cotton _ Tur", "Display": "Cotton+Tur", "Area": 4418475.7, "Pct": 35.42, "Dev": None},
                    {"Crop": "Soybean _ Tur", "Display": "Soybean+Tur", "Area": 973874.9, "Pct": 7.81, "Dev": None},
                    {"Crop": "Soybean _ Short Duration Pulses", "Display": "Soybean+SDP", "Area": 3658564.0, "Pct": 29.33, "Dev": None},
                    {"Crop": "Maize _ Bajra _ Jowar", "Display": "Maize+Bajra+Jowar", "Area": 0.0, "Pct": 0.0, "Dev": None},
                    {"Crop": "Other Kharif Crops", "Display": "Other Kharif", "Area": 2345334.9, "Pct": 18.8, "Dev": None}
                ]
            },
            "rabi": {
                "total": 5781852.3,
                "year_label": "2019-20",
                "crops": [
                    {"Crop": "Rabi Jowar", "Display": "Rabi Jowar", "Area": 1930586.7, "Pct": 33.39, "Dev": None},
                    {"Crop": "Wheat", "Display": "Wheat", "Area": 1103802.4, "Pct": 19.09, "Dev": None},
                    {"Crop": "Gram", "Display": "Gram", "Area": 1962005.0, "Pct": 33.93, "Dev": None},
                    {"Crop": "Other Rabi Crops", "Display": "Other Rabi", "Area": 785458.1, "Pct": 13.58, "Dev": None}
                ]
            }
        },
        {
            "pair_id": "2020",
            "kharif": {
                "total": 13010567.5,
                "year_label": "2020",
                "crops": [
                    {"Crop": "Paddy", "Display": "Paddy", "Area": 1613328.8, "Pct": 12.4, "Dev": -0.71},
                    {"Crop": "Cotton _ Tur", "Display": "Cotton+Tur", "Area": 5158432.6, "Pct": 39.65, "Dev": 4.23},
                    {"Crop": "Soybean _ Tur", "Display": "Soybean+Tur", "Area": 748136.9, "Pct": 5.75, "Dev": -2.06},
                    {"Crop": "Soybean _ Short Duration Pulses", "Display": "Soybean+SDP", "Area": 4335839.8, "Pct": 33.33, "Dev": 4.0},
                    {"Crop": "Maize _ Bajra _ Jowar", "Display": "Maize+Bajra+Jowar", "Area": 827696.9, "Pct": 6.36, "Dev": 6.36},
                    {"Crop": "Other Kharif Crops", "Display": "Other Kharif", "Area": 1349250.2, "Pct": 10.37, "Dev": -8.43}
                ]
            },
            "rabi": {
                "total": 4978285.7,
                "year_label": "2020-21",
                "crops": [
                    {"Crop": "Rabi Jowar", "Display": "Rabi Jowar", "Area": 1362226.4, "Pct": 27.36, "Dev": -6.03},
                    {"Crop": "Wheat", "Display": "Wheat", "Area": 960341.8, "Pct": 19.29, "Dev": 0.2},
                    {"Crop": "Gram", "Display": "Gram", "Area": 2065539.6, "Pct": 41.49, "Dev": 7.56},
                    {"Crop": "Other Rabi Crops", "Display": "Other Rabi", "Area": 590177.9, "Pct": 11.86, "Dev": -1.72}
                ]
            }
        },
        {
            "pair_id": "2021",
            "kharif": {
                "total": 13090017.2,
                "year_label": "2021",
                "crops": [
                    {"Crop": "Paddy", "Display": "Paddy", "Area": 1559171.9, "Pct": 11.91, "Dev": -0.49},
                    {"Crop": "Cotton _ Tur", "Display": "Cotton+Tur", "Area": 4916056.0, "Pct": 37.56, "Dev": -2.09},
                    {"Crop": "Soybean _ Tur", "Display": "Soybean+Tur", "Area": 857329.3, "Pct": 6.55, "Dev": 0.8},
                    {"Crop": "Soybean _ Short Duration Pulses", "Display": "Soybean+SDP", "Area": 4387970.8, "Pct": 33.52, "Dev": 0.19},
                    {"Crop": "Maize _ Bajra _ Jowar", "Display": "Maize+Bajra+Jowar", "Area": 1480777.9, "Pct": 11.31, "Dev": 4.95},
                    {"Crop": "Other Kharif Crops", "Display": "Other Kharif", "Area": 628155.6, "Pct": 4.8, "Dev": -5.57}
                ]
            },
            "rabi": {
                "total": 5904816.2,
                "year_label": "2021-22",
                "crops": [
                    {"Crop": "Rabi Jowar", "Display": "Rabi Jowar", "Area": 1425838.5, "Pct": 24.15, "Dev": -3.21},
                    {"Crop": "Wheat", "Display": "Wheat", "Area": 1134598.3, "Pct": 19.21, "Dev": -0.08},
                    {"Crop": "Gram", "Display": "Gram", "Area": 2752246.9, "Pct": 46.61, "Dev": 5.12},
                    {"Crop": "Other Rabi Crops", "Display": "Other Rabi", "Area": 592132.5, "Pct": 10.03, "Dev": -1.83}
                ]
            }
        },
        {
            "pair_id": "2022",
            "kharif": {
                "total": 13153812.5,
                "year_label": "2022",
                "crops": [
                    {"Crop": "Paddy", "Display": "Paddy", "Area": 1571697.2, "Pct": 11.95, "Dev": 0.04},
                    {"Crop": "Cotton _ Tur", "Display": "Cotton+Tur", "Area": 5100965.5, "Pct": 38.78, "Dev": 1.22},
                    {"Crop": "Soybean _ Tur", "Display": "Soybean+Tur", "Area": 363485.5, "Pct": 2.76, "Dev": -3.79},
                    {"Crop": "Soybean _ Short Duration Pulses", "Display": "Soybean+SDP", "Area": 5065763.1, "Pct": 38.51, "Dev": 4.99},
                    {"Crop": "Maize _ Bajra _ Jowar", "Display": "Maize+Bajra+Jowar", "Area": 1419960.2, "Pct": 10.8, "Dev": -0.51},
                    {"Crop": "Other Kharif Crops", "Display": "Other Kharif", "Area": 345908.8, "Pct": 2.63, "Dev": -2.17}
                ]
            },
            "rabi": {
                "total": 5633457.9,
                "year_label": "2022-23",
                "crops": [
                    {"Crop": "Rabi Jowar", "Display": "Rabi Jowar", "Area": 1247921.5, "Pct": 22.15, "Dev": -2.0},
                    {"Crop": "Wheat", "Display": "Wheat", "Area": 1077442.3, "Pct": 19.13, "Dev": -0.08},
                    {"Crop": "Gram", "Display": "Gram", "Area": 2713897.3, "Pct": 48.17, "Dev": 1.56},
                    {"Crop": "Other Rabi Crops", "Display": "Other Rabi", "Area": 594196.7, "Pct": 10.55, "Dev": 0.52}
                ]
            }
        },
        {
            "pair_id": "2023",
            "kharif": {
                "total": 13476329.1,
                "year_label": "2023",
                "crops": [
                    {"Crop": "Paddy", "Display": "Paddy", "Area": 1650697.5, "Pct": 12.25, "Dev": 0.3},
                    {"Crop": "Cotton _ Tur", "Display": "Cotton+Tur", "Area": 5246719.8, "Pct": 38.93, "Dev": 0.15},
                    {"Crop": "Soybean _ Tur", "Display": "Soybean+Tur", "Area": 404535.6, "Pct": 3.0, "Dev": 0.24},
                    {"Crop": "Soybean _ Short Duration Pulses", "Display": "Soybean+SDP", "Area": 5153094.3, "Pct": 38.24, "Dev": -0.27},
                    {"Crop": "Maize _ Bajra _ Jowar", "Display": "Maize+Bajra+Jowar", "Area": 1349646.0, "Pct": 10.01, "Dev": -0.79},
                    {"Crop": "Other Kharif Crops", "Display": "Other Kharif", "Area": 297931.1, "Pct": 2.21, "Dev": -0.42}
                ]
            },
            "rabi": {
                "total": 5435832.0,
                "year_label": "2023-24",
                "crops": [
                    {"Crop": "Rabi Jowar", "Display": "Rabi Jowar", "Area": 1495687.9, "Pct": 27.52, "Dev": 5.37},
                    {"Crop": "Wheat", "Display": "Wheat", "Area": 989969.0, "Pct": 18.21, "Dev": -0.92},
                    {"Crop": "Gram", "Display": "Gram", "Area": 2502842.6, "Pct": 46.04, "Dev": -2.13},
                    {"Crop": "Other Rabi Crops", "Display": "Other Rabi", "Area": 508502.5, "Pct": 9.35, "Dev": -1.2}
                ]
            }
        },
        {
            "pair_id": "2024",
            "kharif": {
                "total": 14700713.7,
                "year_label": "2024",
                "crops": [
                    {"Crop": "Paddy", "Display": "Paddy", "Area": 1611587.3, "Pct": 10.96, "Dev": -1.29},
                    {"Crop": "Cotton _ Tur", "Display": "Cotton+Tur", "Area": 5205709.4, "Pct": 35.41, "Dev": -3.52},
                    {"Crop": "Soybean _ Tur", "Display": "Soybean+Tur", "Area": 816509.1, "Pct": 5.55, "Dev": 2.55},
                    {"Crop": "Soybean _ Short Duration Pulses", "Display": "Soybean+SDP", "Area": 5191144.7, "Pct": 35.31, "Dev": -2.93},
                    {"Crop": "Maize _ Bajra _ Jowar", "Display": "Maize+Bajra+Jowar", "Area": 1614368.0, "Pct": 10.98, "Dev": 0.97},
                    {"Crop": "Other Kharif Crops", "Display": "Other Kharif", "Area": 261395.1, "Pct": 1.78, "Dev": -0.43}
                ]
            },
            "rabi": None
        },
        {
            "pair_id": "2025",
            "kharif": {
                "total": 13898962.9,
                "year_label": "2025",
                "crops": [
                    {"Crop": "Paddy", "Display": "Paddy", "Area": 1572736.3, "Pct": 11.32, "Dev": 0.36},
                    {"Crop": "Cotton _ Tur", "Display": "Cotton+Tur", "Area": 4783826.0, "Pct": 34.42, "Dev": -0.99},
                    {"Crop": "Soybean _ Tur", "Display": "Soybean+Tur", "Area": 874121.3, "Pct": 6.29, "Dev": 0.74},
                    {"Crop": "Soybean _ Short Duration Pulses", "Display": "Soybean+SDP", "Area": 4723433.5, "Pct": 33.98, "Dev": -1.33},
                    {"Crop": "Maize _ Bajra _ Jowar", "Display": "Maize+Bajra+Jowar", "Area": 1713500.4, "Pct": 12.33, "Dev": 1.35},
                    {"Crop": "Other Kharif Crops", "Display": "Other Kharif", "Area": 231345.4, "Pct": 1.66, "Dev": -0.12}
                ]
            },
            "rabi": {
                "total": 5830935.1,
                "year_label": "2025-26",
                "crops": [
                    {"Crop": "Rabi Jowar", "Display": "Rabi Jowar", "Area": 1253094.3, "Pct": 21.49, "Dev": -6.03},
                    {"Crop": "Wheat", "Display": "Wheat", "Area": 1326906.6, "Pct": 22.76, "Dev": 4.55},
                    {"Crop": "Gram", "Display": "Gram", "Area": 2644978.2, "Pct": 45.36, "Dev": -0.68},
                    {"Crop": "Other Rabi Crops", "Display": "Other Rabi", "Area": 605956.6, "Pct": 10.39, "Dev": 1.04}
                ]
            }
        }
    ],
    "overall": {
        "Kharif": {
            "Paddy": {
                "net": -1.79, "max_up_year": "2025", "max_up": 0.36, "max_down_year": "2024", "max_down": -1.29,
                "trend": [
                    {"Year": "2019", "Area": 1634978.8, "Pct": 13.11, "Dev": None},
                    {"Year": "2020", "Area": 1613328.8, "Pct": 12.4, "Dev": -0.71},
                    {"Year": "2021", "Area": 1559171.9, "Pct": 11.91, "Dev": -0.49},
                    {"Year": "2022", "Area": 1571697.2, "Pct": 11.95, "Dev": 0.04},
                    {"Year": "2023", "Area": 1650697.5, "Pct": 12.25, "Dev": 0.3},
                    {"Year": "2024", "Area": 1611587.3, "Pct": 10.96, "Dev": -1.29},
                    {"Year": "2025", "Area": 1572736.3, "Pct": 11.32, "Dev": 0.36}
                ]
            },
            "Cotton _ Tur": {
                "net": -1.0, "max_up_year": "2020", "max_up": 4.23, "max_down_year": "2024", "max_down": -3.52,
                "trend": [
                    {"Year": "2019", "Area": 4418475.7, "Pct": 35.42, "Dev": None},
                    {"Year": "2020", "Area": 5158432.6, "Pct": 39.65, "Dev": 4.23},
                    {"Year": "2021", "Area": 4916056.0, "Pct": 37.56, "Dev": -2.09},
                    {"Year": "2022", "Area": 5100965.5, "Pct": 38.78, "Dev": 1.22},
                    {"Year": "2023", "Area": 5246719.8, "Pct": 38.93, "Dev": 0.15},
                    {"Year": "2024", "Area": 5205709.4, "Pct": 35.41, "Dev": -3.52},
                    {"Year": "2025", "Area": 4783826.0, "Pct": 34.42, "Dev": -0.99}
                ]
            },
            "Soybean _ Tur": {
                "net": -1.52, "max_up_year": "2024", "max_up": 2.55, "max_down_year": "2022", "max_down": -3.79,
                "trend": [
                    {"Year": "2019", "Area": 973874.9, "Pct": 7.81, "Dev": None},
                    {"Year": "2020", "Area": 748136.9, "Pct": 5.75, "Dev": -2.06},
                    {"Year": "2021", "Area": 857329.3, "Pct": 6.55, "Dev": 0.8},
                    {"Year": "2022", "Area": 363485.5, "Pct": 2.76, "Dev": -3.79},
                    {"Year": "2023", "Area": 404535.6, "Pct": 3.0, "Dev": 0.24},
                    {"Year": "2024", "Area": 816509.1, "Pct": 5.55, "Dev": 2.55},
                    {"Year": "2025", "Area": 874121.3, "Pct": 6.29, "Dev": 0.74}
                ]
            },
            "Soybean _ Short Duration Pulses": {
                "net": 4.65, "max_up_year": "2022", "max_up": 4.99, "max_down_year": "2024", "max_down": -2.93,
                "trend": [
                    {"Year": "2019", "Area": 3658564.0, "Pct": 29.33, "Dev": None},
                    {"Year": "2020", "Area": 4335839.8, "Pct": 33.33, "Dev": 4.0},
                    {"Year": "2021", "Area": 4387970.8, "Pct": 33.52, "Dev": 0.19},
                    {"Year": "2022", "Area": 5065763.1, "Pct": 38.51, "Dev": 4.99},
                    {"Year": "2023", "Area": 5153094.3, "Pct": 38.24, "Dev": -0.27},
                    {"Year": "2024", "Area": 5191144.7, "Pct": 35.31, "Dev": -2.93},
                    {"Year": "2025", "Area": 4723433.5, "Pct": 33.98, "Dev": -1.33}
                ]
            },
            "Maize _ Bajra _ Jowar": {
                "net": 12.33, "max_up_year": "2020", "max_up": 6.36, "max_down_year": "2023", "max_down": -0.79,
                "trend": [
                    {"Year": "2019", "Area": 0.0, "Pct": 0.0, "Dev": None},
                    {"Year": "2020", "Area": 827696.9, "Pct": 6.36, "Dev": 6.36},
                    {"Year": "2021", "Area": 1480777.9, "Pct": 11.31, "Dev": 4.95},
                    {"Year": "2022", "Area": 1419960.2, "Pct": 10.8, "Dev": -0.51},
                    {"Year": "2023", "Area": 1349646.0, "Pct": 10.01, "Dev": -0.79},
                    {"Year": "2024", "Area": 1614368.0, "Pct": 10.98, "Dev": 0.97},
                    {"Year": "2025", "Area": 1713500.4, "Pct": 12.33, "Dev": 1.35}
                ]
            },
            "Other Kharif Crops": {
                "net": -17.14, "max_up_year": "2025", "max_up": -0.12, "max_down_year": "2020", "max_down": -8.43,
                "trend": [
                    {"Year": "2019", "Area": 2345334.9, "Pct": 18.8, "Dev": None},
                    {"Year": "2020", "Area": 1349250.2, "Pct": 10.37, "Dev": -8.43},
                    {"Year": "2021", "Area": 628155.6, "Pct": 4.8, "Dev": -5.57},
                    {"Year": "2022", "Area": 345908.8, "Pct": 2.63, "Dev": -2.17},
                    {"Year": "2023", "Area": 297931.1, "Pct": 2.21, "Dev": -0.42},
                    {"Year": "2024", "Area": 261395.1, "Pct": 1.78, "Dev": -0.43},
                    {"Year": "2025", "Area": 231345.4, "Pct": 1.66, "Dev": -0.12}
                ]
            }
        },
        "Rabi": {
            "Rabi Jowar": {
                "net": -11.9, "max_up_year": "2023-24", "max_up": 5.37, "max_down_year": "2020-21", "max_down": -6.03,
                "trend": [
                    {"Year": "2019-20", "Area": 1930586.7, "Pct": 33.39, "Dev": None},
                    {"Year": "2020-21", "Area": 1362226.4, "Pct": 27.36, "Dev": -6.03},
                    {"Year": "2021-22", "Area": 1425838.5, "Pct": 24.15, "Dev": -3.21},
                    {"Year": "2022-23", "Area": 1247921.5, "Pct": 22.15, "Dev": -2.0},
                    {"Year": "2023-24", "Area": 1495687.9, "Pct": 27.52, "Dev": 5.37},
                    {"Year": "2025-26", "Area": 1253094.3, "Pct": 21.49, "Dev": -6.03}
                ]
            },
            "Wheat": {
                "net": 3.67, "max_up_year": "2025-26", "max_up": 4.55, "max_down_year": "2023-24", "max_down": -0.92,
                "trend": [
                    {"Year": "2019-20", "Area": 1103802.4, "Pct": 19.09, "Dev": None},
                    {"Year": "2020-21", "Area": 960341.8, "Pct": 19.29, "Dev": 0.2},
                    {"Year": "2021-22", "Area": 1134598.3, "Pct": 19.21, "Dev": -0.08},
                    {"Year": "2022-23", "Area": 1077442.3, "Pct": 19.13, "Dev": -0.08},
                    {"Year": "2023-24", "Area": 989969.0, "Pct": 18.21, "Dev": -0.92},
                    {"Year": "2025-26", "Area": 1326906.6, "Pct": 22.76, "Dev": 4.55}
                ]
            },
            "Gram": {
                "net": 11.43, "max_up_year": "2020-21", "max_up": 7.56, "max_down_year": "2023-24", "max_down": -2.13,
                "trend": [
                    {"Year": "2019-20", "Area": 1962005.0, "Pct": 33.93, "Dev": None},
                    {"Year": "2020-21", "Area": 2065539.6, "Pct": 41.49, "Dev": 7.56},
                    {"Year": "2021-22", "Area": 2752246.9, "Pct": 46.61, "Dev": 5.12},
                    {"Year": "2022-23", "Area": 2713897.3, "Pct": 48.17, "Dev": 1.56},
                    {"Year": "2023-24", "Area": 2502842.6, "Pct": 46.04, "Dev": -2.13},
                    {"Year": "2025-26", "Area": 2644978.2, "Pct": 45.36, "Dev": -0.68}
                ]
            },
            "Other Rabi Crops": {
                "net": -3.19, "max_up_year": "2025-26", "max_up": 1.04, "max_down_year": "2021-22", "max_down": -1.83,
                "trend": [
                    {"Year": "2019-20", "Area": 785458.1, "Pct": 13.58, "Dev": None},
                    {"Year": "2020-21", "Area": 590177.9, "Pct": 11.86, "Dev": -1.72},
                    {"Year": "2021-22", "Area": 592132.5, "Pct": 10.03, "Dev": -1.83},
                    {"Year": "2022-23", "Area": 594196.7, "Pct": 10.55, "Dev": 0.52},
                    {"Year": "2023-24", "Area": 508502.5, "Pct": 9.35, "Dev": -1.2},
                    {"Year": "2025-26", "Area": 605956.6, "Pct": 10.39, "Dev": 1.04}
                ]
            }
        }
    },
    "short_names": {
        "Paddy": "Paddy",
        "Cotton _ Tur": "Cotton+Tur",
        "Soybean _ Tur": "Soybean+Tur",
        "Soybean _ Short Duration Pulses": "Soybean+SDP",
        "Maize _ Bajra _ Jowar": "Maize+Bajra+Jowar",
        "Other Kharif Crops": "Other Kharif",
        "Rabi Jowar": "Rabi Jowar",
        "Wheat": "Wheat",
        "Gram": "Gram",
        "Other Rabi Crops": "Other Rabi"
    },
    "all_crops": {
        "Kharif": [
            {"id": "Paddy", "name": "Paddy"},
            {"id": "Cotton _ Tur", "name": "Cotton+Tur"},
            {"id": "Soybean _ Tur", "name": "Soybean+Tur"},
            {"id": "Soybean _ Short Duration Pulses", "name": "Soybean+SDP"},
            {"id": "Maize _ Bajra _ Jowar", "name": "Maize+Bajra+Jowar"},
            {"id": "Other Kharif Crops", "name": "Other Kharif"}
        ],
        "Rabi": [
            {"id": "Rabi Jowar", "name": "Rabi Jowar"},
            {"id": "Wheat", "name": "Wheat"},
            {"id": "Gram", "name": "Gram"},
            {"id": "Other Rabi Crops", "name": "Other Rabi"}
        ]
    }
}


# ============================================================
# CROP-PATTERN DATA LOADER  (data.csv -> Statistical Analysis graphs)
# ------------------------------------------------------------
# Only the Page 5 graphs use this. It reads data.csv directly with
# pandas (no database), adds up every row of the CSV per Season /
# Year, and builds the same payload structure the graphs expect
# (pairs / overall / short_names / all_crops). Column names are matched
# ignoring case, spaces and symbols, so "Cotton + Tur", "Cotton _ Tur"
# and "cotton_tur" are all found. If data.csv is missing or cannot be
# understood, the page shows a warning and falls back to the built-in
# CROP_PATTERN_STATIC_PAYLOAD above.
# ============================================================

CROP_PATTERN_CSV_NAME = "data.csv"

# Column of data.csv used as the 100 % base of the "% share" figures.
# The first one found is used; if none exists the sum of the crops is used.
CROP_PATTERN_KHARIF_TOTAL_CANDIDATES = [
    "Total Kharif Crops (Without Sugarcane)",
    "Total Kharif Crops",
]
CROP_PATTERN_RABI_TOTAL_CANDIDATES = ["Total Rabi Crops"]


def _cp_norm(name) -> str:
    """Lower-case letters+digits only, so column names compare loosely."""
    return re.sub(r"[^a-z0-9]", "", str(name).lower())


def _cp_find_col(colmap: dict, name: str, suffixes=("", "ha", "area", "hectare", "areaha", "areahectare")):
    base = _cp_norm(name)
    for suf in suffixes:
        if base + suf in colmap:
            return colmap[base + suf]
    return None


def _cp_num(series):
    """Text / numbers -> float (commas removed, blanks -> NaN)."""
    return pd.to_numeric(series.astype(str).str.replace(",", "", regex=False).str.strip(), errors="coerce")


@st.cache_data(show_spinner=False)
def _load_crop_pattern_payload_from_csv(csv_path: str, mtime: float):
    """Build the crop-pattern payload from data.csv (state-wide totals per
    Season / Year). `mtime` only exists so the cache refreshes when the
    file changes. Raises ValueError with a readable message if data.csv
    does not have the expected columns."""
    df = None
    for enc in ("utf-8-sig", "latin-1"):
        try:
            df = pd.read_csv(csv_path, encoding=enc, low_memory=False)
            break
        except UnicodeDecodeError:
            continue
    if df is None or df.empty:
        raise ValueError(f"{CROP_PATTERN_CSV_NAME} is empty or unreadable")

    colmap = {_cp_norm(c): c for c in df.columns}
    shown_cols = ", ".join(str(c) for c in list(df.columns)[:40])

    season_col = next((colmap[k] for k in ("season", "seasonname", "cropseason") if k in colmap), None)
    year_col = next((colmap[k] for k in ("year", "cropyear", "yr", "seasonyear", "financialyear") if k in colmap), None)
    if season_col is None or year_col is None:
        raise ValueError(f"could not find the Season / Year column. Columns found: {shown_cols}")

    all_crops_list = CROP_PATTERN_KHARIF_CROPS + CROP_PATTERN_RABI_CROPS
    crop_cols, missing = {}, []
    for crop in all_crops_list:
        col = _cp_find_col(colmap, crop)
        if col is None:
            missing.append(crop)
        else:
            crop_cols[crop] = col
    if missing:
        raise ValueError(f"crop column(s) not found: {', '.join(missing)}. Columns found: {shown_cols}")

    season_txt = df[season_col].astype(str).str.strip().str.lower()
    work = pd.DataFrame({
        "y": pd.to_numeric(df[year_col].astype(str).str.extract(r"(\d{4})")[0], errors="coerce"),
        "kharif": season_txt.str.contains("kharif"),
        "rabi": season_txt.str.contains("rabi"),
    })
    for crop, col in crop_cols.items():
        work[crop] = _cp_num(df[col]).fillna(0.0)

    def _total_col(cands):
        for name in cands:
            col = _cp_find_col(colmap, name, ("",))
            if col is not None:
                return col
        return None

    k_tot_col = _total_col(CROP_PATTERN_KHARIF_TOTAL_CANDIDATES)
    r_tot_col = _total_col(CROP_PATTERN_RABI_TOTAL_CANDIDATES)
    work["_tot_kharif"] = _cp_num(df[k_tot_col]).fillna(0.0) if k_tot_col else 0.0
    work["_tot_rabi"] = _cp_num(df[r_tot_col]).fillna(0.0) if r_tot_col else 0.0

    def _blocks(flag, crop_list, tot_key, label_fn):
        out = {}
        sub = work[work[flag] & work["y"].notna()]
        if sub.empty:
            return out
        sums = sub.groupby("y")[crop_list + [tot_key]].sum()
        for y, row in sums.iterrows():
            total = float(row[tot_key]) if float(row[tot_key]) > 0 else float(sum(row[c] for c in crop_list))
            if total <= 0:
                continue
            crops = [
                {
                    "Crop": c,
                    "Display": CROP_SHORT_NAMES.get(c, c),
                    "Area": round(float(row[c]), 1),
                    "Pct": round(float(row[c]) / total * 100, 2),
                }
                for c in crop_list
            ]
            out[int(y)] = {"total": round(total, 1), "year_label": label_fn(int(y)), "crops": crops}
        return out

    k_blocks = _blocks("kharif", CROP_PATTERN_KHARIF_CROPS, "_tot_kharif", lambda y: str(y))
    r_blocks = _blocks("rabi", CROP_PATTERN_RABI_CROPS, "_tot_rabi", lambda y: f"{y}-{str(y + 1)[-2:]}")
    if not k_blocks and not r_blocks:
        raise ValueError("no Kharif / Rabi rows with crop-area values were found")

    pairs = [
        {"pair_id": str(y), "kharif": k_blocks.get(y), "rabi": r_blocks.get(y)}
        for y in sorted(set(k_blocks) | set(r_blocks))
    ]
    kharif_list = [p["kharif"] for p in pairs]
    rabi_list = [p["rabi"] for p in pairs]
    _crop_pattern_attach_dev(kharif_list)
    _crop_pattern_attach_dev(rabi_list)

    payload = {
        "pairs": pairs,
        "overall": {
            "Kharif": _crop_pattern_overall(kharif_list, CROP_PATTERN_KHARIF_CROPS),
            "Rabi": _crop_pattern_overall(rabi_list, CROP_PATTERN_RABI_CROPS),
        },
        "short_names": CROP_SHORT_NAMES,
        "all_crops": {
            "Kharif": [{"id": c, "name": CROP_SHORT_NAMES.get(c, c)} for c in CROP_PATTERN_KHARIF_CROPS],
            "Rabi": [{"id": c, "name": CROP_SHORT_NAMES.get(c, c)} for c in CROP_PATTERN_RABI_CROPS],
        },
    }
    return {
        "payload": payload,
        "rows": int(len(df)),
        "kharif_base": str(k_tot_col) if k_tot_col else "sum of the 6 Kharif crops",
        "rabi_base": str(r_tot_col) if r_tot_col else "sum of the 4 Rabi crops",
    }


def _crop_pattern_db_stamp() -> float:
    """A number that changes when the database content changes, so the
    cached graphs refresh automatically after the data is rebuilt."""
    try:
        return float(db.get_data_stamp())
    except Exception:  # noqa: BLE001
        return 0.0


@st.cache_data(show_spinner=False)
def _load_crop_pattern_payload_from_db(stamp: float):
    """Build the Page 5 graph payload from the database - the SAME source and
    the SAME function (get_crop_area) the record book / map use - for the
    whole state: every Division's all-district total is added together,
    per Season / Year / crop. `stamp` only refreshes the cache when the
    database file changes.

    The 'Total ...' column of a Division is never allowed to be smaller
    than the sum of that Division's individual crops: if the database total
    is 0 / empty while crops (e.g. Paddy) have data, the sum is used."""
    tree = load_location_tree_from_db()
    divisions = list(tree.keys())
    if not divisions:
        raise ValueError("the database has no divisions")

    def _area(dv, season, year, crop):
        try:
            area, _lvl = get_crop_area(dv, None, None, None, year, season, crop)
        except Exception:  # noqa: BLE001
            return None
        return float(area) if area is not None else None

    def _blocks(season, crop_list, total_name, label_fn):
        out = {}
        for y in years_for_season(season):
            sums = {c: 0.0 for c in crop_list}
            total = 0.0
            found = False
            for dv in divisions:
                per = {}
                for c in crop_list:
                    v = _area(dv, season, y, c)
                    if v is not None:
                        found = True
                        per[c] = v
                        sums[c] += v
                db_total = _area(dv, season, y, total_name)
                if db_total is not None:
                    found = True
                total += max(db_total or 0.0, sum(per.values()))
            if not found:
                continue
            if total <= 0:
                total = float(sum(sums.values()))
            if total <= 0:
                continue
            crops = [
                {
                    "Crop": c,
                    "Display": CROP_SHORT_NAMES.get(c, c),
                    "Area": round(sums[c], 1),
                    "Pct": round(sums[c] / total * 100, 2),
                }
                for c in crop_list
            ]
            out[int(str(y)[:4])] = {"total": round(total, 1), "year_label": label_fn(y), "crops": crops}
        return out

    k_blocks = _blocks("Kharif", CROP_PATTERN_KHARIF_CROPS, "Total Kharif Crops", lambda y: str(y))
    r_blocks = _blocks("Rabi", CROP_PATTERN_RABI_CROPS, "Total Rabi Crops", lambda y: str(y))
    if not k_blocks and not r_blocks:
        raise ValueError("the database returned no Kharif / Rabi crop-area values")

    pairs = [
        {"pair_id": str(y), "kharif": k_blocks.get(y), "rabi": r_blocks.get(y)}
        for y in sorted(set(k_blocks) | set(r_blocks))
    ]
    kharif_list = [p["kharif"] for p in pairs]
    rabi_list = [p["rabi"] for p in pairs]
    _crop_pattern_attach_dev(kharif_list)
    _crop_pattern_attach_dev(rabi_list)
    payload = {
        "pairs": pairs,
        "overall": {
            "Kharif": _crop_pattern_overall(kharif_list, CROP_PATTERN_KHARIF_CROPS),
            "Rabi": _crop_pattern_overall(rabi_list, CROP_PATTERN_RABI_CROPS),
        },
        "short_names": CROP_SHORT_NAMES,
        "all_crops": {
            "Kharif": [{"id": c, "name": CROP_SHORT_NAMES.get(c, c)} for c in CROP_PATTERN_KHARIF_CROPS],
            "Rabi": [{"id": c, "name": CROP_SHORT_NAMES.get(c, c)} for c in CROP_PATTERN_RABI_CROPS],
        },
    }
    return {
        "payload": payload,
        "divisions": len(divisions),
        "kharif_base": "Total Kharif Crops",
        "rabi_base": "Total Rabi Crops",
    }


def get_crop_pattern_payload():
    """Returns (payload, note, error). The graphs read the database - exactly
    the data the record book shows (all Divisions added together). Only if
    the database cannot be used do they fall back to data.csv, and then to the
    built-in numbers (a warning is shown in that case)."""
    db_err = ""
    try:
        with st.spinner("Collecting state totals from the database (first time only)..."):
            res = _load_crop_pattern_payload_from_db(_crop_pattern_db_stamp())
        note = (
            f"Data source: the database (same data as the record book; {res['divisions']} divisions added together) | "
            f"Kharif % base: {res['kharif_base']} | Rabi % base: {res['rabi_base']}"
        )
        return res["payload"], note, ""
    except Exception as exc:  # noqa: BLE001
        db_err = str(exc)
    payload, note, err = _get_crop_pattern_payload_from_csv()
    if err:
        err = f"the database: {db_err}; {err}"
    else:
        note = f"{note} | (the database could not be used: {db_err})"
    return payload, note, err


def _get_crop_pattern_payload_from_csv():
    """Returns (payload, note, error). Uses data.csv (next to app.py);
    on any problem returns the built-in payload plus an error message."""
    path = None
    for base in (Path(__file__).resolve().parent, Path.cwd()):
        cand = base / CROP_PATTERN_CSV_NAME
        if cand.is_file():
            path = cand
            break
    if path is None:
        return CROP_PATTERN_STATIC_PAYLOAD, "", f"{CROP_PATTERN_CSV_NAME} was not found next to app.py"
    try:
        res = _load_crop_pattern_payload_from_csv(str(path), path.stat().st_mtime)
    except Exception as exc:  # noqa: BLE001 - shown to the user on the page
        return CROP_PATTERN_STATIC_PAYLOAD, "", str(exc)
    note = (
        f"Data source: {path.name} ({res['rows']:,} rows) | "
        f"Kharif % base: {res['kharif_base']} | Rabi % base: {res['rabi_base']}"
    )
    return res["payload"], note, ""


# ============================================================
# STATISTICAL ANALYSIS - PDF DOWNLOAD (one button per pattern / tab)
# ------------------------------------------------------------
# Every one of the 4 patterns on Page 5 gets a "Download PDF" button.
# The PDF contains exactly what is on screen for that pattern (same
# Plotly figures, same tables, same dropdown selection). Charts are
# redrawn from the Plotly figure data with matplotlib (no Chrome /
# kaleido needed), the PDF itself is built with reportlab.
# ============================================================

# Overall Deviation tab: average of these years vs the compare year
CROP_PATTERN_AVG_START = 2019
CROP_PATTERN_AVG_END = 2024
CROP_PATTERN_AVG_COMPARE = 2025


def _ensure_matplotlib() -> bool:
    """True when 'matplotlib' can be imported (one automatic install is
    tried into the running Python if it is missing)."""
    import importlib
    import subprocess

    try:
        import matplotlib  # noqa: F401
        return True
    except ImportError:
        pass
    if st.session_state.get("_matplotlib_install_tried", False):
        return False
    st.session_state["_matplotlib_install_tried"] = True
    try:
        subprocess.run(
            [sys.executable, "-m", "pip", "install", "matplotlib"],
            check=True, capture_output=True, timeout=300,
        )
        importlib.invalidate_caches()
        import matplotlib  # noqa: F401
        return True
    except Exception:
        return False


def _cp_clean_text(s) -> str:
    """Plotly text (with <b>, <br> tags) -> Matplotlib-safe plain text."""
    s = str(s).replace("<br>", "\n")
    # The rice-ear symbol is decorative in chart hover titles, not a crop name.
    # Remove it from PDF text so it does not create labels such as "Rice Kharif".
    s = s.replace("🌾", "")
    return re.sub(r"<[^>]+>", "", s)


def _cp_fig_to_png(fig, width_in: float = 7.2, dpi: int = 200) -> bytes:
    """Redraw a Plotly bar / donut figure with matplotlib and return PNG
    bytes. Supports exactly what this page uses: horizontal / vertical
    (grouped or overlaid) bars, an optional second y-axis, value labels,
    average line, red/green zones, annotations and donut charts."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Patch
    from matplotlib.ticker import FuncFormatter

    d = fig.to_dict()
    data = d.get("data", [])
    layout = d.get("layout", {}) or {}
    NAVY, MUTED, INK, GRID, PANEL = "#0B1930", "#667180", "#17202D", "#ECE6D8", "#FCFAF4"

    def lst(v):
        return list(v) if v is not None else []

    def col_at(c, i, default):
        if isinstance(c, (list, tuple)):
            return c[i] if i < len(c) and c[i] else default
        return c or default

    def ttl(axis):
        t = (axis or {}).get("title")
        if isinstance(t, dict):
            t = t.get("text")
        return _cp_clean_text(t) if t else ""

    def layout_title():
        t = layout.get("title")
        if isinstance(t, dict):
            t = t.get("text")
        return _cp_clean_text(t) if t else ""

    h_px = layout.get("height") or 460
    buf = io.BytesIO()

    # ------------------------------------------------ donut
    pies = [t for t in data if t.get("type") == "pie"]
    if pies:
        t = pies[0]
        vals = [float(v) for v in lst(t.get("values"))]
        labels = [str(x) for x in lst(t.get("labels"))]
        cols = lst((t.get("marker") or {}).get("colors"))
        pull = lst(t.get("pull")) or [0] * len(vals)
        texts = lst(t.get("text"))
        tcols = (t.get("textfont") or {}).get("color")
        fig_m, ax = plt.subplots(figsize=(width_in, width_in * 1.02))
        wedges, _ = ax.pie(
            vals, colors=cols[:len(vals)] or None, startangle=90, counterclock=False,
            explode=[p * 0.8 for p in pull],
            wedgeprops=dict(width=0.42, edgecolor="white", linewidth=2),
        )
        import math as _m
        for i, w in enumerate(wedges):
            if i < len(texts) and texts[i]:
                ang = _m.radians((w.theta1 + w.theta2) / 2.0)
                r = 0.79
                ax.text(r * _m.cos(ang), r * _m.sin(ang), _cp_clean_text(texts[i]),
                        ha="center", va="center", fontsize=8, fontweight="bold",
                        color=col_at(tcols, i, "#FFFFFF"))
        for a in layout.get("annotations", []) or []:
            if a.get("xref") == "paper" and a.get("yref") == "paper":
                ax.text(0, 0, _cp_clean_text(a.get("text", "")), ha="center", va="center",
                        fontsize=11, fontweight="bold", color=NAVY)
        ax.legend(wedges, labels, loc="upper center", bbox_to_anchor=(0.5, 0.02),
                  ncol=2, frameon=False, fontsize=7.5)
        ax.set_aspect("equal")
        fig_m.savefig(buf, format="png", dpi=dpi, bbox_inches="tight", pad_inches=0.12,
                      facecolor="white")
        plt.close(fig_m)
        return buf.getvalue()

    # ------------------------------------------------ bars
    bars = [t for t in data if t.get("type") == "bar"]
    if not bars:
        return _sa_generic_png(d, width_in, dpi)
    horizontal = bars[0].get("orientation") == "h"
    cat_key, val_key = ("y", "x") if horizontal else ("x", "y")

    cats = []
    for t in bars:
        for c in lst(t.get(cat_key)):
            if c is not None and c not in cats:
                cats.append(c)
    real = [t for t in bars if any(v is not None for v in lst(t.get(val_key)))]
    n_group = len(real) if layout.get("barmode") == "group" else 1
    n_group = max(1, n_group)

    height_in = max(2.8, h_px / 110.0)
    fig_m, ax = plt.subplots(figsize=(width_in, height_in))
    ax2 = ax.twinx() if (not horizontal and any(t.get("yaxis") == "y2" for t in real)) else None
    slot_w = 0.8 / n_group
    bar_w = slot_w * 0.92 if n_group > 1 else 0.7

    gi = 0
    # Track cumulative segment heights for stacked charts. Plotly stores each
    # trace's segment value independently; PDF labels must use the cumulative
    # center of each segment, not the raw value as its y-coordinate.
    is_stacked = layout.get("barmode") in ("stack", "relative")
    stack_pos = {c: 0.0 for c in cats}
    stack_neg = {c: 0.0 for c in cats}
    for t in bars:
        if t not in real:
            continue
        marker = t.get("marker") or {}
        mcol, lcol = marker.get("color"), (marker.get("line") or {}).get("color")
        cs, vs = lst(t.get(cat_key)), lst(t.get(val_key))
        texts = lst(t.get("text"))
        tf = t.get("textfont") or {}
        tcol, tsize = tf.get("color"), (tf.get("size") or 10) * 0.66
        offs = (gi - (n_group - 1) / 2.0) * slot_w if n_group > 1 else 0.0
        gi += 1
        target = ax2 if (ax2 is not None and t.get("yaxis") == "y2") else ax
        for i, (c, v) in enumerate(zip(cs, vs)):
            if v is None or c not in cats:
                continue
            pos = cats.index(c) + offs
            fc = col_at(mcol, i, "#999999")
            ec = col_at(lcol, i, fc)
            if horizontal:
                if is_stacked:
                    base = stack_neg[c] if v < 0 else stack_pos[c]
                    if v < 0:
                        stack_neg[c] += v
                    else:
                        stack_pos[c] += v
                    target.barh(pos, v, left=base, height=bar_w, color=fc,
                                edgecolor=ec, linewidth=0.8, zorder=3)
                    label_x = base + v / 2.0
                else:
                    target.barh(pos, v, height=bar_w, color=fc, edgecolor=ec,
                                linewidth=0.8, zorder=3)
                    label_x = v
            else:
                if is_stacked:
                    base = stack_neg[c] if v < 0 else stack_pos[c]
                    if v < 0:
                        stack_neg[c] += v
                    else:
                        stack_pos[c] += v
                    target.bar(pos, v, bottom=base, width=bar_w, color=fc,
                               edgecolor=ec, linewidth=0.8, zorder=3)
                    label_y = base + v / 2.0
                else:
                    target.bar(pos, v, width=bar_w, color=fc, edgecolor=ec,
                               linewidth=0.8, zorder=3)
                    label_y = v
            if i < len(texts) and texts[i]:
                txt = _cp_clean_text(texts[i])
                # Use the true segment midpoint and a contrasting label colour.
                # Dark segments get white text; light segments get dark text.
                if is_stacked:
                    try:
                        _rgb = tuple(int(fc.lstrip("#")[k:k + 2], 16) for k in (0, 2, 4))
                        _lum = 0.299 * _rgb[0] + 0.587 * _rgb[1] + 0.114 * _rgb[2]
                        color = "#FFFFFF" if _lum < 145 else INK
                    except Exception:
                        color = INK
                else:
                    color = col_at(tcol, i, INK)
                if horizontal:
                    neg = v < 0
                    target.annotate(txt, (label_x, pos), ha="center" if is_stacked else ("right" if neg else "left"),
                                    va="center", fontsize=min(tsize, 7.5) if is_stacked else tsize,
                                    color=color, fontweight="bold" if is_stacked else "normal",
                                    zorder=5)
                else:
                    target.annotate(txt, (pos, label_y), ha="center", va="center" if is_stacked else "bottom",
                                    xytext=(0, 0 if is_stacked else 2),
                                    textcoords="offset points", fontsize=min(tsize, 7.5) if is_stacked else tsize,
                                    color=color, fontweight="bold" if is_stacked else "normal",
                                    zorder=5)

    # axes
    xa, ya = layout.get("xaxis", {}) or {}, layout.get("yaxis", {}) or {}
    ya2 = layout.get("yaxis2", {}) or {}
    tick_fs = 7.5
    if horizontal:
        ax.set_yticks(range(len(cats)))
        ax.set_yticklabels([str(c) for c in cats], fontsize=tick_fs + 0.5)
        if ya.get("autorange") == "reversed":
            ax.set_ylim(len(cats) - 0.5, -0.5)
        else:
            ax.set_ylim(-0.5, len(cats) - 0.5)
        if xa.get("range"):
            ax.set_xlim(*xa["range"])
        ax.set_xlabel(ttl(xa), fontsize=8, color=MUTED)
        ax.set_ylabel(ttl(ya), fontsize=8, color=MUTED)
        ax.grid(axis="x", color=GRID, linewidth=0.8, zorder=0)
        if xa.get("zeroline"):
            ax.axvline(0, color=NAVY, linewidth=1.3, zorder=4)
    else:
        ax.set_xticks(range(len(cats)))
        ax.set_xticklabels([str(c) for c in cats], fontsize=tick_fs)
        ax.set_xlim(-0.6, len(cats) - 0.4)
        if ya.get("range"):
            ax.set_ylim(*ya["range"])
        if ya.get("tickformat"):
            ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _p: f"{v:,.0f}"))
        ax.set_xlabel(ttl(xa), fontsize=8, color=MUTED)
        ax.set_ylabel(ttl(ya), fontsize=8, color=MUTED)
        ax.grid(axis="y", color=GRID, linewidth=0.8, zorder=0)
        if ax2 is not None:
            if ya2.get("range"):
                ax2.set_ylim(*ya2["range"])
            ax2.set_ylabel(ttl(ya2), fontsize=8, color=MUTED)
            ax2.tick_params(labelsize=tick_fs)
            ax2.spines["top"].set_visible(False)
    ax.tick_params(labelsize=tick_fs)
    ax.set_axisbelow(True)
    ax.set_facecolor(PANEL)
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    for sp in ("left", "bottom"):
        ax.spines[sp].set_color("#DED7C8")

    # shapes (average line / red-green zones)
    for s in layout.get("shapes", []) or []:
        if s.get("type") == "line" and s.get("y0") == s.get("y1"):
            ax.axhline(s["y0"], color=(s.get("line") or {}).get("color", NAVY),
                       linewidth=1.2, linestyle=":", zorder=2)
        elif s.get("type") == "rect" and s.get("x0") is not None and s.get("x1") is not None:
            ax.axvspan(s["x0"], s["x1"], color=s.get("fillcolor", "#999999"),
                       alpha=s.get("opacity", 0.1), linewidth=0, zorder=0)

    # annotations
    avg_label = None
    for a in layout.get("annotations", []) or []:
        txt = _cp_clean_text(a.get("text", ""))
        f = a.get("font") or {}
        fs, fc = (f.get("size") or 10) * 0.75, f.get("color") or NAVY
        xref, yref = str(a.get("xref", "")), str(a.get("yref", ""))
        if xref == "paper" and yref == "paper":
            ax.text(a.get("x", 0), a.get("y", 1) + 0.11, txt, transform=ax.transAxes,   # +0.11: same row as the title
                    ha=a.get("xanchor", "left") if a.get("xanchor") in ("left", "right") else "center",
                    va=a.get("yanchor", "bottom") if a.get("yanchor") in ("top", "bottom") else "center",
                    fontsize=fs, color=fc, fontweight="bold")
        elif "domain" in xref:
            # average-line label: shown in the legend (so it never covers bar labels)
            avg_label = txt

    # legend (named traces only) + title
    handles = []
    for t in bars:
        if t.get("name") and t.get("showlegend") is not False:
            m = t.get("marker") or {}
            c = m.get("color")
            c = c[0] if isinstance(c, (list, tuple)) and c else c
            lc = (m.get("line") or {}).get("color")
            lc = lc[0] if isinstance(lc, (list, tuple)) and lc else lc
            handles.append(Patch(facecolor=c or "#999999", edgecolor=lc or c or "#999999",
                                 label=_cp_clean_text(t["name"])))
    if avg_label:
        from matplotlib.lines import Line2D
        handles.append(Line2D([0], [0], color=NAVY, linewidth=1.4, linestyle=":", label=avg_label))
    if handles:
        ax.legend(handles=handles, loc="lower left", bbox_to_anchor=(0, 1.0), ncol=4,
                  frameon=False, fontsize=8, borderaxespad=0.2)
    title = layout_title()
    if title:
        ax.set_title(title, loc="left", fontsize=11, fontweight="bold", color=NAVY,
                     pad=30 if handles else 10)

    fig_m.savefig(buf, format="png", dpi=dpi, bbox_inches="tight", pad_inches=0.12,
                  facecolor="white")
    plt.close(fig_m)
    return buf.getvalue()


def _cp_build_pdf(title: str, subtitle: str, items: list) -> bytes:
    """Build the PDF for one pattern.

    items = list of tuples:
      ("section", text)                      small gold heading
      ("note", text)                         grey info line
      ("fig", plotly_figure, caption)        full-width chart
      ("figrow", [(fig, caption), ...])      charts side by side
      ("table", dataframe, caption)          table (+/- values coloured)
    """
    from xml.sax.saxutils import escape as esc

    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.utils import ImageReader
    from reportlab.platypus import (
        HRFlowable, Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
    )

    hx = colors.HexColor
    NAVY, GOLD, GOLD2 = hx("#0B1930"), hx("#DDA83A"), hx("#B98220")
    INK, MUTED, LINE = hx("#17202D"), hx("#667180"), hx("#E4DCC8")
    UP, DOWN = "#2E8B5E", "#C8472F"
    PW, PH = A4
    MX = 36
    W = PW - 2 * MX
    logo = _pdf_logo_reader()

    def ps(name, **kw):
        base = dict(fontName="Helvetica", fontSize=9, leading=12, textColor=INK)
        base.update(kw)
        return ParagraphStyle(name, **base)

    st_kick = ps("kick", fontName="Helvetica-Bold", fontSize=8, leading=10, textColor=GOLD2)
    st_h1 = ps("h1", fontName="Helvetica-Bold", fontSize=17, leading=21, textColor=NAVY)
    st_sub = ps("sub", fontSize=9, leading=13, textColor=MUTED)
    st_sec = ps("sec", fontName="Helvetica-Bold", fontSize=11, leading=14, textColor=NAVY, spaceBefore=6, spaceAfter=4, keepWithNext=1)
    st_cap = ps("cap", fontName="Helvetica-Bold", fontSize=9, leading=12, textColor=NAVY, spaceAfter=3)
    st_note = ps("note", fontSize=8, leading=11, textColor=MUTED)
    st_head = ps("head", fontName="Helvetica-Bold", fontSize=7.5, leading=9.5, textColor=colors.white)
    st_cell = ps("cell", fontSize=7.5, leading=9.5)

    def page_deco(c, doc):
        c.saveState()
        c.setFillColor(NAVY)
        c.rect(0, PH - 40, PW, 40, stroke=0, fill=1)
        c.setFillColor(GOLD)
        c.rect(0, PH - 42, PW, 2, stroke=0, fill=1)
        tx = MX
        if logo is not None:
            try:
                c.setFillColor(colors.white)
                c.roundRect(MX, PH - 34, 28, 28, 5, stroke=0, fill=1)
                c.drawImage(logo, MX + 2, PH - 32, 24, 24, preserveAspectRatio=True,
                            anchor="c", mask="auto")
                tx = MX + 36
            except Exception:
                tx = MX
        c.setFillColor(colors.white)
        c.setFont("Helvetica-Bold", 9)
        c.drawString(tx, PH - 24, "YES-TECH  -  Statistical Analysis")
        c.setFillColor(GOLD)
        c.setFont("Helvetica", 8)
        c.drawRightString(PW - MX, PH - 24, title[:70])
        c.setStrokeColor(LINE)
        c.setLineWidth(0.8)
        c.line(MX, 34, PW - MX, 34)
        c.setFont("Helvetica", 7.5)
        c.setFillColor(MUTED)
        c.drawString(MX, 22, "YES-TECH  -  Maharashtra Remote Sensing Application Centre")
        c.drawRightString(PW - MX, 22, f"Page {doc.page}")
        c.restoreState()

    def png_image(fig, width_pt):
        try:
            png = _cp_fig_to_png(fig, width_in=width_pt / 72.0)
            iw, ih = ImageReader(io.BytesIO(png)).getSize()
            return Image(io.BytesIO(png), width=width_pt, height=width_pt * ih / iw)
        except Exception:  # noqa: BLE001 - keep the rest of the report
            return Paragraph("(this graph could not be drawn in the PDF - see the screen)", st_note)

    def make_table(df):
        cols = [str(c) for c in df.columns]
        dev_cols = {i for i, c in enumerate(cols)
                    if "Dev" in c or "Change" in c or c in ("Net", "Max+", "Max-")}
        rows = [[Paragraph(esc(c), st_head) for c in cols]]
        for rec in df.itertuples(index=False):
            line = []
            for i, v in enumerate(rec):
                txt = "" if v is None else str(v)
                if i in dev_cols and txt.strip().startswith(("+", "-")):
                    colr = UP if txt.strip().startswith("+") else DOWN
                    line.append(Paragraph(f'<font color="{colr}"><b>{esc(txt)}</b></font>', st_cell))
                else:
                    line.append(Paragraph(esc(txt), st_cell))
            rows.append(line)
        lens = []
        for i, c in enumerate(cols):
            longest = max([len(c) * 0.8] + [len(str(x)) for x in df.iloc[:, i].tolist()] or [6])
            lens.append(min(max(longest, 9), 34))
        tot = float(sum(lens))
        widths = [W * l / tot for l in lens]
        tb = Table(rows, colWidths=widths, repeatRows=1)
        style = [
            ("BACKGROUND", (0, 0), (-1, 0), NAVY),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("GRID", (0, 0), (-1, -1), 0.4, LINE),
            ("TOPPADDING", (0, 0), (-1, -1), 3),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ("LEFTPADDING", (0, 0), (-1, -1), 4),
            ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ]
        for r in range(1, len(rows)):
            if r % 2 == 0:
                style.append(("BACKGROUND", (0, r), (-1, r), hx("#FBF8EE")))
        tb.setStyle(TableStyle(style))
        return tb

    story = [
        Paragraph("STATISTICAL ANALYSIS", st_kick),
        Paragraph(esc(title), st_h1),
        HRFlowable(width=40, thickness=2, color=GOLD, spaceBefore=3, spaceAfter=6, hAlign="LEFT"),
    ]
    if subtitle:
        story.append(Paragraph(esc(subtitle), st_sub))
    story += [Paragraph("Generated on " + datetime.now().strftime("%d %b %Y, %H:%M"), st_note),
              Spacer(1, 8)]

    for it in items:
        kind = it[0]
        if kind == "section":
            story.append(Paragraph(esc(it[1]), st_sec))
        elif kind == "note":
            story += [Paragraph(esc(it[1]), st_note), Spacer(1, 4)]
        elif kind == "fig":
            block = []
            if len(it) > 2 and it[2]:
                block.append(Paragraph(esc(it[2]), st_cap))
            block.append(png_image(it[1], W))
            story += [KeepTogether(block), Spacer(1, 8)]
        elif kind == "figrow":
            cells, half = [], (W - 10) / 2.0
            for fg, cap in it[1]:
                cell = []
                if cap:
                    cell.append(Paragraph(esc(cap), st_cap))
                cell.append(png_image(fg, half))
                cells.append(cell)
            tb = Table([cells], colWidths=[half + 5] * len(cells))
            tb.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"),
                                    ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                    ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
            story += [KeepTogether([tb]), Spacer(1, 8)]
        elif kind == "table":
            df = it[1]
            if df is None or len(df) == 0:
                continue
            story.append(Spacer(1, 2))
            if len(it) > 2 and it[2]:
                story.append(Paragraph(esc(it[2]), st_cap))
            story += [make_table(df), Spacer(1, 10)]

    out = io.BytesIO()
    doc = SimpleDocTemplate(out, pagesize=A4, leftMargin=MX, rightMargin=MX,
                            topMargin=58, bottomMargin=46, title=title,
                            author="YES-TECH")
    doc.build(story, onFirstPage=page_deco, onLaterPages=page_deco)
    return out.getvalue()


def _cp_pdf_download_ui(key: str, file_stem: str, title: str, subtitle: str, items: list):
    """Download-PDF control for one pattern. The PDF is only built when the
    button is clicked (so the page stays fast), then a Save button appears."""
    state_key = f"cp_pdf_{key}"
    file_stem = re.sub(r"[^A-Za-z0-9]+", "_", str(file_stem)).strip("_") or key
    sig = f"{title}|{subtitle}|{len(items)}"
    _sp, c_prep, c_save = st.columns([2.4, 1.1, 1.1], vertical_alignment="center")
    with c_prep:
        clicked = st.button("📄 Download PDF", key=f"{state_key}_prep", width="stretch",
                            help="Create a PDF of this pattern (current selection)")
    if clicked:
        if not (_ensure_reportlab() and _ensure_matplotlib()):
            st.error("PDF needs the 'reportlab' and 'matplotlib' packages - "
                     "run: pip install reportlab matplotlib")
        else:
            try:
                with st.spinner("Preparing PDF..."):
                    st.session_state[state_key] = {
                        "sig": sig, "data": _cp_build_pdf(title, subtitle, items),
                    }
            except Exception as exc:  # noqa: BLE001 - shown to the user
                st.session_state.pop(state_key, None)
                st.error(f"Could not create the PDF: {exc}")
    ready = st.session_state.get(state_key)
    if ready and ready.get("sig") == sig:
        with c_save:
            st.download_button(
                "⬇️ Save PDF", data=ready["data"],
                file_name=f"YES-TECH_{file_stem}_{datetime.now().strftime('%Y%m%d')}.pdf",
                mime="application/pdf", key=f"{state_key}_save", width="stretch",
            )


# ============================================================
# NATIVE CROP-PATTERN GRAPHS (ported from crop_patterns_dashboard_updated.py)
# ------------------------------------------------------------
# Same 4 tabs / same Plotly figures / same tables as that file, driven
# by the live payload from compute_crop_pattern_payload() instead of a
# static dict, and recoloured from green to the YES-TECH navy/gold/blue
# theme. Used by page_five() below (Statistical Analysis button).
# ============================================================

def render_crop_pattern_native(payload, location_label):
    """Renders the crop-pattern maps natively (st.tabs + Plotly Figures),
    ported 1:1 from crop_patterns_dashboard_updated.py, with the payload
    supplied live (compute_crop_pattern_payload) instead of a static dict,
    and every colour recoloured from green to the YES-TECH navy/gold/blue
    theme used across the rest of this app.
    """
    # NOTE: the module-level name `go` is re-defined further up as the
    # page-navigation function (def go(page)), which hides plotly's `go`.
    # Import plotly's graph_objects locally so `go.Figure / go.Bar / go.Pie`
    # below always refer to plotly (this local name also covers the nested
    # helper functions inside this function).
    import plotly.graph_objects as go

    st.markdown("""
<style>
    .main-header {
        background: linear-gradient(135deg, #0B1930, #244A78);
        color: white;
        padding: 18px 24px;
        border-radius: 14px;
        margin-bottom: 14px;
        box-shadow: 0 4px 14px rgba(11,25,48,.2);
    }
    .main-header h1 {
        font-size: 1.5rem;
        margin: 0;
        font-weight: 700;
        color: #fff;
    }
    .main-header p {
        opacity: 0.92;
        font-size: 0.9rem;
        margin: 4px 0 0 0;
        color: #F3D48B;
    }
    @media (max-width: 900px) {
        .main-header { padding: 16px 18px; }
        .main-header h1 { font-size: 1.25rem; line-height: 1.3; }
        .main-header p { font-size: 0.82rem; }
    }
    @media (max-width: 600px) {
        .main-header { padding: 14px 14px; border-radius: 10px; }
        .main-header h1 { font-size: 1.08rem; }
        .main-header p { font-size: 0.76rem; line-height: 1.35; }
    }

    .card {
        background: #FCFAF4;
        border-radius: 12px;
        box-shadow: 0 2px 10px rgba(11,25,48,0.08);
        padding: 16px;
        margin-bottom: 16px;
        border: 1px solid #DED7C8;
    }
    .card-header {
        background: linear-gradient(135deg, #F5F1E7, #FCFAF4);
        padding: 11px 16px;
        font-weight: 700;
        border-radius: 8px 8px 0 0;
        border-bottom: 2px solid #DDA83A;
        margin: -16px -16px 12px -16px;
        color: #0B1930;
    }
    .card-header.orange {
        background: linear-gradient(135deg, #EAF2F6, #FCFAF4);
        border-bottom-color: #3E789A;
        color: #3E789A;
    }

    /* Mapbox style info */
    .mapbox {
        background: linear-gradient(90deg, #0B1930, #132847);
        border: 1px solid #0B1930;
        border-radius: 8px;
        padding: 10px 14px;
        margin-bottom: 12px;
        font-size: 0.9rem;
        color: #F3D48B;
        box-shadow: 0 2px 8px rgba(11,25,48,.18);
    }
    .mapbox b { color: #fff; }

    /* location banner (matches the rest of the app's blue/gold theme) */
    .loc-banner-native {
        background: linear-gradient(135deg, #0B1930, #244A78);
        color: #F3D48B;
        padding: 12px 18px;
        border-radius: 14px;
        margin-bottom: 14px;
        font-size: .86rem;
        font-weight: 600;
        box-shadow: 0 4px 14px rgba(11,25,48,.2);
    }

    /* Badges */
    .badge-up {
        background: #E4EEE0;
        color: #4B6B4E;
        padding: 2px 8px;
        border-radius: 10px;
        font-size: 0.75rem;
        font-weight: 600;
    }
    .badge-down {
        background: #F4DAD3;
        color: #8A3122;
        padding: 2px 8px;
        border-radius: 10px;
        font-size: 0.75rem;
        font-weight: 600;
    }

    /* Positive / Negative */
    .dev-pos { color: #648A68; font-weight: 700; }
    .dev-neg { color: #B54232; font-weight: 700; }

    /* Increase / decrease visual language */
    .dev-pill-up, .dev-pill-down {
        display:inline-block; padding:4px 10px; border-radius:999px; font-weight:800;
        font-size:0.78rem; line-height:1.1; white-space:nowrap;
    }
    .dev-pill-up { background:#E4EEE0; color:#4B6B4E; border:1px solid #A9C2AE; }
    .dev-pill-down { background:#F4DAD3; color:#8A3122; border:1px solid #E3B6A8; }
    .dev-legend { display:flex; gap:8px; flex-wrap:wrap; margin:2px 0 10px; }

    /* Tabs styling: wide dark-blue pills, same shape as the "Back to Dashboard" button.
       Selectors use the ARIA roles (role="tablist" / role="tab"), which every Streamlit version has. */
    [role="tablist"] {
        display: flex !important;
        gap: 14px !important;
        background: transparent !important;
        padding: 8px 4px 12px !important;
        border: none !important;
        border-radius: 0 !important;
        box-shadow: none !important;
    }
    [role="tablist"] [role="tab"], [role="tablist"] button[role="tab"] {
        flex: 1 1 0 !important;
        min-width: max-content !important;
        justify-content: center !important;
        min-height: 46px !important;
        height: auto !important;
        padding: 10px 26px !important;
        border: 1px solid #0B1930 !important;
        border-radius: 999px !important;
        background: linear-gradient(135deg,#0B1930,#1B3A66) !important;
        color: #FFFFFF !important;
        box-shadow: 0 4px 10px rgba(11,25,48,0.22) !important;
        font-weight: 800 !important;
        font-size: 0.95rem !important;
        letter-spacing: 0.01em !important;
        transition: all .18s ease;
    }
    [role="tablist"] [role="tab"] *, [role="tablist"] [role="tab"] p { color: inherit !important; font-weight: 800 !important; }
    [role="tablist"] [role="tab"]::before, [role="tablist"] [role="tab"]::after { display: none !important; }
    /* cursor on a menu item: yellow */
    [role="tablist"] [role="tab"]:hover {
        background: linear-gradient(135deg,#EDC358,#DDA83A) !important;
        border-color: #B98220 !important;
        color: #0B1930 !important;
        transform: translateY(-2px);
        box-shadow: 0 8px 16px rgba(185,130,32,0.40) !important;
    }
    /* clicked / open menu item: yellow with a ring */
    [role="tablist"] [role="tab"][aria-selected="true"] {
        background: linear-gradient(135deg,#DDA83A,#C9922B) !important;
        border-color: #B98220 !important;
        color: #0B1930 !important;
        box-shadow: 0 0 0 3px rgba(221,168,58,0.38), 0 6px 14px rgba(11,25,48,0.22) !important;
    }
    [data-baseweb="tab-highlight"], [data-baseweb="tab-border"] { display: none !important; }

    /* Buttons */
    .stButton > button {
        background: linear-gradient(135deg,#DDA83A,#B98220);
        color: #0B1930;
        border: none;
        border-radius: 8px;
        font-weight: 700;
    }
    .stButton > button:hover {
        background: linear-gradient(135deg,#B98220,#8a6118);
        color: #0B1930;
    }

    /* Selectbox */
    .stSelectbox label {
        font-weight: 700;
        font-size: 0.88rem;
        color: #667180;
    }

    /* Footer */
    .footer {
        text-align: center;
        padding: 16px;
        color: #667180;
        font-size: 0.8rem;
        margin-top: 20px;
    }

    /* Plotly / chart polish */
    .js-plotly-plot, .plotly, .plot-container {
        width: 100% !important;
        max-width: 100% !important;
    }
    [data-testid="stPlotlyChart"] {
        width: 100% !important;
        overflow: hidden;
    }
    .chart-note {
        color: #667180;
        font-size: 0.82rem;
        margin: -4px 0 10px 0;
    }

    /* Responsive layout — desktop, tablet and Android/iPhone */
    @media (max-width: 900px) {
        .card { padding: 12px; border-radius: 10px; }
        .card-header { padding: 10px 12px; margin: -12px -12px 10px -12px; }
        .stTabs [data-baseweb="tab-list"] { overflow-x: auto; flex-wrap: nowrap; padding: 8px; }
        .stTabs [data-baseweb="tab"] { white-space: nowrap; padding: 7px 12px; font-size: 0.78rem; }
    }
    @media (max-width: 600px) {
        .card { margin-bottom: 12px; padding: 10px; }
        .card-header { font-size: 0.88rem; padding: 9px 10px; margin: -10px -10px 9px -10px; }
        .mapbox { font-size: 0.78rem; padding: 8px 10px; }
        .footer { font-size: 0.72rem; padding: 12px 8px; }
        [data-testid="stHorizontalBlock"] { gap: 0.6rem; }
        [data-testid="stPlotlyChart"] { min-width: 0 !important; }
    }
</style>
""", unsafe_allow_html=True)
    if location_label:
        st.markdown(f'<div class="loc-banner-native">{location_label}</div>', unsafe_allow_html=True)
    pairs = payload["pairs"]
    overall_data = payload["overall"]
    short_names = payload["short_names"]
    all_crops = payload["all_crops"]

    # ====================== HELPER FUNCTIONS ======================
    def nice(n):
        return short_names.get(n, n)

    def fmt(n):
        if n >= 100000:
            return f"{n/100000:.2f} lakh hectare"
        if n >= 1000:
            return f"{n/1000:.1f} thousand hectare"
        return f"{round(n)} hectare"

    def signed(v):
        if v is None:
            return "—"
        return f"{'+' if v >= 0 else ''}{v:.2f}"

    def deviation_style(df, deviation_cols=("YoY Dev (pp)",)):
        """Green/red visual treatment for every increase/decrease value."""
        def _style(row):
            out = [""] * len(row)
            cols = list(df.columns)
            for col in deviation_cols:
                if col not in cols:
                    continue
                idx = cols.index(col)
                value = str(row[col]).strip()
                if value.startswith("+"):
                    out[idx] = "color:#4B6B4E;background:#E4EEE0;font-weight:800;text-align:center;border-radius:8px;"
                elif value.startswith("-"):
                    out[idx] = "color:#8A3122;background:#F4DAD3;font-weight:800;text-align:center;border-radius:8px;"
                else:
                    out[idx] = "color:#667180;font-weight:700;text-align:center;"
            return out
        return (df.style.apply(_style, axis=1)
            .set_properties(**{"font-size":"13px","padding":"8px 10px","white-space":"nowrap"})
            .set_table_styles([{"selector":"th","props":[("background","linear-gradient(135deg,#0B1930,#244A78)"),("color","white"),("font-weight","800"),("padding","9px"),("text-align","center")]}]))

    def chart_config():
        """Consistent responsive Plotly controls for desktop and mobile."""
        return {
            "responsive": True,
            "displaylogo": False,
            "scrollZoom": False,
            "modeBarButtonsToRemove": [
                "lasso2d", "select2d", "autoScale2d"
            ],
            # the camera icon downloads a sharp (2x) PNG of the chart
            "toImageButtonOptions": {"format": "png", "filename": "yes-tech-crop-pattern", "scale": 2},
        }

    # ---------------- CHART STYLE KIT (colours + shared look) ----------------
    FONT = "Inter, Segoe UI, system-ui, sans-serif"
    TH = dict(
        navy="#0B1930", blue="#244A78", teal="#3E789A",
        gold="#DDA83A", gold_dk="#B98220", gold_lt="#F3D48B",
        up="#2E8B5E", down="#C8472F", down_dk="#8F2F1E",
        ink="#17202D", muted="#667180", grid="#ECE6D8", line="#DED7C8", panel="#FCFAF4",
    )
    SEASON_CLR = {
        "Kharif": dict(main=TH["gold"], dark=TH["gold_dk"], light=TH["gold_lt"]),
        "Rabi": dict(main=TH["teal"], dark=TH["blue"], light="#9CC3D8"),
    }
    KHARIF_PIE_COLORS = ["#0B1930", "#DDA83A", "#3E789A", "#6FA287", "#B98220", "#F3D48B"]
    RABI_PIE_COLORS = ["#244A78", "#DDA83A", "#3E789A", "#6FA287", "#9CC3D8"]

    def fmt_short(n):
        if n >= 100000:
            return f"{n/100000:.2f} lakh ha"
        if n >= 1000:
            return f"{n/1000:.1f}k ha"
        return f"{round(n)} ha"

    def mix_hex(c1, c2, t):
        a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
        b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
        return "#%02X%02X%02X" % tuple(round(x + (y - x) * t) for x, y in zip(a, b))

    def value_shades(vals, light, dark):
        """Bigger value -> deeper colour (light -> dark of the season colour)."""
        nums = [v for v in vals if v is not None]
        lo, hi = (min(nums), max(nums)) if nums else (0, 0)
        out = []
        for v in vals:
            if v is None:
                out.append(light)
            else:
                t = (v - lo) / (hi - lo) if hi > lo else 1.0
                out.append(mix_hex(light, dark, 0.3 + 0.7 * t))
        return out

    def text_on(bg):
        rr, gg, bb = (int(bg[i:i + 2], 16) for i in (1, 3, 5))
        return TH["ink"] if (0.299 * rr + 0.587 * gg + 0.114 * bb) > 150 else "#FFFFFF"

    def round_bars(fig):
        # rounded bar ends (needs a recent plotly; silently skipped on older ones)
        try:
            fig.update_traces(marker_cornerradius=6, selector=dict(type="bar"))
        except Exception:
            pass

    # ---- hover cards: dark navy card, gold title, muted labels, bold values ----
    HV_GOLD, HV_MUTED, HV_UP, HV_DOWN, HV_RULE = "#F3D48B", "#B8C4D8", "#8FE0A8", "#FF9F8F", "#5C6F8C"

    def hv_row(label, value, color=None):
        """One line of a hover card:  label (muted)  VALUE (bold)."""
        return ('<span style="color:' + (color or HV_MUTED) + '">' + label + '</span>'
                '  <b>' + value + '</b>')

    def hv_dim(text):
        return '<span style="color:' + HV_MUTED + '">' + text + '</span>'

    def hv(title, rows):
        """Hover card: gold bold title, a thin rule, then the rows."""
        return ('<span style="color:' + HV_GOLD + '"><b>' + title + '</b></span><br>'
                '<span style="color:' + HV_RULE + '">────────────────</span><br>'
                + "<br>".join(rows))

    def yoy_label(d):
        """Year-on-year change as text with a direction arrow, e.g. '▲ +1.25'."""
        arrow = "" if d is None else ("▲ " if d > 0 else "▼ " if d < 0 else "● ")
        return arrow + signed(d)

    def style_fig(fig, height, title=None, margin=None):
        """One shared look for every chart: navy/gold theme, soft grid,
        dark tooltips, clean legend and modebar."""
        fig.update_layout(
            height=height,
            autosize=True,
            font=dict(family=FONT, size=12, color=TH["ink"]),
            paper_bgcolor="white",
            plot_bgcolor=TH["panel"],
            hoverlabel=dict(
                bgcolor=TH["navy"], bordercolor=TH["gold"], align="left", namelength=-1,
                font=dict(family=FONT, size=14, color="#FFFFFF"),
            ),
            legend=dict(
                orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0,
                font=dict(size=12, color=TH["ink"]),
                bgcolor="rgba(255,255,255,0)", borderwidth=0,
            ),
            modebar=dict(bgcolor="rgba(0,0,0,0)", color=TH["muted"], activecolor=TH["navy"]),
            margin=margin or dict(t=88, b=56, l=20, r=30),
        )
        if title:
            fig.update_layout(title=dict(
                text=f"<b>{title}</b>",
                font=dict(size=15, color=TH["navy"], family=FONT),
                x=0.01, xanchor="left",
            ))
        axis_kw = dict(
            gridcolor=TH["grid"], zeroline=False, showline=False, automargin=True,
            tickfont=dict(color=TH["muted"], size=11),
            title_font=dict(color=TH["muted"], size=12),
        )
        fig.update_xaxes(**axis_kw)
        fig.update_yaxes(**axis_kw)
        return fig

    def season_hbars(k_block, r_block, mode, height=500, title=None):
        """Horizontal bars for Kharif + Rabi crops of one year pair.
        mode='area' -> hectares, mode='pct' -> % share. Bar colour deepens
        with the value; the legend shows one clean swatch per season."""
        fig = go.Figure()
        vals_all = []
        for block, sname in ((k_block, "Kharif"), (r_block, "Rabi")):
            if not block:
                continue
            sc = SEASON_CLR[sname]
            crops_b = block["crops"]
            names = [c["Display"] for c in crops_b]
            tag = f"{sname} {block['year_label']}"
            if mode == "area":
                xs = [c["Area"] for c in crops_b]
                labels = [fmt(c["Area"]) for c in crops_b]
                custom = [c["Pct"] for c in crops_b]
                hov = hv("🌾 %{y}", [hv_row("📐 Area", "%{x:,.0f} ha"),
                                     hv_row("📊 Share", "%{customdata:.2f}%")]) + "<extra>" + tag + "</extra>"
            else:
                xs = [c["Pct"] for c in crops_b]
                labels = [f"{c['Pct']:.1f}%" for c in crops_b]
                custom = [fmt(c["Area"]) for c in crops_b]
                hov = hv("🌾 %{y}", [hv_row("📊 Share", "%{x:.2f}%"),
                                     hv_row("📐 Area", "%{customdata}")]) + "<extra>" + tag + "</extra>"
            vals_all += xs
            fig.add_trace(go.Bar(
                y=names, x=xs, orientation="h", showlegend=False,
                marker=dict(color=value_shades(xs, sc["light"], sc["dark"]), line=dict(color=sc["dark"], width=1)),
                text=labels, textposition="outside",
                textfont=dict(size=11, color=TH["ink"]),
                cliponaxis=False, customdata=custom, hovertemplate=hov,
                hoverlabel=dict(bordercolor=sc["main"]),
            ))
            # legend-only swatch (the real bars use many shades)
            fig.add_trace(go.Bar(
                x=[None], y=[None], orientation="h", name=tag,
                marker=dict(color=sc["main"], line=dict(color=sc["dark"], width=1)),
            ))
        top = max(vals_all) if vals_all else 1
        style_fig(fig, height, title=title, margin=dict(t=88, b=56, l=20, r=30))
        fig.update_layout(
            barmode="overlay", bargap=0.3,
            xaxis=dict(
                title="Area (hectares)" if mode == "area" else "Percentage Share (%)",
                range=[0, top * (1.34 if mode == "area" else 1.22)],
            ),
            yaxis=dict(title="Crop Name", autorange="reversed"),
        )
        round_bars(fig)
        return fig

    def cmp_figure(this_b, last_b, sname, height, title=None):
        """Last year (light) vs this year (dark) % share, with a coloured
        ▲ / ▼ year-on-year change label on every crop."""
        sc = SEASON_CLR[sname]
        prev_map = {c["Crop"]: c["Pct"] for c in last_b["crops"]} if last_b else {}
        crops_t = this_b["crops"]
        names = [c["Display"] for c in crops_t]
        prev_vals = [prev_map.get(c["Crop"]) for c in crops_t]
        this_vals = [c["Pct"] for c in crops_t]
        dev_txt, dev_col = [], []
        for c in crops_t:
            d = c["Dev"]
            arrow = "" if d is None else ("▲ " if d > 0 else "▼ " if d < 0 else "● ")
            dev_txt.append(f"{c['Pct']:.1f}% ({arrow}{signed(d)})")
            dev_col.append(TH["muted"] if (d is None or d == 0) else (TH["up"] if d > 0 else TH["down"]))
        fig = go.Figure()
        fig.add_trace(go.Bar(
            y=names, x=prev_vals, orientation="h",
            name=f"Last year {(last_b['year_label'] if last_b else 'N/A')}",
            marker=dict(color="#C4B5FD", line=dict(color="#8B5CF6", width=1)),
            text=[f"{v:.1f}%" if v is not None else "" for v in prev_vals],
            textposition="outside", textfont=dict(size=10, color=TH["muted"]),
            cliponaxis=False,
            hovertemplate=hv("🌾 %{y}", [hv_row("📊 Share", "%{x:.2f}%")]) + "<extra>Last year</extra>",
            hoverlabel=dict(bordercolor=sc["main"]),
        ))
        fig.add_trace(go.Bar(
            y=names, x=this_vals, orientation="h",
            name=f"This year {this_b['year_label']}",
            marker=dict(color=sc["main"], line=dict(color=sc["dark"], width=1)),
            text=dev_txt, textposition="outside",
            textfont=dict(size=11, color=dev_col),
            cliponaxis=False,
            customdata=[yoy_label(c["Dev"]) for c in crops_t],
            hovertemplate=hv("🌾 %{y}", [hv_row("📊 Share", "%{x:.2f}%"),
                                         hv_row("🔄 YoY change", "%{customdata} pp")]) + "<extra>This year</extra>",
            hoverlabel=dict(bordercolor=sc["dark"]),
        ))
        top = max([v for v in prev_vals + this_vals if v is not None] or [1])
        style_fig(fig, height, title=title, margin=dict(t=88, b=50, l=20, r=30))
        fig.update_layout(
            barmode="group", bargap=0.28, bargroupgap=0.08,
            xaxis=dict(title="Percentage Share (%)", range=[0, max(60, top * 1.5)]),
            yaxis=dict(title="Crop Name", autorange="reversed"),
        )
        round_bars(fig)
        return fig

    def donut_fig(block, sname, palette):
        """Donut with the biggest slice pulled out and the season / year in
        the centre. Slice labels show the real % share (same as the table)."""
        crops_b = block["crops"]
        vals = [c["Pct"] for c in crops_b]
        cols = [palette[i % len(palette)] for i in range(len(crops_b))]
        top_i = vals.index(max(vals)) if vals else 0
        fig = go.Figure(data=[go.Pie(
            labels=[c["Display"] for c in crops_b], values=vals,
            hole=0.58, sort=False, direction="clockwise", rotation=90,
            pull=[0.05 if i == top_i else 0 for i in range(len(vals))],
            marker=dict(colors=cols, line=dict(color="#FFFFFF", width=2.5)),
            text=[f"{v:.1f}%" if v >= 2 else "" for v in vals],
            textinfo="text", textposition="inside", insidetextorientation="horizontal",
            textfont=dict(size=12, color=[text_on(cc) for cc in cols]),
            customdata=[fmt(c["Area"]) for c in crops_b],
            hovertemplate=hv("🌾 %{label}", [hv_row("📊 Share", "%{value:.2f}%"),
                                             hv_row("📐 Area", "%{customdata}")]) + "<extra></extra>",
        )])
        style_fig(fig, 420, margin=dict(t=20, b=95, l=15, r=15))
        fig.update_layout(
            showlegend=True,
            legend=dict(orientation="h", yanchor="top", y=-0.02, xanchor="center", x=0.5, font=dict(size=12)),
        )
        fig.add_annotation(
            text=f"<b>{sname.upper()}</b><br>{block['year_label']}",
            x=0.5, y=0.5, xref="paper", yref="paper", showarrow=False,
            font=dict(size=15, color=TH["navy"], family=FONT),
        )
        return fig

    def base_chart_layout(title=None, height=460):
        """Shared polished chart styling matching the HTML dashboard."""
        layout = dict(
            height=height,
            autosize=True,
            font=dict(family="Segoe UI, system-ui, sans-serif", size=12, color="#17202D"),
            title=dict(
                text=title or "",
                font=dict(size=16, color="#0B1930", family="Segoe UI, system-ui, sans-serif"),
                x=0.02, xanchor="left"
            ),
            paper_bgcolor="white",
            plot_bgcolor="white",
            hoverlabel=dict(
                bgcolor="white", font=dict(size=13, color="#17202D"),
                bordercolor="#DED7C8"
            ),
            legend=dict(
                orientation="h", yanchor="bottom", y=1.02,
                xanchor="left", x=0,
                font=dict(size=13, color="#17202D"),
                bgcolor="rgba(255,255,255,0.96)",
                bordercolor="#DED7C8", borderwidth=1
            ),
            margin=dict(t=82, b=62, l=170, r=65),
        )
        return layout

    def get_year_options():
        opts = []
        for p in pairs:
            k = p["kharif"]["year_label"] if p.get("kharif") else "-"
            r = p["rabi"]["year_label"] if p.get("rabi") else "-"
            opts.append((p["pair_id"], f"Kharif {k} | Rabi {r}"))
        return opts

    # ====================== TABS (same 4 sections) ======================
    tab1, tab2, tab3, tab4 = st.tabs([
        "📈 Crop Trend · All Years",
        "⚖️ All Crops Comparison",
        "🥧 % Share & Deviation",
        "🧭 Overall Deviation"
    ])

    # ====================== SECTION 1 ======================
    with tab1:
        pdf_slot = st.container()   # Download-PDF control (filled at the end of this tab)
        col1, col2, col3 = st.columns([1.5, 2, 1])
        with col1:
            season = st.selectbox("Season:", ["Kharif", "Rabi"], key="s1_season")
        with col2:
            crop_list = all_crops[season]
            crop_options = {c["name"]: c["id"] for c in crop_list}
            crop_name = st.selectbox("Crop:", list(crop_options.keys()), key="s1_crop")
            crop_id = crop_options[crop_name]
    
        trend = (overall_data.get(season, {}).get(crop_id, {}) or {}).get("trend", [])
    
        if not trend:
            st.warning(f"No trend data for **{season}** / **{crop_name}**")
        else:
            st.markdown(f"""
            <div class="mapbox">
                Crop <b>{crop_name}</b> | Season <b>{season}</b> | Showing <b>ALL years</b> (original year format)
            </div>
            """, unsafe_allow_html=True)
        
            years = [t["Year"] for t in trend]
            areas = [t["Area"] for t in trend]
            pcts = [t["Pct"] for t in trend]
            sc = SEASON_CLR[season]
            avg_area = sum(areas) / len(areas)

            fig = go.Figure()
            fig.add_trace(go.Bar(
                x=years, y=areas, name="Area (hectares)", offsetgroup="area",
                marker=dict(color=sc["main"], line=dict(color=sc["dark"], width=1.2)),
                text=[fmt_short(a) for a in areas],
                textposition="outside",
                textfont=dict(size=10, color=TH["ink"]),
                cliponaxis=False,
                customdata=[fmt(a) for a in areas],
                hovertemplate=hv_row("🌾 Area", "%{y:,.0f} ha") + "  " + hv_dim("(%{customdata})") + "<extra></extra>",
                yaxis="y"
            ))
            fig.add_trace(go.Bar(
                x=years, y=pcts, name="Percentage (%)", offsetgroup="pct",
                marker=dict(color=sc["light"], line=dict(color=sc["main"], width=1.2)),
                text=[f"{p:.1f}%" for p in pcts],
                textposition="outside",
                textfont=dict(size=10, color=TH["muted"]),
                cliponaxis=False,
                hovertemplate=hv_row("📊 Share", "%{y:.2f}%") + "<extra></extra>",
                yaxis="y2"
            ))
            # dotted average line for the area bars
            fig.add_hline(
                y=avg_area, layer="below",
                line=dict(color=TH["navy"], width=1.4, dash="dot"),
                annotation_text=f"Avg {fmt_short(avg_area)}",
                annotation_position="top left",
                annotation_font=dict(size=11, color=TH["navy"]),
            )
            # peak / low year tag (top-right, next to the legend)
            if len(areas) > 1 and max(areas) != min(areas):
                fig.add_annotation(
                    xref="paper", yref="paper", x=1, y=1.02, xanchor="right", yanchor="bottom",
                    showarrow=False,
                    text=f"<b>★ Peak {years[areas.index(max(areas))]}</b>   |   <b>▼ Low {years[areas.index(min(areas))]}</b>",
                    font=dict(size=12, color=TH["navy"]),
                )
            style_fig(fig, 520, title=f"{crop_name} — Area & Percentage by Year",
                      margin=dict(t=100, b=64, l=20, r=20))
            fig.update_layout(
                barmode="group", bargap=0.28, bargroupgap=0.06,
                hovermode="x unified",
                xaxis=dict(title=f"Year ({season} original format)", type="category"),
                yaxis=dict(title="Area (hectares)", tickformat=",.0f", range=[0, max(areas) * 1.2]),
                yaxis2=dict(
                    title="Percentage Share (%)",
                    overlaying="y", side="right", showgrid=False,
                    range=[0, max(5, max(pcts) * 1.4)]
                ),
            )
            round_bars(fig)
            st.plotly_chart(fig, width="stretch", config=chart_config())
        
            # Table
            st.markdown('<div class="card"><div class="card-header">Year-wise Detail Table</div>', unsafe_allow_html=True)
            rows = []
            for t in trend:
                dev = signed(t["Dev"])
                rows.append({
                    "Crop Name": crop_name,
                    "Year": t["Year"],
                    "Area (ha)": f"{t['Area']:,.1f}",
                    "Percentage (%)": f"{t['Pct']:.2f}%",
                    "YoY Dev (pp)": dev
                })
            df = pd.DataFrame(rows)
            st.dataframe(df, width="stretch", hide_index=True)
            st.markdown('</div>', unsafe_allow_html=True)

            # ---- PDF of this pattern (same chart + table as shown above) ----
            with pdf_slot:
                _cp_pdf_download_ui(
                    "s1", f"Crop_across_all_years_{season}_{crop_name}",
                    "1. Crop across All Years", f"{season} | {crop_name} | all years",
                    [
                        ("note", f"Crop {crop_name} | Season {season} | Showing ALL years (original year format)"),
                        ("fig", fig, None),
                        ("table", df, "Year-wise Detail Table"),
                    ],
                )

    # ====================== SECTION 2 ======================
    with tab2:
        pdf_slot = st.container()   # Download-PDF control (filled at the end of this tab)
        year_opts = get_year_options()
        default_idx = next((i for i, (pid, _) in enumerate(year_opts) if pid == "2023"), 0)
        selected_label = st.selectbox(
            "Year Pair:",
            [label for _, label in year_opts],
            index=default_idx,
            key="s2_year"
        )
        pair_id = next(pid for pid, label in year_opts if label == selected_label)
        pair = next(p for p in pairs if p["pair_id"] == pair_id)
        k = pair.get("kharif")
        r = pair.get("rabi")
    
        map_txt = "Comparison using original years: "
        if k:
            map_txt += f"<b>Kharif {k['year_label']}</b>"
        if k and r:
            map_txt += " + "
        if r:
            map_txt += f"<b>Rabi {r['year_label']}</b>"
        if k and not r:
            map_txt += ' <span style="color:#B54232">(Rabi not available)</span>'
    
        st.markdown(f'<div class="mapbox">{map_txt}</div>', unsafe_allow_html=True)
    
        fig = season_hbars(
            k, r, "area", 500,
            title=f"All Crops Area — Kharif {(k['year_label'] if k else '-')} | Rabi {(r['year_label'] if r else '-')}"
        )
        st.plotly_chart(fig, width="stretch", config=chart_config())
    
        # Table
        st.markdown('<div class="card"><div class="card-header">Comparison Table</div>', unsafe_allow_html=True)
        rows = []
        if k:
            for c in k["crops"]:
                rows.append({"Season": "Kharif", "Year": k["year_label"], "Crop": c["Display"], "Area": fmt(c["Area"])})
        if r:
            for c in r["crops"]:
                rows.append({"Season": "Rabi", "Year": r["year_label"], "Crop": c["Display"], "Area": fmt(c["Area"])})
        df_dev = pd.DataFrame(rows)
        styled_dev = deviation_style(df_dev, ("YoY Dev (pp)",)) if not df_dev.empty else df_dev
        st.dataframe(styled_dev, width="stretch", hide_index=True, height=min(460, max(180, 58 + len(df_dev) * 38)))
        st.markdown('</div>', unsafe_allow_html=True)

        # ---- PDF of this pattern (same chart + table as shown above) ----
        with pdf_slot:
            _cp_pdf_download_ui(
                "s2", f"All_crops_comparison_{pair_id}",
                "2. All Crops Comparison", selected_label,
                [
                    ("note", _cp_clean_text(map_txt)),
                    ("fig", fig, None),
                    ("table", df_dev, "Comparison Table"),
                ],
            )

    # ====================== SECTION 3 ======================
    with tab3:
        pdf_slot = st.container()   # Download-PDF control (filled at the end of this tab)
        year_opts = get_year_options()
        default_idx = next((i for i, (pid, _) in enumerate(year_opts) if pid == "2023"), 0)
        selected_label = st.selectbox(
            "Year Pair:",
            [label for _, label in year_opts],
            index=default_idx,
            key="s3_year"
        )
        pair_id = next(pid for pid, label in year_opts if label == selected_label)
        pair_idx = next(i for i, p in enumerate(pairs) if p["pair_id"] == pair_id)
        pair = pairs[pair_idx]
        k = pair.get("kharif")
        r = pair.get("rabi")
        prev_pair = pairs[pair_idx - 1] if pair_idx > 0 else None
        pk = prev_pair.get("kharif") if prev_pair else None
        pr = prev_pair.get("rabi") if prev_pair else None
    
        map_txt = "Original years: "
        if k:
            map_txt += f"<b>Kharif {k['year_label']}</b>"
        if k and r:
            map_txt += " + "
        if r:
            map_txt += f"<b>Rabi {r['year_label']}</b>"
        st.markdown(f'<div class="mapbox">{map_txt}</div>', unsafe_allow_html=True)
    
        # Pie charts
        fig_dk = fig_dr = None
        col1, col2 = st.columns(2)
        with col1:
            st.markdown(f'<div class="card"><div class="card-header">Kharif % — {(k["year_label"] if k else "N/A")}</div>', unsafe_allow_html=True)
            if k:
                fig_dk = donut_fig(k, "Kharif", KHARIF_PIE_COLORS)
                st.plotly_chart(fig_dk, width="stretch", config=chart_config())
            else:
                st.info("No Kharif data")
            st.markdown('</div>', unsafe_allow_html=True)
    
        with col2:
            st.markdown(f'<div class="card"><div class="card-header orange">Rabi % — {(r["year_label"] if r else "N/A")}</div>', unsafe_allow_html=True)
            if r:
                fig_dr = donut_fig(r, "Rabi", RABI_PIE_COLORS)
                st.plotly_chart(fig_dr, width="stretch", config=chart_config())
            else:
                st.info("No Rabi data")
            st.markdown('</div>', unsafe_allow_html=True)
    
        # Horizontal % share
        st.markdown(f'<div class="card"><div class="card-header">% Share — Kharif {(k["year_label"] if k else "-")} | Rabi {(r["year_label"] if r else "-")}</div>', unsafe_allow_html=True)
        fig_pct = season_hbars(k, r, "pct", 500)
        st.plotly_chart(fig_pct, width="stretch", config=chart_config())
        st.markdown('</div>', unsafe_allow_html=True)
    
        # Last vs This Year comparison
        st.markdown('<div class="card"><div class="card-header">Last Year vs This Year comparison</div>', unsafe_allow_html=True)
        st.caption("Light bar = last year % | Dark bar = this year % | Number in () = YoY deviation")
    
        def render_cmp(this_block, last_block, season_name):
            if not this_block:
                st.info(f"No {season_name} data")
                return None
            fig = cmp_figure(
                this_block, last_block, season_name, 430,
                title=f"{season_name} {this_block['year_label']}" + (f" vs {last_block['year_label']}" if last_block else " (no previous year)")
            )
            st.plotly_chart(fig, width="stretch", config=chart_config())
            return fig
    
        colk, colr = st.columns(2)
        with colk:
            st.markdown('<div class="card-header" style="background:#E4EEE0">Kharif</div>', unsafe_allow_html=True)
            fig_ck = render_cmp(k, pk, "Kharif")
        with colr:
            st.markdown('<div class="card-header" style="background:#EAF2F6">Rabi</div>', unsafe_allow_html=True)
            fig_cr = render_cmp(r, pr, "Rabi")
        st.markdown('</div>', unsafe_allow_html=True)
    
        # Table
        st.markdown('<div class="card"><div class="card-header">% + Deviation Table</div>', unsafe_allow_html=True)
        prev_k = {c["Crop"]: c["Pct"] for c in pk["crops"]} if pk else {}
        prev_r = {c["Crop"]: c["Pct"] for c in pr["crops"]} if pr else {}
        rows = []
        if k:
            for c in k["crops"]:
                ly = f"{prev_k[c['Crop']]:.2f}%" if c["Crop"] in prev_k else "—"
                rows.append({
                    "Season": "Kharif", "Year": k["year_label"], "Crop": c["Display"],
                    "Area": fmt(c["Area"]), "This Year %": f"{c['Pct']:.2f}%",
                    "Last Year %": ly, "YoY Dev (pp)": signed(c["Dev"])
                })
        if r:
            for c in r["crops"]:
                ly = f"{prev_r[c['Crop']]:.2f}%" if c["Crop"] in prev_r else "—"
                rows.append({
                    "Season": "Rabi", "Year": r["year_label"], "Crop": c["Display"],
                    "Area": fmt(c["Area"]), "This Year %": f"{c['Pct']:.2f}%",
                    "Last Year %": ly, "YoY Dev (pp)": signed(c["Dev"])
                })
        df_dev = pd.DataFrame(rows)
        styled_dev = deviation_style(df_dev, ("YoY Dev (pp)",)) if not df_dev.empty else df_dev
        st.dataframe(styled_dev, width="stretch", hide_index=True, height=min(460, max(180, 58 + len(df_dev) * 38)))
        st.markdown('</div>', unsafe_allow_html=True)

        # ---- PDF of this pattern (same charts + table as shown above) ----
        pdf_items = [("note", _cp_clean_text(map_txt))]
        donuts = []
        if fig_dk is not None:
            donuts.append((fig_dk, f"Kharif % - {k['year_label']}"))
        if fig_dr is not None:
            donuts.append((fig_dr, f"Rabi % - {r['year_label']}"))
        if donuts:
            pdf_items.append(("figrow", donuts))
        pdf_items.append(("fig", fig_pct, f"% Share - Kharif {(k['year_label'] if k else '-')} | Rabi {(r['year_label'] if r else '-')}"))
        pdf_items.append(("section", "Last Year vs This Year comparison"))
        for _f in (fig_ck, fig_cr):
            if _f is not None:
                pdf_items.append(("fig", _f, None))
        pdf_items.append(("table", df_dev, "% + Deviation Table"))
        with pdf_slot:
            _cp_pdf_download_ui("s3", f"Share_and_deviation_{pair_id}",
                                "3. % Share + Deviation", selected_label, pdf_items)

    # ====================== SECTION 4 ======================
    with tab4:
        pdf_slot = st.container()   # Download-PDF control (filled at the end of this tab)
        st.markdown('<div class="card"><div class="card-header orange">Overall Deviation Summary (All Years 2019-2025) - No filter dependency</div>', unsafe_allow_html=True)
        st.caption("Net = total change across all years. Max+ = largest increase year. Max- = largest decrease year. Original year formats kept.")
    
        k_crops = list(overall_data["Kharif"].keys())
        r_crops = list(overall_data["Rabi"].keys())
    
        k_net = [overall_data["Kharif"][c]["net"] for c in k_crops]
        r_net = [overall_data["Rabi"][c]["net"] for c in r_crops]
        lo_x, hi_x = min(k_net + r_net + [0]), max(k_net + r_net + [0])
        pad_x = max((hi_x - lo_x) * 0.28, 2)

        fig = go.Figure()
        for sname, crops_s, nets in (("Kharif", k_crops, k_net), ("Rabi", r_crops, r_net)):
            sc = SEASON_CLR[sname]
            fig.add_trace(go.Bar(
                y=[nice(c) for c in crops_s],
                x=nets,
                orientation="h", showlegend=False,
                marker=dict(
                    color=[sc["main"] if v >= 0 else TH["down"] for v in nets],
                    line=dict(color=[sc["dark"] if v >= 0 else TH["down_dk"] for v in nets], width=1),
                ),
                text=[("▲ " if v > 0 else "▼ " if v < 0 else "● ") + signed(v) + " pp" for v in nets],
                textposition="outside",
                textfont=dict(size=12, color=[TH["up"] if v > 0 else TH["down"] if v < 0 else TH["muted"] for v in nets]),
                cliponaxis=False,
                customdata=[[overall_data[sname][c]["max_up_year"], overall_data[sname][c]["max_up"],
                             overall_data[sname][c]["max_down_year"], overall_data[sname][c]["max_down"]] for c in crops_s],
                hovertemplate=hv("🌾 %{y}", [
                    hv_row("🔄 Net change", "%{x:+.2f} pp"),
                    hv_row("▲ Biggest rise", "%{customdata[0]}  (%{customdata[1]:+.2f} pp)", HV_UP),
                    hv_row("▼ Biggest fall", "%{customdata[2]}  (%{customdata[3]:+.2f} pp)", HV_DOWN),
                ]) + "<extra>" + sname + "</extra>",
                hoverlabel=dict(bordercolor=sc["main"]),
            ))
        # legend-only swatches (bars themselves are coloured by increase / decrease)
        for lname, lcol in (("Kharif increase", SEASON_CLR["Kharif"]["main"]),
                            ("Rabi increase", SEASON_CLR["Rabi"]["main"]),
                            ("Decrease", TH["down"])):
            fig.add_trace(go.Bar(x=[None], y=[None], orientation="h", name=lname, marker=dict(color=lcol)))
        # soft red / green zones either side of zero
        fig.add_vrect(x0=lo_x - pad_x, x1=0, fillcolor=TH["down"], opacity=0.06, layer="below", line_width=0)
        fig.add_vrect(x0=0, x1=hi_x + pad_x, fillcolor=TH["up"], opacity=0.06, layer="below", line_width=0)
        style_fig(fig, 500, title="Net Deviation all years (+ increase, - decrease)",
                  margin=dict(t=88, b=56, l=20, r=30))
        fig.update_layout(
            barmode="overlay", bargap=0.3,
            xaxis=dict(title="Net change (pp)", range=[lo_x - pad_x, hi_x + pad_x],
                       zeroline=True, zerolinewidth=2, zerolinecolor=TH["navy"]),
            yaxis=dict(title="Crop Name", autorange="reversed"),
        )
        round_bars(fig)
        st.plotly_chart(fig, width="stretch", config=chart_config())
        st.markdown('</div>', unsafe_allow_html=True)
    
        # ---- Average of 2019-2024 vs 2025 (replaces the old "Last Year vs This Year" view) ----
        fig_net = fig
        AVG_TXT = f"{CROP_PATTERN_AVG_START}-{CROP_PATTERN_AVG_END}"
        CMP_TXT = str(CROP_PATTERN_AVG_COMPARE)

        def _pair_year(p):
            m = re.search(r"\d{4}", str(p.get("pair_id", "")))
            return int(m.group()) if m else None

        def avg_vs_compare(season_key):
            """Per crop: average of AVG_START..AVG_END (% share and area)
            compared with the compare year (2025)."""
            base = [p[season_key] for p in pairs
                    if p.get(season_key) and _pair_year(p) is not None
                    and CROP_PATTERN_AVG_START <= _pair_year(p) <= CROP_PATTERN_AVG_END]
            cur = next((p[season_key] for p in pairs
                        if p.get(season_key) and _pair_year(p) == CROP_PATTERN_AVG_COMPARE), None)
            if not base or not cur:
                return None
            rows_ = []
            for c in cur["crops"]:
                pcts = [bc["Pct"] for b in base for bc in b["crops"] if bc["Crop"] == c["Crop"]]
                areas = [bc["Area"] for b in base for bc in b["crops"] if bc["Crop"] == c["Crop"]]
                if not pcts:
                    continue
                avg_pct = sum(pcts) / len(pcts)
                avg_area = sum(areas) / len(areas)
                rows_.append({
                    "Crop": c["Crop"], "Display": c["Display"],
                    "avg_pct": avg_pct, "cur_pct": c["Pct"], "dev": round(c["Pct"] - avg_pct, 2),
                    "avg_area": avg_area, "cur_area": c["Area"],
                    "area_chg": ((c["Area"] - avg_area) / avg_area * 100) if avg_area else None,
                })
            return {"cur": cur, "n_years": len(base), "rows": rows_}

        def avg_cmp_figure(res, sname, height, title=None):
            """Average of 2019-2024 (light) vs 2025 (dark) % share, with a coloured
            up / down deviation label on every crop."""
            sc = SEASON_CLR[sname]
            rws = res["rows"]
            names = [x["Display"] for x in rws]
            avg_vals = [x["avg_pct"] for x in rws]
            cur_vals = [x["cur_pct"] for x in rws]
            dev_txt, dev_col = [], []
            for x in rws:
                d = x["dev"]
                arrow = "▲ " if d > 0 else "▼ " if d < 0 else "● "
                dev_txt.append(f"{x['cur_pct']:.1f}% ({arrow}{signed(d)})")
                dev_col.append(TH["muted"] if d == 0 else (TH["up"] if d > 0 else TH["down"]))
            fg = go.Figure()
            fg.add_trace(go.Bar(
                y=names, x=avg_vals, orientation="h",
                name=f"Average {AVG_TXT} ({res['n_years']} yrs)",
                marker=dict(color="#C4B5FD", line=dict(color="#8B5CF6", width=1)),
                text=[f"{v:.1f}%" for v in avg_vals],
                textposition="outside", textfont=dict(size=10, color=TH["muted"]),
                cliponaxis=False,
                hovertemplate=hv("🌾 %{y}", [hv_row("📊 Average share", "%{x:.2f}%")])
                              + "<extra>" + AVG_TXT + " average</extra>",
                hoverlabel=dict(bordercolor=sc["main"]),
            ))
            fg.add_trace(go.Bar(
                y=names, x=cur_vals, orientation="h",
                name=f"{sname} {res['cur']['year_label']}",
                marker=dict(color=sc["main"], line=dict(color=sc["dark"], width=1)),
                text=dev_txt, textposition="outside",
                textfont=dict(size=11, color=dev_col),
                cliponaxis=False,
                customdata=[yoy_label(x["dev"]) for x in rws],
                hovertemplate=hv("🌾 %{y}", [hv_row("📊 Share", "%{x:.2f}%"),
                                             hv_row("🔄 Deviation vs average", "%{customdata} pp")])
                              + "<extra>" + CMP_TXT + "</extra>",
                hoverlabel=dict(bordercolor=sc["dark"]),
            ))
            top = max(avg_vals + cur_vals or [1])
            style_fig(fg, height, title=title, margin=dict(t=88, b=50, l=20, r=30))
            fg.update_layout(
                barmode="group", bargap=0.28, bargroupgap=0.08,
                xaxis=dict(title="Percentage Share (%)", range=[0, max(60, top * 1.5)]),
                yaxis=dict(title="Crop Name", autorange="reversed"),
            )
            round_bars(fg)
            return fg

        k_res = avg_vs_compare("kharif")
        r_res = avg_vs_compare("rabi")

        st.markdown(
            f'<div class="card"><div class="card-header orange">Average of {AVG_TXT} vs {CMP_TXT} comparison</div>',
            unsafe_allow_html=True,
        )
        st.caption(
            f"Light bar = average % share of {AVG_TXT} | Dark bar = {CMP_TXT} % share | "
            f"Number in () = deviation ({CMP_TXT} minus {AVG_TXT} average) in percentage points."
        )

        fig_avg_k = fig_avg_r = None
        colk, colr = st.columns(2)
        with colk:
            st.markdown('<div class="card-header" style="background:#E4EEE0">Kharif</div>', unsafe_allow_html=True)
            if k_res:
                fig_avg_k = avg_cmp_figure(
                    k_res, "Kharif", 430,
                    title=f"Kharif {k_res['cur']['year_label']} vs {AVG_TXT} average")
                st.plotly_chart(fig_avg_k, width="stretch", config=chart_config())
            else:
                st.info(f"Kharif data for {AVG_TXT} and/or {CMP_TXT} is not available")

        with colr:
            st.markdown('<div class="card-header" style="background:#EAF2F6">Rabi</div>', unsafe_allow_html=True)
            if r_res:
                fig_avg_r = avg_cmp_figure(
                    r_res, "Rabi", 430,
                    title=f"Rabi {r_res['cur']['year_label']} vs {AVG_TXT} average")
                st.plotly_chart(fig_avg_r, width="stretch", config=chart_config())
            else:
                st.info(f"Rabi data for {AVG_TXT} and/or {CMP_TXT} is not available")
        st.markdown('</div>', unsafe_allow_html=True)

        # Average vs 2025 table
        st.markdown(
            f'<div class="card"><div class="card-header orange">Average ({AVG_TXT}) vs {CMP_TXT} Table</div>',
            unsafe_allow_html=True,
        )
        rows = []
        for sname, res in (("Kharif", k_res), ("Rabi", r_res)):
            if not res:
                continue
            for x in res["rows"]:
                rows.append({
                    "Season": sname,
                    "Year": res["cur"]["year_label"],
                    "Crop": x["Display"],
                    f"Avg % ({AVG_TXT})": f"{x['avg_pct']:.2f}%",
                    f"{CMP_TXT} %": f"{x['cur_pct']:.2f}%",
                    "Deviation (pp)": signed(x["dev"]),
                    f"Avg Area (ha)": f"{x['avg_area']:,.1f}",
                    f"{CMP_TXT} Area (ha)": f"{x['cur_area']:,.1f}",
                    "Area Change %": ("—" if x["area_chg"] is None else f"{x['area_chg']:+.1f}%"),
                })
        df_avg = pd.DataFrame(rows)
        if df_avg.empty:
            st.info(f"No data available for {AVG_TXT} average vs {CMP_TXT}")
        else:
            st.dataframe(
                deviation_style(df_avg, ("Deviation (pp)", "Area Change %")),
                width="stretch", hide_index=True,
                height=min(460, max(180, 58 + len(df_avg) * 38)),
            )
        st.markdown('</div>', unsafe_allow_html=True)

        # Max Up / Down tables — styled like the HTML reference.
        def overall_deviation_table(season_key, crop_list):
            rows = []
            for c in crop_list:
                o = overall_data[season_key][c]
                rows.append({
                    "Crop": nice(c),
                    "Net": signed(o["net"]),
                    "Max+ Year": str(o["max_up_year"]),
                    "Max+": signed(o["max_up"]),
                    "Max- Year": str(o["max_down_year"]),
                    "Max-": signed(o["max_down"])
                })

            df = pd.DataFrame(rows)

            def style_overall(row):
                styles = [''] * len(row)
                cols = list(df.columns)

                # Net: green for increase, red for decrease.
                i = cols.index("Net")
                if str(row["Net"]).startswith("+"):
                    styles[i] = "color:#DDA83A;background-color:#E4EEE0;font-weight:700;"
                elif str(row["Net"]).startswith("-"):
                    styles[i] = "color:#B54232;background-color:#F4DAD3;font-weight:700;"

                # Match HTML: Max+ year/value green, Max- year/value red.
                for col in ["Max+ Year", "Max+"]:
                    i = cols.index(col)
                    styles[i] = (
                        "color:#0B1930;background-color:#DED7C8;"
                        "font-weight:800;text-align:center;"
                    )
                for col in ["Max- Year", "Max-"]:
                    i = cols.index(col)
                    styles[i] = (
                        "color:#8A3122;background-color:#F4DAD3;"
                        "font-weight:800;text-align:center;"
                    )
                return styles

            styled = (
                df.style
                .apply(style_overall, axis=1)
                .set_properties(**{
                    "font-size": "14px",
                    "padding": "9px 10px",
                    "border-bottom": "1px solid #F5F1E7",
                    "white-space": "nowrap",
                })
                .set_table_styles([
                    {
                        "selector": "th",
                        "props": [
                            ("background-color", "#EAF2F6"),
                            ("color", "#8C6B2F"),
                            ("font-weight", "800"),
                            ("font-size", "13px"),
                            ("padding", "10px"),
                            ("border-bottom", "2px solid #8C6B2F"),
                            ("text-align", "center"),
                            ("white-space", "nowrap"),
                        ],
                    },
                    {
                        "selector": "td:first-child",
                        "props": [
                            ("font-weight", "700"),
                            ("text-align", "left"),
                            ("color", "#17202D"),
                        ],
                    },
                    {
                        "selector": "table",
                        "props": [
                            ("width", "100%"),
                            ("border-collapse", "separate"),
                            ("border-spacing", "0 4px"),
                        ],
                    },
                ])
            )

            st.dataframe(
                styled,
                width="stretch",
                hide_index=True,
                height=min(430, max(220, 62 + len(df) * 42)),
                column_config={
                    "Crop": st.column_config.TextColumn("Crop", width="medium"),
                    "Net": st.column_config.TextColumn("Net", width="small"),
                    "Max+ Year": st.column_config.TextColumn("Max+ Year", width="small"),
                    "Max+": st.column_config.TextColumn("Max+", width="small"),
                    "Max- Year": st.column_config.TextColumn("Max- Year", width="small"),
                    "Max-": st.column_config.TextColumn("Max-", width="small"),
                },
            )
            return df

        col1, col2 = st.columns(2, gap="medium")
        with col1:
            st.markdown(
                '<div class="card"><div class="card-header orange">Kharif Overall Max Up / Down</div>',
                unsafe_allow_html=True,
            )
            st.markdown(
                '<div style="font-size:12px;color:#667180;padding:7px 10px 2px;">'
                '🟢 Max+ = largest increase &nbsp; | &nbsp; 🔴 Max- = largest decrease'
                '</div>',
                unsafe_allow_html=True,
            )
            df_max_k = overall_deviation_table("Kharif", k_crops)
            st.markdown('</div>', unsafe_allow_html=True)

        with col2:
            st.markdown(
                '<div class="card"><div class="card-header orange">Rabi Overall Max Up / Down</div>',
                unsafe_allow_html=True,
            )
            st.markdown(
                '<div style="font-size:12px;color:#667180;padding:7px 10px 2px;">'
                '🟢 Max+ = largest increase &nbsp; | &nbsp; 🔴 Max- = largest decrease'
                '</div>',
                unsafe_allow_html=True,
            )
            df_max_r = overall_deviation_table("Rabi", r_crops)
            st.markdown('</div>', unsafe_allow_html=True)

        # ---- PDF of this pattern (same charts + tables as shown above) ----
        pdf_items = [("fig", fig_net, None)]
        pdf_items.append(("section", f"Average of {AVG_TXT} vs {CMP_TXT}"))
        for _f in (fig_avg_k, fig_avg_r):
            if _f is not None:
                pdf_items.append(("fig", _f, None))
        pdf_items.append(("table", df_avg, f"Average ({AVG_TXT}) vs {CMP_TXT} Table"))
        pdf_items.append(("table", df_max_k, "Kharif Overall Max Up / Down  (Max+ = largest increase | Max- = largest decrease)"))
        pdf_items.append(("table", df_max_r, "Rabi Overall Max Up / Down  (Max+ = largest increase | Max- = largest decrease)"))
        with pdf_slot:
            _cp_pdf_download_ui("s4", "Overall_deviation", "4. Overall Deviation",
                                f"Net deviation + average {AVG_TXT} vs {CMP_TXT}", pdf_items)





# ============================================================
# STATISTICAL ANALYTICS HELPERS
# ------------------------------------------------------------
# Wraps crop_analytics.render_crop_analytics() so that, without touching
# that file, every graph in it:
#   * is shown only once (graphs with identical data are dropped),
#   * gets a legend placed UNDER the plot (never on top of the bars/lines),
#   * gets a one-line plain-language summary below it,
#   * is collected (with its tables) for the "Download report" PDF.
# ============================================================
def _sa_num(v):
    try:
        f = float(v)
        return f if f == f else None
    except (TypeError, ValueError):
        return None


def _sa_generic_png(d: dict, width_in: float = 7.2, dpi: int = 200) -> bytes:
    """PDF fallback for line / scatter graphs (the bar / donut renderer is above)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    data = [t for t in d.get("data", []) or [] if t.get("type") in ("scatter", "scattergl")]
    if not data:
        raise ValueError("figure has no bar / pie / line data")
    lay = d.get("layout", {}) or {}

    def ax_title(a):
        t = (lay.get(a) or {}).get("title")
        t = t.get("text") if isinstance(t, dict) else t
        return _cp_clean_text(t) if t else ""

    fig, ax = plt.subplots(figsize=(width_in, 3.6))
    palette = ["#0B1930", "#DDA83A", "#2E8B5E", "#C8472F", "#5B7DB1", "#8C6B2F"]
    for i, t in enumerate(data):
        raw_x = list(t.get("x") or [])
        cat_x = any(not isinstance(v, (int, float)) for v in raw_x)
        xs = list(range(len(raw_x))) if cat_x else raw_x
        ys = [(_sa_num(v) if _sa_num(v) is not None else float("nan")) for v in list(t.get("y") or [])]
        if cat_x and i == 0:
            step = max(1, len(raw_x) // 12)
            ax.set_xticks(xs[::step])
            ax.set_xticklabels([str(v) for v in raw_x[::step]], rotation=0)
        mode = str(t.get("mode") or "lines+markers")
        ax.plot(xs, ys, marker="o" if "markers" in mode else None,
                linestyle="-" if "lines" in mode else "none", color=palette[i % len(palette)],
                linewidth=2, markersize=4, label=_cp_clean_text(t.get("name") or f"Series {i + 1}"))
    ax.set_xlabel(ax_title("xaxis"), fontsize=8)
    ax.set_ylabel(ax_title("yaxis"), fontsize=8)
    ax.tick_params(labelsize=7)
    ax.grid(True, color="#ECE6D8", linewidth=0.7)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    if len(data) > 1:
        ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.22), ncol=min(len(data), 4),
                  fontsize=7, frameon=False)
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=dpi)
    plt.close(fig)
    return buf.getvalue()


_STAT_TOGGLE_CSS = """
<style>
.sa-more-title { font-size: 1.25rem; font-weight: 800; color: var(--yt-navy, #0B1930); margin: 4px 0 2px; }
.sa-more-sub { color: #667180; font-size: .92rem; margin: 0 0 12px; }
.sa-desc { color: #667180; font-size: .82rem; text-align: center; margin: 6px 0 0; }
/* the two big section buttons */
[data-testid="stElementContainer"]:has(.sa-tabbtn-marker) + [data-testid="stElementContainer"] button,
.st-key-stat_open_btn_stat button, .st-key-stat_open_btn_rs button {
    min-height: 74px !important; border-radius: 18px !important; width: 100% !important;
    background: linear-gradient(135deg, var(--yt-navy, #0B1930) 0%, #244A78 100%) !important;
    color: var(--yt-gold, #DDA83A) !important; border: 2px solid var(--yt-gold, #DDA83A) !important;
    font-size: 1.08rem !important; font-weight: 800 !important; letter-spacing: .02em !important;
    box-shadow: 0 8px 22px rgba(11, 25, 48, .28) !important;
    transition: transform .18s ease, box-shadow .18s ease, background .18s ease !important;
}
[data-testid="stElementContainer"]:has(.sa-tabbtn-marker) + [data-testid="stElementContainer"] button p,
.st-key-stat_open_btn_stat button p, .st-key-stat_open_btn_rs button p { font-size: 1.08rem !important; font-weight: 800 !important; }
[data-testid="stElementContainer"]:has(.sa-tabbtn-marker) + [data-testid="stElementContainer"] button:hover,
.st-key-stat_open_btn_stat button:hover, .st-key-stat_open_btn_rs button:hover {
    transform: translateY(-3px) !important; box-shadow: 0 14px 30px rgba(11, 25, 48, .38) !important; color: #fff !important;
}
/* the section that is open: gold button */
[data-testid="stElementContainer"]:has(.sa-tabbtn-marker) + [data-testid="stElementContainer"] button[kind="primary"],
.st-key-stat_open_btn_stat button[kind="primary"], .st-key-stat_open_btn_rs button[kind="primary"] {
    background: linear-gradient(135deg, #F3D48B 0%, var(--yt-gold, #DDA83A) 100%) !important;
    color: var(--yt-navy, #0B1930) !important; border-color: var(--yt-navy, #0B1930) !important;
    box-shadow: 0 10px 26px rgba(221, 168, 58, .45) !important;
}
[data-testid="stElementContainer"]:has(.sa-tabbtn-marker) + [data-testid="stElementContainer"] button[kind="primary"] p,
.st-key-stat_open_btn_stat button[kind="primary"] p, .st-key-stat_open_btn_rs button[kind="primary"] p { color: var(--yt-navy, #0B1930) !important; }
@media (max-width: 700px) {
    [data-testid="stElementContainer"]:has(.sa-tabbtn-marker) + [data-testid="stElementContainer"] button { min-height: 62px !important; }
}
</style>
"""


def _sa_toggle(name: str) -> None:
    """Button callback: open this section (closes the other); click again to close it."""
    cur = st.session_state.get("stat_open_section")
    st.session_state["stat_open_section"] = None if cur == name else name


def apply_location_from_jarvis(loc: dict, section: str = "stat") -> None:
    """Called from the JARVIS dialog: show the place JARVIS talked about in the chosen section."""
    div, dist = loc.get("division"), loc.get("district")
    teh, circ = loc.get("tehsil"), loc.get("circle")
    try:                                            # Statistical Analytics
        import crop_analytics as _ca
        tree = _ca._tree()
        d = div if div in tree else _ca.PH_DIV
        di = dist if d != _ca.PH_DIV and dist in tree.get(d, {}) else _ca.PH_DIST
        te = teh if di != _ca.PH_DIST and teh in tree[d][di] else _ca.PH_TAL
        ci = circ if te != _ca.PH_TAL and circ in tree[d][di][te] else _ca.PH_CIR
        st.session_state.update(ca_div=d, ca_dist=di, ca_tal=te, ca_cir=ci)
        if loc.get("season") in ("Kharif", "Rabi"):
            st.session_state["ca_season"] = loc["season"]
        if loc.get("year"):
            st.session_state["ca_year"] = str(loc["year"])
        if loc.get("crop"):
            st.session_state["ca_crop"] = loc["crop"]
    except Exception:  # noqa: BLE001 - JARVIS must never break the page
        pass
    try:                                            # Remote Sensing Indices
        import ndvi_analysis as _nd
        locs = _nd._options()["locations"]
        rc = st.session_state.get("nd_reset", 0)
        if div and any(l[0] == div for l in locs):
            st.session_state[f"nd_div_{rc}"] = div
            if dist and any(l[0] == div and l[1] == dist for l in locs):
                st.session_state[f"nd_dist_{rc}_{div}"] = dist
                tal = next(((l[1], l[2]) for l in locs if l[0] == div and l[1] == dist and l[2] == teh), None)
                if tal:
                    st.session_state[f"nd_tal_{rc}_{div}_{dist}"] = tal
                    cir = next(((l[1], l[2], l[3]) for l in locs
                                if l[0] == div and l[1] == dist and l[2] == teh and l[3] == circ), None)
                    if cir:
                        st.session_state[f"nd_cir_{rc}_{div}_{dist}_{tal}"] = cir
    except Exception:  # noqa: BLE001
        pass
    st.session_state["stat_open_section"] = section
    st.rerun()


def _sa_section_buttons():
    """Two big buttons. They run as a callback inside a fragment, so opening / closing a
    section does NOT redraw the state-wide graphs above - it is instant."""
    cur = st.session_state.get("stat_open_section")
    c1, c2 = st.columns(2, gap="medium")
    with c1:
        st.markdown('<div class="sa-tabbtn-marker"></div>', unsafe_allow_html=True)
        st.button(("▼  " if cur == "stat" else "▶  ") + "📈  Statistical Analytics",
                  key="stat_open_btn_stat", width="stretch",
                  type="primary" if cur == "stat" else "secondary",
                  on_click=_sa_toggle, args=("stat",))
        st.markdown('<div class="sa-desc">Growth, 5-year average, crop mix, compare places, key findings</div>',
                    unsafe_allow_html=True)
    with c2:
        st.markdown('<div class="sa-tabbtn-marker"></div>', unsafe_allow_html=True)
        st.button(("▼  " if cur == "rs" else "▶  ") + "🛰️  Remote Sensing Indices Analysis",
                  key="stat_open_btn_rs", width="stretch",
                  type="primary" if cur == "rs" else "secondary",
                  on_click=_sa_toggle, args=("rs",))
        st.markdown('<div class="sa-desc">Satellite greenness, moisture and rainfall (NDVI, NDWI, MAI, VCI)</div>',
                    unsafe_allow_html=True)
    return st.session_state.get("stat_open_section")


def _sa_render_statistical_analytics():
    st.markdown(
        '<div class="sa-intro">Pick a place (Division → District → Taluka → Circle), a season and a year. '
        'Every graph has a one-line summary below it. Use <b>Download report</b> to save all graphs and tables as a PDF.</div>',
        unsafe_allow_html=True,
    )
    report_slot = st.container()
    try:
        import crop_analytics
        report_items: list = []
        crop_analytics.render_crop_analytics(collect=report_items)
    except Exception as _ca_err:  # noqa: BLE001 - never break the Statistical Analysis page
        st.warning(f"⚠️ Statistical Analytics could not be loaded: {_ca_err}")
        return
    if report_items:
        pdf_items = [("section", "Graphs and tables for the selected location")] + report_items
        with report_slot:
            _cp_pdf_download_ui("sa", "Statistical_Analytics", "Statistical Analytics",
                                "Growth, trend, crop mix and insights - current selection", pdf_items)


# ============================================================
# JARVIS AI ASSISTANT (same assistant as the dashboard, kept inside this file)
# ------------------------------------------------------------
# Uses jarvis_llm.py exactly like test1.py does and shares the same chat history
# (st.session_state.jarvis_messages), so a chat started on the dashboard continues here.
# ============================================================
def _sa_send_jarvis_query(query: str, user_name: str) -> None:
    import jarvis_llm as jarvis
    if "jarvis_messages" not in st.session_state:
        st.session_state.jarvis_messages = []
    st.session_state.jarvis_messages.append({"role": "user", "content": query, "location_data": None})
    with st.spinner("🤖 JARVIS is checking the records..."):
        res = jarvis.answer_query(query, user_name, history=st.session_state.jarvis_messages[:-1])
    st.session_state.jarvis_messages.append({
        "role": "assistant", "content": res["text"], "location_data": res.get("location_data"), "typed": False,
    })


def _sa_greeting(user_name: str) -> str:
    """Simple welcome text (plain markdown, wraps inside the window, never cut off)."""
    h = datetime.now().hour
    if h < 5:
        wish, icon = "Hello", "🌙"
    elif h < 12:
        wish, icon = "Good morning", "🌅"
    elif h < 17:
        wish, icon = "Good afternoon", "☀️"
    else:
        wish, icon = "Good evening", "🌆"
    name = re.sub(r"[*_`#<>\[\]$\\]", "", str(user_name or "").strip()) or "YesTech"
    return (f"**{icon} {wish}, {name}!**\n\n"
            "I am **JARVIS**, your intelligent agricultural assistant. How can I help you today?")


@st.fragment
def _sa_floating_launcher():
    """Floating 'Chat with JARVIS' button: a fragment, so opening JARVIS does not re-run the whole page."""
    st.markdown('<div class="jarvis-launcher-wrap"></div>', unsafe_allow_html=True)
    if st.button("🤖 Chat with JARVIS", key="jarvis_floating_btn", help="Open JARVIS AI Agricultural Assistant"):
        _sa_jarvis_dialog()


@st.dialog("🤖 JARVIS · Agricultural AI Assistant", width="small")
def _sa_jarvis_dialog():
    try:
        import jarvis_llm as jarvis
    except Exception as exc:  # noqa: BLE001
        st.warning(f"⚠️ JARVIS could not be loaded: {exc}")
        return
    user_name = st.session_state.get("user") or "YesTech"

    def _fresh_chat(typed: bool = False):
        return [{"role": "assistant", "content": _sa_greeting(user_name), "location_data": None,
                 "greeting": True, "typed": typed}]

    def _clear_chat():            # Clear button callback: instant, no typing effect, no extra rerun
        st.session_state.jarvis_messages = _fresh_chat(True)

    if not st.session_state.get("jarvis_messages"):
        st.session_state.jarvis_messages = _fresh_chat()
    first = st.session_state.jarvis_messages[0]
    if first.get("role") == "assistant" and (
        first.get("greeting") or "Crop Monitoring System" in str(first.get("content", ""))[:300]
    ):
        first["content"] = _sa_greeting(user_name)
        first["greeting"] = True

    st.markdown('<div class="jv-sub"><span class="jv-dot"></span><span>Online · Ask JARVIS about any Division, District, Tehsil, Circle, Crop, or Satellite Index.</span></div>', unsafe_allow_html=True)
    chat_box = st.container(height=400, border=False, key="jv_chat_box")
    typing_now = any(m.get("role") == "assistant" and not m.get("typed", True) for m in st.session_state.jarvis_messages)
    jarvis.follow_latest(8 if typing_now else 3)
    with chat_box:
        for i, msg in enumerate(st.session_state.jarvis_messages):
            with st.chat_message(msg["role"], avatar="🤖" if msg["role"] == "assistant" else None):
                st.markdown('<div class="jv-name">JARVIS</div>' if msg["role"] == "assistant"
                            else '<div class="jv-name jv-you">You</div>', unsafe_allow_html=True)
                if msg["role"] == "assistant" and not msg.get("typed", True):
                    st.write_stream(jarvis.stream_text(msg["content"]))      # ChatGPT-style typing
                    msg["typed"] = True
                else:
                    st.markdown(msg["content"])
                if msg.get("location_data"):
                    loc = msg["location_data"]
                    label = loc.get("circle") or loc.get("tehsil") or loc.get("district") or loc.get("division")
                    b1, b2 = st.columns(2)
                    with b1:
                        if st.button(f"📈 Show {label} in Statistical Analytics", key=f"sa_apply_stat_{i}", width="stretch"):
                            apply_location_from_jarvis(loc, "stat")
                    with b2:
                        if st.button(f"🛰️ Show {label} in Remote Sensing", key=f"sa_apply_rs_{i}", width="stretch"):
                            apply_location_from_jarvis(loc, "rs")

    input_col, clear_col = st.columns([5, 1])
    with input_col:
        prompt = st.chat_input("Ask about any location, crop, or index...")
    with clear_col:
        st.button("Clear", width="stretch", key="sa_clear_chat_btn", help="Reset conversation",
                  on_click=_clear_chat)
    if prompt:
        _sa_send_jarvis_query(prompt, user_name)
        st.rerun(scope="fragment")


@st.fragment
def _sa_statewide_graphs():
    """State-wide crop-pattern graphs. A fragment: its own dropdowns / PDF button redraw only this block."""
    cp_payload, cp_note, cp_error = get_crop_pattern_payload()
    if cp_error:
        st.warning(
            f"⚠️ Could not build the graphs from the database / {CROP_PATTERN_CSV_NAME}: {cp_error}. "
            "Showing the built-in 2019-2025 data instead."
        )
    elif cp_note:
        st.caption(cp_note)
    render_crop_pattern_native(cp_payload, None)


@st.fragment
def _sa_more_analysis():
    """The two section buttons + the opened section. A fragment: clicking a button redraws only this block."""
    st.markdown(_STAT_TOGGLE_CSS, unsafe_allow_html=True)
    st.markdown('<div class="sa-more-title">📊 More analysis</div>'
                '<div class="sa-more-sub">Click a button to open that section. Click it again to close it.</div>',
                unsafe_allow_html=True)
    opened = _sa_section_buttons()
    if opened == "stat":
        st.markdown("#### 📈 Statistical Analytics")
        _sa_render_statistical_analytics()
    elif opened == "rs":
        st.markdown("#### 🛰️ Remote Sensing Indices Analysis")
        rs_slot = st.container()
        try:
            import ndvi_analysis
            rs_items: list = []
            ndvi_analysis.render_ndvi_analysis(collect=rs_items)
        except Exception as _nd_err:  # noqa: BLE001 - never break the Statistical Analysis page
            st.warning(f"⚠️ Indices Analysis could not be loaded: {_nd_err}")
        else:
            if rs_items:
                with rs_slot:
                    _cp_pdf_download_ui("rs", "Remote_Sensing_Indices", "Remote Sensing Indices Analysis",
                                        "Greenness, moisture and rainfall - current selection",
                                        [("section", "Graphs and tables for the selected area")] + rs_items)


P5_LOADER_HTML = """
<style>
@keyframes ytp5spin { to { transform: rotate(360deg); } }
@keyframes ytp5pulse { 0%,100% { opacity:.55; } 50% { opacity:1; } }
</style>
<div style="position:fixed;inset:0;z-index:999999;background:linear-gradient(135deg,#0B1930 0%,#132847 60%,#1c3a66 100%);
            display:flex;flex-direction:column;align-items:center;justify-content:center;color:#fff;font-family:'Segoe UI',Inter,Arial,sans-serif;">
  <div style="width:54px;height:54px;border:5px solid rgba(255,255,255,.18);border-top-color:#DDA83A;border-radius:50%;animation:ytp5spin .9s linear infinite;"></div>
  <div style="margin-top:22px;font-size:22px;font-weight:800;letter-spacing:.02em;">Loading Statistical Analysis&hellip;</div>
  <div style="margin-top:8px;font-size:13px;color:#b9c6da;animation:ytp5pulse 1.6s ease-in-out infinite;">Preparing the graphs from the database</div>
</div>
"""


def page_five():
    if not st.session_state.logged_in:
        go(2)

    # Coming from the dashboard: cover the screen with a loading page right
    # away, so the old page (its menu / buttons) is not visible while the
    # graphs are being prepared. It is removed again when the page is ready.
    _p5_loader = None
    if st.session_state.pop("_p5_enter", False):
        _p5_loader = st.empty()
        _p5_loader.markdown(P5_LOADER_HTML, unsafe_allow_html=True)

    user_name = html.escape(st.session_state.user or "YesTech")

    md(top_strip_html("<b>Pradhan Mantri Fasal Bima Yojana · Maharashtra</b>"))

    nav1, nav2, nav3 = st.columns([1.6, 1.1, 1.0], vertical_alignment="center")
    with nav1:
        st.markdown(
            f"""
            <div class="brand-left">
                {brand_logo_html()}
                <div>
                    <div class="brand-title">YES-TECH</div>
                    <div class="brand-sub">Statistical Analysis</div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with nav2:
        if st.button("← Back to Dashboard", width="stretch", key="stat_back_btn"):
            go(3)
    with nav3:
        if st.button("⏻  Logout", width="stretch", key="stat_logout_btn"):
            logout()

    st.markdown(_STAT_HERO_CSS, unsafe_allow_html=True)
    st.markdown(
        """
        <div class="dash-hero stat-hero">
            <div class="dash-title">Statistical Analysis</div>
            <div class="dash-sub">
                Crop-wise trend, comparison, % share and overall deviation
                maps built from the database (same data as the record book) — use the Season / Crop /
                Year-Pair dropdowns inside the graphs to explore the data.
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # ---------------- 1) STATE-WIDE CROP-PATTERN GRAPHS (always visible) ----
    st.markdown("### 🗺️ State-wide crop-pattern graphs")
    _sa_statewide_graphs()

    # ---------------- 2) TWO SECTION BUTTONS (open on click) ----------------
    st.markdown("---")
    _sa_more_analysis()

    # ---------------- 3) JARVIS (same floating button as the dashboard) -----
    _sa_floating_launcher()

    if _p5_loader is not None:
        _p5_loader.empty()

    footer()