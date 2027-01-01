"""
YES-TECH | Maharashtra Crop Monitoring Dashboard
Single-file Streamlit application

Pages
-----
PAGE 1 : YES-TECH project landing / information
         (YES-TECH logo in header + image on the right of the blue section)
PAGE 2 : MRSAC login (same YES-TECH logo in header)
PAGE 3 : Crop monitoring dashboard
         (automatic image slider + real 3D record book that opens when
          all fields are selected AND the VIEW BOOK button is clicked,
          with a CLEAR button to start again)

Login
-----
User name + password are checked against the database (table app_users).
Add a user once with:   python db.py add-user <username>

Run:
    streamlit run yestech_dashboard.py

Required:
    pip install -U streamlit pandas reportlab
"""

import streamlit as st
import pandas as pd
from datetime import datetime
import base64
import html
import json
import io
import math
import mimetypes
import re
import sys
import time
from pathlib import Path
import tempfile
from typing import Dict, Any

# Component used to draw the 3D record book (runs in the browser)
try:
    import streamlit.components.v1 as components
except Exception:  # pragma: no cover - very new Streamlit builds
    components = None

# ============================================================
# PAGE 1 / PAGE 2 / PAGE 3 - APPLICATION CONFIGURATION
# ============================================================

st.set_page_config(
    page_title="YES-TECH | Maharashtra Crop Monitoring",
    page_icon="🌾",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# ------------------------- THEME ----------------------------

COLORS = {
    "navy": "#0B1930",
    "navy2": "#132847",
    "blue": "#244A78",
    "gold": "#DDA83A",
    "gold2": "#B98220",
    "cream": "#F5F1E7",
    "paper": "#FCFAF4",
    "ink": "#17202D",
    "muted": "#667180",
    "sage": "#648A68",
    "water": "#3E789A",
    "danger": "#B54232",
    "line": "#DED7C8",
}

# ============================================================
# IMAGE / URL CONFIGURATION  -  change every picture ONLY here
# ------------------------------------------------------------
# Every image value below accepts either
#   1) a web URL          "https://example.com/logo.png"
#   2) a local file path  "assets/yestech_logo.png"  (relative to this file)
# Local files are converted to an embedded image automatically, so they
# also work when the app is deployed.
# ============================================================


def image_src(source: str) -> str:
    """Return a browser-ready image source for a URL or a local file path.

    * http(s):// and data: values are returned unchanged
    * an existing local file is embedded as a base64 data URI
    * anything else returns "" (the caller then uses its own fallback)
    """
    if not source:
        return ""
    source = str(source).strip()
    if source.startswith(("http://", "https://", "data:")):
        return source
    path = Path(source)
    if not path.is_absolute():
        path = Path(__file__).resolve().parent / path
    if path.is_file():
        mime = mimetypes.guess_type(str(path))[0] or "image/png"
        encoded = base64.b64encode(path.read_bytes()).decode()
        return f"data:{mime};base64,{encoded}"
    return ""


def _looks_like_image(data: bytes) -> bool:
    """True for JPEG / PNG / GIF / WebP / SVG bytes (so an error page is never saved as a picture)."""
    if len(data) < 60:
        return False
    if data[:3] == b"\xff\xd8\xff" or data[:4] in (b"\x89PNG", b"GIF8"):
        return True
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return True
    head = data[:2000].lstrip().lower()
    return head.startswith(b"<svg") or (head.startswith(b"<?xml") and b"<svg" in head)


@st.cache_resource(show_spinner=False)
def _img_mem() -> dict:
    """Pictures already prepared in this server run (so a read-only host does not download them again)."""
    return {}


def _image_to_assets(url: str, filename: str, max_w: int = 0) -> str:
    """Browser-ready (embedded) copy of an online picture.

    The picture is downloaded ONCE on the server and kept in the 'assets' folder next to this file, so later
    it works without internet and without the web-site's hot-link blocking / expiring links. The saved file is
    named after the link: a new link is downloaded automatically. max_w > 0 shrinks big photos (small JPEG).
    Returns '' when it could not be fetched - the caller then uses its own fallback. If the internet is down,
    the other pictures are not tried for a few minutes, so the app never waits on every picture."""
    import hashlib
    import time as _t
    stem, _, ext = filename.rpartition(".")
    if max_w:
        ext = "jpg"
    local = Path(__file__).resolve().parent / "assets" / f"{stem}_{hashlib.md5((url + str(max_w)).encode()).hexdigest()[:8]}.{ext}"
    mem = _img_mem()
    if local.name in mem:
        return mem[local.name]
    if local.is_file():
        mem[local.name] = image_src(str(local))
        return mem[local.name]
    now = _t.time()
    try:
        if now < st.session_state.get("_net_down_until", 0):
            return ""
        key = "_img_try_" + local.name
        if now - st.session_state.get(key, 0) < 600:                 # do not retry on every click
            return ""
        st.session_state[key] = now
    except Exception:
        pass
    try:
        import urllib.error
        import urllib.request
        req = urllib.request.Request(url, headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                          "Chrome/124.0 Safari/537.36",
            "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
        })
        try:
            with urllib.request.urlopen(req, timeout=6) as resp:
                data = resp.read(15_000_000)
        except urllib.error.HTTPError:
            return ""                                                # that picture is blocked / missing
        except (urllib.error.URLError, TimeoutError, OSError):
            try:
                st.session_state["_net_down_until"] = now + 300     # no internet: skip the rest for 5 min
            except Exception:
                pass
            return ""
        if not _looks_like_image(data):
            return ""
        if max_w:
            from PIL import Image
            im = Image.open(io.BytesIO(data)).convert("RGB")
            if im.width > max_w:
                im = im.resize((max_w, max(1, int(im.height * max_w / im.width))))
            buf = io.BytesIO()
            im.save(buf, format="JPEG", quality=72, optimize=True, progressive=True)
            data = buf.getvalue()
        mime = mimetypes.guess_type(local.name)[0] or "image/jpeg"
        uri = f"data:{mime};base64," + base64.b64encode(data).decode()
        mem[local.name] = uri                                          # usable even if the file cannot be saved
        try:
            local.parent.mkdir(parents=True, exist_ok=True)
            local.write_bytes(data)
        except Exception:
            pass
        return uri
    except Exception:
        return ""


def _best_image(source: str, filename: str, fallback: str = "", max_w: int = 0) -> str:
    """Most reliable source for a picture: a local file / data URI as it is; a web link -> its saved copy,
    else the link itself, else `fallback`."""
    source = str(source or "").strip()
    if source.startswith(("http://", "https://")):
        return _image_to_assets(source, filename, max_w) or source or fallback
    return image_src(source) or fallback


# ---- PAGE 1 + PAGE 2 (+ book cover) : YES-TECH logo ------------------
# Shown at the top-left of the header on Page 1 and Page 2, and on the
# cover of the record book on Page 3.
# >>> Put the official YES-TECH logo URL / file path here. <<<
#     e.g.  YESTECH_LOGO_URL = "https://your-domain.com/yestech-logo.png"
#           YESTECH_LOGO_URL = "assets/yestech_logo.png"
# While it is empty, the built-in YES-TECH logo below is used.
YESTECH_LOGO_URL = "https://www.uxdt.nic.in/wp-content/uploads/2020/06/Pradhanmantri_phasal-Preview.png"

_BUILTIN_YESTECH_LOGO_SVG = (
    '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#173058"/><stop offset="1" stop-color="#07111f"/></linearGradient></defs><rect width="64" height="64" rx="14" fill="url(#g)"/><ellipse cx="32" cy="34" rx="26" ry="9" transform="rotate(-24 32 34)" fill="none" stroke="#DDA83A" stroke-opacity=".6" stroke-width="1.6"/><circle cx="51.5" cy="26" r="3.2" fill="#F3D48B"/><path d="M32 51V31" stroke="#DDA83A" stroke-width="2.6" stroke-linecap="round"/><path d="M32 39c-8.5 0-12.5-4.2-12.5-11.5C28 27.5 32 31.5 32 39z" fill="#DDA83A"/><path d="M32 33c0-7.5 4.2-11.5 12.5-11.5C44.5 29 40.5 33 32 33z" fill="#F3D48B"/><text x="32" y="60" text-anchor="middle" font-family="Arial,sans-serif" font-size="7.5" font-weight="800" fill="#DDA83A" letter-spacing="1.2">YES-TECH</text></svg>'''
)
_BUILTIN_YESTECH_LOGO = (
    "data:image/svg+xml;base64,"
    + base64.b64encode(_BUILTIN_YESTECH_LOGO_SVG.encode("utf-8")).decode()
)
YESTECH_LOGO = _best_image(YESTECH_LOGO_URL, "yestech_logo.png", _BUILTIN_YESTECH_LOGO)

# ---- PAGE 1 (partner strip) + PAGE 2 (left panel) : MRSAC logo -------
MRSAC_LOGO_URL = (
    "https://encrypted-tbn0.gstatic.com/images?"
    "q=tbn:ANd9GcTJV96aRZD0661k0pF_J6ruoQZ6GuBcC6GSyWldRBud0SfPr4kGuoElDVQ&s=10"
)
# last-resort MRSAC badge (only shown if the real logo can neither be saved nor loaded)
_BUILTIN_MRSAC_LOGO = "data:image/svg+xml;base64," + base64.b64encode(
    ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><circle cx="50" cy="50" r="48" fill="#0B1930" '
     'stroke="#DDA83A" stroke-width="3"/><text x="50" y="57" text-anchor="middle" font-family="Arial,sans-serif" '
     'font-weight="800" font-size="21" fill="#DDA83A">MRSAC</text></svg>').encode("utf-8")).decode()
MRSAC_LOGO = _best_image(MRSAC_LOGO_URL, "mrsac_logo.jpg", _BUILTIN_MRSAC_LOGO)

# ---- PAGE 2 ONLY (blue section, left side) : round MRSAC logo --------
# Keep the file  MRSAC_Round.png  (transparent background) in the "assets" folder next to this program
# (or directly next to this program). Names such as "MRSAC_Round (1).png" are found too.
# PNG is preferred; if no such file exists at all, the old MRSAC_LOGO is shown instead.
def _find_mrsac_round_logo() -> str:
    base = Path(__file__).resolve().parent
    found = []
    for folder in (base / "assets", base):
        if folder.is_dir():
            for f in folder.iterdir():
                if (f.is_file() and f.name.lower().startswith("mrsac_round")
                        and f.suffix.lower() in (".png", ".webp", ".jpg", ".jpeg")):
                    found.append(f)
    found.sort(key=lambda f: (f.suffix.lower() != ".png", f.parent != base / "assets", f.name.lower()))
    return image_src(str(found[0])) if found else ""


MRSAC_LOGIN_LOGO = _find_mrsac_round_logo() or MRSAC_LOGO

# if a logo link breaks later, the <img> swaps itself to the built-in picture instead of showing a broken icon
_ONERR_YT = f"onerror=\"this.onerror=null;this.src='{_BUILTIN_YESTECH_LOGO}'\""
_ONERR_MR = f"onerror=\"this.onerror=null;this.src='{_BUILTIN_MRSAC_LOGO}'\""

# ---- PAGE 5 (Statistical Analysis) : crop-pattern maps ---------------
# Template comes from all_patterns_dashboard.html (Plotly charts only —
# its own page header/branding was left out and every colour recoloured
# to the YES-TECH navy/gold theme used across this app). The payload is
# no longer the static JSON that file shipped with — it is rebuilt live
# from the database for whichever Division/District/Tehsil/Circle is
# selected (see compute_crop_pattern_payload / build_crop_pattern_maps_html
# below, used by page_five()).
CROP_PATTERN_MAPS_TEMPLATE = '<!DOCTYPE html>\n<html lang="hi">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1">\n<title>All Crop Patterns Dashboard (2019-2025)</title>\n<script src="https://cdn.plot.ly/plotly-2.27.0.min.js"></script>\n<style>\n@import url(\'https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap\');\n*{box-sizing:border-box;margin:0;padding:0;font-family:\'Inter\',Segoe UI,system-ui,sans-serif}\n.loc-banner{background:linear-gradient(135deg,#0B1930,#244A78);color:#F3D48B;padding:12px 18px;border-radius:14px;margin-bottom:14px;font-size:.86rem;font-weight:600;box-shadow:0 4px 14px rgba(11,25,48,.2)}\n.loc-banner b{color:#fff}\nbody{font-family:Segoe UI,system-ui,sans-serif;background:transparent;color:#17202D}\nheader{background:linear-gradient(135deg,#0B1930,#244A78);color:#fff;padding:18px 24px}\nheader h1{font-size:1.4rem}\nheader p{opacity:.92;font-size:.88rem;margin-top:4px}\n.nav{background:#FCFAF4;padding:10px 16px;display:flex;flex-wrap:wrap;gap:8px;box-shadow:0 2px 10px rgba(11,25,48,.08);position:sticky;top:0;z-index:30;border-radius:14px;border:1px solid #DED7C8}\n.nav button{border:1px solid #DED7C8;background:#F5F1E7;color:#132847;padding:8px 16px;border-radius:20px;cursor:pointer;font-size:.85rem;font-weight:700;letter-spacing:.01em;transition:all .15s ease}\n.nav button.active{background:linear-gradient(135deg,#0B1930,#244A78);color:#F3D48B;border-color:#0B1930;box-shadow:0 3px 8px rgba(11,25,48,.25)}\n.controls{background:#FCFAF4;padding:14px 18px;display:flex;flex-wrap:wrap;gap:14px;align-items:center;border:1px solid #DED7C8;border-radius:14px;margin-bottom:14px}\nlabel{font-weight:700;font-size:.82rem;color:#667180;text-transform:uppercase;letter-spacing:.04em}\nselect{padding:8px 14px;border:1.5px solid #244A78;border-radius:8px;font-size:.9rem;min-width:150px;background:#fff;color:#0B1930;font-weight:600;cursor:pointer;transition:border-color .15s ease,box-shadow .15s ease}\nselect:hover{border-color:#0B1930}\nselect:focus{outline:none;border-color:#3E789A;box-shadow:0 0 0 3px rgba(62,120,154,.18)}\n.btn{background:linear-gradient(135deg,#DDA83A,#B98220);color:#0B1930;border:none;padding:9px 18px;border-radius:8px;cursor:pointer;font-weight:700;box-shadow:0 2px 6px rgba(185,130,32,.35)}\n.container{max-width:1180px;margin:14px auto;padding:0 12px}\n.section{display:none}\n.section.active{display:block}\n.card{background:#FCFAF4;border-radius:16px;box-shadow:0 4px 16px rgba(11,25,48,.08);margin-bottom:18px;overflow:hidden;border:1px solid #DED7C8}\n.card-header{background:linear-gradient(90deg,#F5F1E7,#FCFAF4);padding:13px 18px;font-weight:800;border-bottom:2px solid #DDA83A;color:#0B1930;letter-spacing:.01em}\n.card-header.orange{background:linear-gradient(90deg,#EAF2F6,#FCFAF4);border-bottom-color:#3E789A}\n.mapbox{background:linear-gradient(90deg,#0B1930,#132847);border:1px solid #0B1930;border-radius:10px;padding:12px 16px;margin-bottom:14px;font-size:.9rem;color:#F3D48B;box-shadow:0 2px 8px rgba(11,25,48,.18)}\n.mapbox b{color:#fff}\n.grid{display:grid;grid-template-columns:1fr 1fr;gap:14px}\n@media(max-width:900px){.grid{grid-template-columns:1fr}}\n.chart{width:100%;height:460px}\n.chart-sm{width:100%;height:420px}\ntable{width:100%;border-collapse:collapse;font-size:.84rem}\nth,td{padding:9px 10px;border-bottom:1px solid #EFEAE0;text-align:left;font-size:.85rem}\nth{background:#F5F1E7;color:#0B1930;font-weight:700;text-transform:uppercase;font-size:.72rem;letter-spacing:.03em}\n.kharif{color:#B98220;font-weight:700}\n.rabi{color:#244A78;font-weight:700}\n.dev-pos{color:#648A68;font-weight:700}\n.dev-neg{color:#B54232;font-weight:700}\n.badge{display:inline-block;padding:2px 8px;border-radius:10px;font-size:.75rem;font-weight:600}\n.badge-up{background:#E4EEE0;color:#4B6B4E}\n.badge-down{background:#F4DAD3;color:#8A3122}\n.note{font-size:.78rem;color:#667180;padding:8px 18px;font-style:italic}\nfooter{text-align:center;padding:16px;color:#667180;font-size:.8rem}\n</style>\n</head>\n<body>\n<div class="nav">\n  <button class="active" onclick="showSection(\'s1\',this)">1. Crop across All Years</button>\n  <button onclick="showSection(\'s2\',this)">2. All Crops Comparison</button>\n  <button onclick="showSection(\'s3\',this)">3. % Share + Deviation</button>\n  <button onclick="showSection(\'s4\',this)">4. Overall Deviation</button>\n</div>\n\n<div class="container">\n\n  <div class="loc-banner">__LOCATION_LABEL__</div>\n\n  <div id="s1" class="section active">\n    <div class="controls">\n      <label>Season:</label>\n      <select id="s1Season" onchange="updateS1Crops(); renderS1();">\n        <option value="Kharif">Kharif</option>\n        <option value="Rabi">Rabi</option>\n      </select>\n      <label>Crop:</label>\n      <select id="s1Crop" onchange="renderS1()"></select>\n      <button class="btn" onclick="renderS1()">Show</button>\n    </div>\n    <div class="mapbox" id="s1Map">Select season and crop — chart shows that crop across ALL years</div>\n    <div class="card">\n      <div class="card-header" id="s1Title">Selected Crop Across All Years (Bar Chart)</div>\n      <div id="s1Chart" class="chart"></div>\n    </div>\n    <div class="card">\n      <div class="card-header">Year-wise Detail Table</div>\n      <div style="padding:10px;overflow-x:auto" id="s1Table"></div>\n    </div>\n  </div>\n\n  <div id="s2" class="section">\n    <div class="controls">\n      <label>Year Pair:</label>\n      <select id="s2Year"></select>\n      <button class="btn" onclick="renderS2()">Show</button>\n    </div>\n    <div class="mapbox" id="s2Map">...</div>\n    <div class="card">\n      <div class="card-header" id="s2Title">All Crops Area Comparison (both seasons)</div>\n      <div id="s2Chart" class="chart"></div>\n    </div>\n    <div class="card">\n      <div class="card-header">Comparison Table</div>\n      <div style="padding:10px;overflow-x:auto" id="s2Table"></div>\n    </div>\n  </div>\n\n  <div id="s3" class="section">\n    <div class="controls">\n      <label>Year Pair:</label>\n      <select id="s3Year"></select>\n      <button class="btn" onclick="renderS3()">Show</button>\n    </div>\n    <div class="mapbox" id="s3Map">...</div>\n    <div class="grid">\n      <div class="card">\n        <div class="card-header" id="s3TitleK">Kharif % Share</div>\n        <div id="s3PieK" class="chart-sm"></div>\n      </div>\n      <div class="card">\n        <div class="card-header" id="s3TitleR">Rabi % Share</div>\n        <div id="s3PieR" class="chart-sm"></div>\n      </div>\n    </div>\n    <div class="card">\n      <div class="card-header" id="s3PctTitle">Percentage Share (horizontal - names clear)</div>\n      <div id="s3Pct" class="chart"></div>\n    </div>\n    <div class="card">\n      <div class="card-header" id="s3DevTitle">Last Year vs This Year comparison</div>\n      <p class="note">Light bar = last year % | Dark bar = this year % | Number in () = YoY deviation</p>\n      <div class="grid">\n        <div>\n          <div class="card-header" style="background:#e8f5e9" id="s3DevTitleK">Kharif</div>\n          <div id="s3DevK" class="chart-sm"></div>\n        </div>\n        <div>\n          <div class="card-header" style="background:#fff3e0" id="s3DevTitleR">Rabi</div>\n          <div id="s3DevR" class="chart-sm"></div>\n        </div>\n      </div>\n    </div>\n    <div class="card">\n      <div class="card-header">% + Deviation Table</div>\n      <div style="padding:10px;overflow-x:auto" id="s3Table"></div>\n    </div>\n  </div>\n\n  <div id="s4" class="section">\n    <div class="card">\n      <div class="card-header orange">Overall Deviation Summary (All Years 2019-2025) - No filter dependency</div>\n      <p class="note">Net = total change across all years. Max+ = largest increase year. Max- = largest decrease year. Original year formats kept.</p>\n      <div id="s4Chart" class="chart"></div>\n    </div>\n    <div class="card">\n      <div class="card-header orange" id="s4CmpTitle">Last Year vs This Year comparison (latest years, no dropdown)</div>\n      <p class="note">Light bar = last year % | Dark bar = this year % | Number in () = YoY deviation. Automatically uses latest available years.</p>\n      <div class="grid">\n        <div>\n          <div class="card-header" style="background:#e8f5e9" id="s4DevTitleK">Kharif</div>\n          <div id="s4DevK" class="chart-sm"></div>\n        </div>\n        <div>\n          <div class="card-header" style="background:#fff3e0" id="s4DevTitleR">Rabi</div>\n          <div id="s4DevR" class="chart-sm"></div>\n        </div>\n      </div>\n    </div>\n    <div class="card">\n      <div class="card-header orange">Latest Year vs Last Year Table</div>\n      <div style="padding:10px;overflow-x:auto" id="s4CmpTable"></div>\n    </div>\n    <div class="grid">\n      <div class="card">\n        <div class="card-header orange">Kharif Overall Max Up / Down</div>\n        <div style="padding:10px;overflow-x:auto">\n          <table id="s4TableK"><thead><tr><th>Crop</th><th>Net</th><th>Max+ Year</th><th>Max+</th><th>Max- Year</th><th>Max-</th></tr></thead><tbody></tbody></table>\n        </div>\n      </div>\n      <div class="card">\n        <div class="card-header orange">Rabi Overall Max Up / Down</div>\n        <div style="padding:10px;overflow-x:auto">\n          <table id="s4TableR"><thead><tr><th>Crop</th><th>Net</th><th>Max+ Year</th><th>Max+</th><th>Max- Year</th><th>Max-</th></tr></thead><tbody></tbody></table>\n        </div>\n      </div>\n    </div>\n  </div>\n\n</div>\n<footer>Patterns 1-5 combined | Original year formats | Names not truncated | Horizontal bars used</footer>\n\n<script>\nconst payload = __PAYLOAD_JSON__;\nconst pairs = payload.pairs;\nconst overall = payload.overall;\nconst shortNames = payload.short_names;\nconst allCrops = payload.all_crops;\n\nfunction nice(n){return shortNames[n]||n}\nfunction fmt(n){if(n>=100000)return (n/100000).toFixed(2)+\' lakh hectare\'; if(n>=1000)return (n/1000).toFixed(1)+\' thousand hectare\'; return Math.round(n).toString()+\' hectare\'}\nfunction signed(v){if(v===null||v===undefined)return \'—\'; return (Number(v)>=0?\'+\':\'\')+Number(v).toFixed(2)}\n\nfunction showSection(id, btn){\n  document.querySelectorAll(\'.section\').forEach(s=>s.classList.remove(\'active\'));\n  document.getElementById(id).classList.add(\'active\');\n  document.querySelectorAll(\'.nav button\').forEach(b=>b.classList.remove(\'active\'));\n  if(btn) btn.classList.add(\'active\');\n  if(id===\'s1\') renderS1();\n  if(id===\'s2\') renderS2();\n  if(id===\'s3\') renderS3();\n  if(id===\'s4\') renderS4();\n}\n\nfunction fillYearSelect(selId){\n  const sel=document.getElementById(selId);\n  sel.innerHTML=\'\';\n  pairs.forEach(p=>{\n    const o=document.createElement(\'option\');\n    o.value=p.pair_id;\n    const k=p.kharif?p.kharif.year_label:\'-\';\n    const r=p.rabi?p.rabi.year_label:\'-\';\n    o.textContent=\'Kharif \'+k+\' | Rabi \'+r;\n    if(p.pair_id===\'2023-24\') o.selected=true;\n    sel.appendChild(o);\n  });\n}\nfillYearSelect(\'s2Year\');\nfillYearSelect(\'s3Year\');\n\nfunction updateS1Crops(){\n  const season=document.getElementById(\'s1Season\').value;\n  const sel=document.getElementById(\'s1Crop\');\n  sel.innerHTML=\'\';\n  (allCrops[season]||[]).forEach(c=>{\n    const o=document.createElement(\'option\');\n    o.value=c.id; o.textContent=c.name;\n    sel.appendChild(o);\n  });\n}\nupdateS1Crops();\n\nfunction renderS1(){\n  const season=document.getElementById(\'s1Season\').value;\n  const cropId=document.getElementById(\'s1Crop\').value;\n  const cropName=nice(cropId);\n  const trend=(overall[season]&&overall[season][cropId]&&overall[season][cropId].trend)||[];\n  if(!trend.length){\n    document.getElementById(\'s1Map\').innerHTML=\'No trend data for <b>\'+season+\'</b> / <b>\'+cropName+\'</b>\';\n    Plotly.newPlot(\'s1Chart\',[],{title:\'No data\'},{responsive:true});\n    document.getElementById(\'s1Table\').innerHTML=\'\';\n    return;\n  }\n  document.getElementById(\'s1Map\').innerHTML=\'Crop <b>\'+cropName+\'</b> | Season <b>\'+season+\'</b> | Showing <b>ALL years</b> (original year format)\';\n  document.getElementById(\'s1Title\').textContent=season+\' — \'+cropName+\' across all years (Bar Chart)\';\n  const years = trend.map(t=>t.Year);\n  const areas = trend.map(t=>t.Area);\n  const pcts  = trend.map(t=>t.Pct);\n  const barColor = season===\'Kharif\' ? \'#DDA83A\' : \'#3E789A\';\n  Plotly.newPlot(\'s1Chart\',[\n    {x:years,y:areas,name:\'Area (lakh hectare scale)\',type:\'bar\',marker:{color:barColor},text:areas.map(a=>fmt(a)),textposition:\'outside\',hovertemplate:\'<b>%{x}</b><br>Area: %{y:,.0f} ha<extra></extra>\',yaxis:\'y\'},\n    {x:years,y:pcts,name:\'Percentage (%)\',type:\'bar\',marker:{color:season===\'Kharif\'?\'#F3D48B\':\'#9CC3D8\'},text:pcts.map(p=>p.toFixed(1)+\'%\'),textposition:\'outside\',hovertemplate:\'<b>%{x}</b><br>Share: %{y:.2f}%<extra></extra>\',yaxis:\'y2\'}\n  ],{\n    barmode:\'group\',\n    title:{text:cropName+\' — Area & Percentage by Year\',font:{size:14}},\n    xaxis:{title:{text:\'Year (\'+season+\' original format)\',font:{size:13}},type:\'category\'},\n    yaxis:{title:{text:\'Area (hectares)\',font:{size:13}},tickformat:\',.0f\'},\n    yaxis2:{title:{text:\'Percentage Share (%)\',font:{size:13}},overlaying:\'y\',side:\'right\',range:[0,Math.max(5,Math.max.apply(null,pcts)*1.4)]},\n    legend:{orientation:\'h\',y:1.14},\n    margin:{t:60,b:70,l:80,r:70},\n    bargap:0.25\n  },{responsive:true});\n  let tbl=\'<table><thead><tr><th>Crop Name</th><th>Year</th><th>Area (ha)</th><th>Percentage (%)</th><th>YoY Dev (pp)</th></tr></thead><tbody>\';\n  trend.forEach(t=>{\n    const cls=t.Dev==null?\'\':(t.Dev>=0?\'dev-pos\':\'dev-neg\');\n    tbl+=\'<tr><td>\'+cropName+\'</td><td>\'+t.Year+\'</td><td>\'+t.Area.toLocaleString(\'en-IN\')+\'</td><td><b>\'+t.Pct.toFixed(2)+\'%</b></td><td class="\'+cls+\'">\'+signed(t.Dev)+\'</td></tr>\';\n  });\n  tbl+=\'</tbody></table>\';\n  document.getElementById(\'s1Table\').innerHTML=tbl;\n}\n\nfunction renderS2(){\n  const pairId=document.getElementById(\'s2Year\').value;\n  const pair=pairs.find(p=>p.pair_id===pairId);\n  const k=pair&&pair.kharif?pair.kharif:null;\n  const r=pair&&pair.rabi?pair.rabi:null;\n  let map=\'Comparison using original years: \';\n  if(k) map+=\'<b>Kharif \'+k.year_label+\'</b>\';\n  if(k&&r) map+=\' + \';\n  if(r) map+=\'<b>Rabi \'+r.year_label+\'</b>\';\n  if(k&&!r) map+=\' <span style="color:#c62828">(Rabi not available)</span>\';\n  document.getElementById(\'s2Map\').innerHTML=map;\n  document.getElementById(\'s2Title\').textContent=\'All Crops Area — Kharif \'+(k?k.year_label:\'-\')+\' | Rabi \'+(r?r.year_label:\'-\');\n  const traces=[];\n  if(k) traces.push({y:k.crops.map(c=>c.Display),x:k.crops.map(c=>c.Area),name:\'Kharif \'+k.year_label,type:\'bar\',orientation:\'h\',marker:{color:\'#DDA83A\'},text:k.crops.map(c=>fmt(c.Area)),textposition:\'outside\',cliponaxis:false});\n  if(r) traces.push({y:r.crops.map(c=>c.Display),x:r.crops.map(c=>c.Area),name:\'Rabi \'+r.year_label,type:\'bar\',orientation:\'h\',marker:{color:\'#3E789A\'},text:r.crops.map(c=>fmt(c.Area)),textposition:\'outside\',cliponaxis:false});\n  Plotly.newPlot(\'s2Chart\',traces,{barmode:\'group\',xaxis:{title:\'Area (hectares)\'},yaxis:{title:\'Crop Name\',automargin:true},legend:{orientation:\'h\',y:1.12},margin:{t:40,b:40,l:150,r:50}},{responsive:true});\n  let html=\'<table><thead><tr><th>Season</th><th>Year</th><th>Crop</th><th>Area</th></tr></thead><tbody>\';\n  if(k){k.crops.forEach(c=>{html+=\'<tr><td class="kharif">Kharif</td><td>\'+k.year_label+\'</td><td>\'+c.Display+\'</td><td>\'+fmt(c.Area)+\'</td></tr>\';});}\n  if(r){r.crops.forEach(c=>{html+=\'<tr><td class="rabi">Rabi</td><td>\'+r.year_label+\'</td><td>\'+c.Display+\'</td><td>\'+fmt(c.Area)+\'</td></tr>\';});}\n  html+=\'</tbody></table>\';\n  document.getElementById(\'s2Table\').innerHTML=html;\n}\n\nfunction renderCmpChart(divId, titleId, thisBlock, lastBlock, season){\n  const elTitle=document.getElementById(titleId);\n  if(!thisBlock){\n    elTitle.textContent=season+\' — no data\';\n    Plotly.newPlot(divId,[],{title:\'No \'+season+\' data\',margin:{t:40}},{responsive:true,displayModeBar:false});\n    return;\n  }\n  const prevMap={};\n  if(lastBlock) lastBlock.crops.forEach(c=>{prevMap[c.Crop]=c.Pct;});\n  const dark=season===\'Kharif\'?\'#DDA83A\':\'#3E789A\';\n  const light=season===\'Kharif\'?\'#F0D9A6\':\'#B7D3E2\';\n  elTitle.textContent=season+\' \'+thisBlock.year_label+(lastBlock?\' vs \'+lastBlock.year_label:\' (no previous year)\');\n  Plotly.newPlot(divId,[\n    {\n      y:thisBlock.crops.map(c=>c.Display),\n      x:thisBlock.crops.map(c=>prevMap[c.Crop]!=null?prevMap[c.Crop]:null),\n      name:\'Last year \'+(lastBlock?lastBlock.year_label:\'N/A\'),\n      type:\'bar\',orientation:\'h\',marker:{color:light},\n      text:thisBlock.crops.map(c=>prevMap[c.Crop]!=null?prevMap[c.Crop].toFixed(1)+\'%\':\'\'),\n      textposition:\'outside\',cliponaxis:false\n    },\n    {\n      y:thisBlock.crops.map(c=>c.Display),\n      x:thisBlock.crops.map(c=>c.Pct),\n      name:\'This year \'+thisBlock.year_label,\n      type:\'bar\',orientation:\'h\',marker:{color:dark},\n      text:thisBlock.crops.map(c=>c.Pct.toFixed(1)+\'% (\'+signed(c.Dev)+\')\'),\n      textposition:\'outside\',cliponaxis:false\n    }\n  ],{\n    barmode:\'group\',\n    xaxis:{title:\'Percentage Share (%)\',range:[0,55],automargin:true},\n    yaxis:{title:\'Crop Name\',automargin:true,tickfont:{size:12}},\n    legend:{orientation:\'h\',y:1.18,font:{size:11}},\n    margin:{t:50,b:50,l:140,r:70},\n    bargap:0.3\n  },{responsive:true,displayModeBar:false});\n}\n\nfunction renderS3(){\n  const pairId=document.getElementById(\'s3Year\').value;\n  const pair=pairs.find(p=>p.pair_id===pairId);\n  const k=pair&&pair.kharif?pair.kharif:null;\n  const r=pair&&pair.rabi?pair.rabi:null;\n  const pairIdx=pairs.findIndex(p=>p.pair_id===pairId);\n  const prevPair=pairIdx>0?pairs[pairIdx-1]:null;\n  const pk=prevPair&&prevPair.kharif?prevPair.kharif:null;\n  const pr=prevPair&&prevPair.rabi?prevPair.rabi:null;\n\n  let map=\'Original years: \';\n  if(k) map+=\'<b>Kharif \'+k.year_label+\'</b>\';\n  if(k&&r) map+=\' + \';\n  if(r) map+=\'<b>Rabi \'+r.year_label+\'</b>\';\n  document.getElementById(\'s3Map\').innerHTML=map;\n  document.getElementById(\'s3TitleK\').textContent=\'Kharif % — \'+(k?k.year_label:\'N/A\');\n  document.getElementById(\'s3TitleR\').textContent=\'Rabi % — \'+(r?r.year_label:\'N/A\');\n  document.getElementById(\'s3PctTitle\').textContent=\'% Share — Kharif \'+(k?k.year_label:\'-\')+\' | Rabi \'+(r?r.year_label:\'-\');\n\n  if(k){\n    Plotly.newPlot(\'s3PieK\',[{labels:k.crops.map(c=>c.Display),values:k.crops.map(c=>c.Pct),type:\'pie\',hole:0.42,textinfo:\'percent\',textposition:\'inside\',marker:{colors:[\'#1b5e20\',\'#DDA83A\',\'#43a047\',\'#66bb6a\',\'#F3D48B\',\'#F0D9A6\']}}],{margin:{t:10,b:10,l:10,r:10},showlegend:true,legend:{orientation:\'h\',y:-0.08,font:{size:11}}},{responsive:true,displayModeBar:false});\n  } else Plotly.newPlot(\'s3PieK\',[],{title:\'No Kharif data\'},{responsive:true,displayModeBar:false});\n  if(r){\n    Plotly.newPlot(\'s3PieR\',[{labels:r.crops.map(c=>c.Display),values:r.crops.map(c=>c.Pct),type:\'pie\',hole:0.42,textinfo:\'percent\',textposition:\'inside\',marker:{colors:[\'#e65100\',\'#3E789A\',\'#f57c00\',\'#ff9800\',\'#9CC3D8\']}}],{margin:{t:10,b:10,l:10,r:10},showlegend:true,legend:{orientation:\'h\',y:-0.08,font:{size:11}}},{responsive:true,displayModeBar:false});\n  } else Plotly.newPlot(\'s3PieR\',[],{title:\'No Rabi data\'},{responsive:true,displayModeBar:false});\n\n  const pctTraces=[];\n  if(k) pctTraces.push({y:k.crops.map(c=>c.Display),x:k.crops.map(c=>c.Pct),name:\'Kharif \'+k.year_label,type:\'bar\',orientation:\'h\',marker:{color:\'#DDA83A\'},text:k.crops.map(c=>c.Pct.toFixed(1)+\'%\'),textposition:\'outside\',cliponaxis:false});\n  if(r) pctTraces.push({y:r.crops.map(c=>c.Display),x:r.crops.map(c=>c.Pct),name:\'Rabi \'+r.year_label,type:\'bar\',orientation:\'h\',marker:{color:\'#3E789A\'},text:r.crops.map(c=>c.Pct.toFixed(1)+\'%\'),textposition:\'outside\',cliponaxis:false});\n  Plotly.newPlot(\'s3Pct\',pctTraces,{barmode:\'group\',xaxis:{title:\'Percentage Share (%)\',automargin:true},yaxis:{title:\'Crop Name\',automargin:true,tickfont:{size:12}},legend:{orientation:\'h\',y:1.15,font:{size:11}},margin:{t:50,b:50,l:160,r:50},bargap:0.3},{responsive:true});\n\n  renderCmpChart(\'s3DevK\',\'s3DevTitleK\',k,pk,\'Kharif\');\n  renderCmpChart(\'s3DevR\',\'s3DevTitleR\',r,pr,\'Rabi\');\n  document.getElementById(\'s3DevTitle\').textContent=\'Last Year vs This Year — Kharif \'+(k?k.year_label:\'-\')+(pk?\' (vs \'+pk.year_label+\')\':\'\')+\' | Rabi \'+(r?r.year_label:\'-\')+(pr?\' (vs \'+pr.year_label+\')\':\'\');\n\n  const prevK={}; if(pk) pk.crops.forEach(c=>prevK[c.Crop]=c.Pct);\n  const prevR={}; if(pr) pr.crops.forEach(c=>prevR[c.Crop]=c.Pct);\n  let html=\'<table><thead><tr><th>Season</th><th>Year</th><th>Crop</th><th>Area</th><th>This Year %</th><th>Last Year %</th><th>YoY Dev (pp)</th></tr></thead><tbody>\';\n  if(k){k.crops.forEach(c=>{const cls=c.Dev==null?\'\':(c.Dev>=0?\'dev-pos\':\'dev-neg\'); const ly=prevK[c.Crop]!=null?prevK[c.Crop].toFixed(2)+\'%\':\'—\'; html+=\'<tr><td class="kharif">Kharif</td><td>\'+k.year_label+\'</td><td>\'+c.Display+\'</td><td>\'+fmt(c.Area)+\'</td><td><b>\'+c.Pct.toFixed(2)+\'%</b></td><td>\'+ly+\'</td><td class="\'+cls+\'">\'+signed(c.Dev)+\'</td></tr>\';});}\n  if(r){r.crops.forEach(c=>{const cls=c.Dev==null?\'\':(c.Dev>=0?\'dev-pos\':\'dev-neg\'); const ly=prevR[c.Crop]!=null?prevR[c.Crop].toFixed(2)+\'%\':\'—\'; html+=\'<tr><td class="rabi">Rabi</td><td>\'+r.year_label+\'</td><td>\'+c.Display+\'</td><td>\'+fmt(c.Area)+\'</td><td><b>\'+c.Pct.toFixed(2)+\'%</b></td><td>\'+ly+\'</td><td class="\'+cls+\'">\'+signed(c.Dev)+\'</td></tr>\';});}\n  html+=\'</tbody></table>\';\n  document.getElementById(\'s3Table\').innerHTML=html;\n}\n\nfunction latestBlocks(seasonKey){\n  const list=[];\n  pairs.forEach(p=>{ if(p[seasonKey]) list.push(p[seasonKey]); });\n  const thisB=list.length?list[list.length-1]:null;\n  const lastB=list.length>1?list[list.length-2]:null;\n  return {thisB,lastB};\n}\n\nfunction renderS4(){\n  const kCrops=Object.keys(overall.Kharif||{});\n  const rCrops=Object.keys(overall.Rabi||{});\n  Plotly.newPlot(\'s4Chart\',[\n    {y:kCrops.map(nice),x:kCrops.map(c=>overall.Kharif[c].net),name:\'Kharif Net\',type:\'bar\',orientation:\'h\',marker:{color:kCrops.map(c=>overall.Kharif[c].net>=0?\'#DDA83A\':\'#B54232\')},text:kCrops.map(c=>signed(overall.Kharif[c].net)+\' pp\'),textposition:\'outside\',cliponaxis:false},\n    {y:rCrops.map(nice),x:rCrops.map(c=>overall.Rabi[c].net),name:\'Rabi Net\',type:\'bar\',orientation:\'h\',marker:{color:rCrops.map(c=>overall.Rabi[c].net>=0?\'#3E789A\':\'#B54232\')},text:rCrops.map(c=>signed(overall.Rabi[c].net)+\' pp\'),textposition:\'outside\',cliponaxis:false}\n  ],{barmode:\'group\',title:{text:\'Net Deviation all years (+ increase, - decrease)\',font:{size:14}},xaxis:{title:\'Net change (pp)\',zeroline:true,zerolinewidth:2,zerolinecolor:\'#0B1930\'},yaxis:{title:\'Crop Name\',automargin:true},legend:{orientation:\'h\',y:1.12},margin:{t:50,b:40,l:150,r:60}},{responsive:true});\n\n  // Last year vs this year using LATEST years (no dropdown)\n  const kLat=latestBlocks(\'kharif\');\n  const rLat=latestBlocks(\'rabi\');\n  renderCmpChart(\'s4DevK\',\'s4DevTitleK\',kLat.thisB,kLat.lastB,\'Kharif\');\n  renderCmpChart(\'s4DevR\',\'s4DevTitleR\',rLat.thisB,rLat.lastB,\'Rabi\');\n  document.getElementById(\'s4CmpTitle\').textContent=\n    \'Last Year vs This Year — Kharif \'+(kLat.thisB?kLat.thisB.year_label:\'-\')+(kLat.lastB?\' (vs \'+kLat.lastB.year_label+\')\':\'\')+\n    \' | Rabi \'+(rLat.thisB?rLat.thisB.year_label:\'-\')+(rLat.lastB?\' (vs \'+rLat.lastB.year_label+\')\':\'\')+\n    \' — dropdown independent\';\n\n  const prevK={}; if(kLat.lastB) kLat.lastB.crops.forEach(c=>prevK[c.Crop]=c.Pct);\n  const prevR={}; if(rLat.lastB) rLat.lastB.crops.forEach(c=>prevR[c.Crop]=c.Pct);\n  let cmp=\'<table><thead><tr><th>Season</th><th>Year</th><th>Crop</th><th>This Year %</th><th>Last Year %</th><th>YoY Dev (pp)</th></tr></thead><tbody>\';\n  if(kLat.thisB){kLat.thisB.crops.forEach(c=>{const cls=c.Dev==null?\'\':(c.Dev>=0?\'dev-pos\':\'dev-neg\'); const ly=prevK[c.Crop]!=null?prevK[c.Crop].toFixed(2)+\'%\':\'—\'; cmp+=\'<tr><td class="kharif">Kharif</td><td>\'+kLat.thisB.year_label+\'</td><td>\'+c.Display+\'</td><td><b>\'+c.Pct.toFixed(2)+\'%</b></td><td>\'+ly+\'</td><td class="\'+cls+\'">\'+signed(c.Dev)+\'</td></tr>\';});}\n  if(rLat.thisB){rLat.thisB.crops.forEach(c=>{const cls=c.Dev==null?\'\':(c.Dev>=0?\'dev-pos\':\'dev-neg\'); const ly=prevR[c.Crop]!=null?prevR[c.Crop].toFixed(2)+\'%\':\'—\'; cmp+=\'<tr><td class="rabi">Rabi</td><td>\'+rLat.thisB.year_label+\'</td><td>\'+c.Display+\'</td><td><b>\'+c.Pct.toFixed(2)+\'%</b></td><td>\'+ly+\'</td><td class="\'+cls+\'">\'+signed(c.Dev)+\'</td></tr>\';});}\n  cmp+=\'</tbody></table>\';\n  document.getElementById(\'s4CmpTable\').innerHTML=cmp;\n\n  function fill(id,obj,crops){\n    const tb=document.querySelector(\'#\'+id+\' tbody\'); tb.innerHTML=\'\';\n    crops.forEach(c=>{\n      const o=obj[c]; const nc=o.net>=0?\'dev-pos\':\'dev-neg\';\n      const tr=document.createElement(\'tr\');\n      tr.innerHTML=\'<td>\'+nice(c)+\'</td><td class="\'+nc+\'">\'+signed(o.net)+\'</td><td><span class="badge badge-up">\'+o.max_up_year+\'</span></td><td class="dev-pos">\'+signed(o.max_up)+\'</td><td><span class="badge badge-down">\'+o.max_down_year+\'</span></td><td class="dev-neg">\'+signed(o.max_down)+\'</td>\';\n      tb.appendChild(tr);\n    });\n  }\n  fill(\'s4TableK\', overall.Kharif, kCrops);\n  fill(\'s4TableR\', overall.Rabi, rCrops);\n}\n\nrenderS1();\n</script>\n</body>\n</html>\n'

# Crop names shown in the "Crop name" field - the list depends on the season
# (defined here, before first use below, to avoid a NameError / used-before-
# definition warning; the module-level aliases further down just point at
# these same lists so nothing else needs to change).
KHARIF_CROPS = [
    "Paddy",
    "Cotton + Tur",
    "Soybean + Tur",
    "Soybean + Short Duration Pulses",
    "Maize + Bajra + Jowar",
    "Other Kharif Crops",
    "Total Kharif Crops",
]
RABI_CROPS = [
    "Rabi Jowar",
    "Wheat",
    "Gram",
    "Other Rabi Crops",
    "Total Rabi Crops",
]

# Individual (non-"Total ...") crops used to build the crop-pattern maps,
# and their short display labels for compact chart legends.
CROP_PATTERN_KHARIF_CROPS = KHARIF_CROPS[:6]
CROP_PATTERN_RABI_CROPS = RABI_CROPS[:4]
CROP_SHORT_NAMES = {
    "Paddy": "Paddy",
    "Cotton + Tur": "Cotton+Tur",
    "Soybean + Tur": "Soybean+Tur",
    "Soybean + Short Duration Pulses": "Soybean+SDP",
    "Maize + Bajra + Jowar": "Maize+Bajra+Jowar",
    "Other Kharif Crops": "Other Kharif",
    "Rabi Jowar": "Rabi Jowar",
    "Wheat": "Wheat",
    "Gram": "Gram",
    "Other Rabi Crops": "Other Rabi",
}


def _crop_pattern_season_block(division, district, tehsil, circle, query_year, season_name, crop_list, year_label):
    """One year's crop-area / % share block for the crop-pattern maps,
    pulled straight from the database (via the same get_crop_record /
    get_crop_value helpers the record book uses). Returns None when
    the database has no row at all for this exact selection + year."""
    record = get_crop_record(division, district, tehsil, circle, query_year, season_name)
    if record is None:
        return None
    crops = []
    total = 0.0
    for crop_name in crop_list:
        value = get_crop_value(record, crop_name)
        value = float(value) if value is not None else 0.0
        crops.append({"Crop": crop_name, "Display": CROP_SHORT_NAMES.get(crop_name, crop_name), "Area": value})
        total += value
    for c in crops:
        c["Pct"] = round((c["Area"] / total) * 100, 2) if total else 0.0
    return {"total": round(total, 2), "year_label": year_label, "crops": crops}


def _crop_pattern_attach_dev(blocks):
    """Adds year-over-year Dev (percentage-point change vs the previous
    available year, per crop) to every crop dict, in place."""
    prev_pct = {}
    for block in blocks:
        if block is None:
            continue
        for c in block["crops"]:
            prev = prev_pct.get(c["Crop"])
            c["Dev"] = round(c["Pct"] - prev, 2) if prev is not None else None
        for c in block["crops"]:
            prev_pct[c["Crop"]] = c["Pct"]


def _crop_pattern_overall(blocks, crop_list):
    """Net change / best year / worst year / full trend per crop, built
    from the (already Dev-tagged) season blocks for one season."""
    result = {}
    for crop_name in crop_list:
        trend = []
        first_pct = last_pct = None
        max_up = max_up_year = None
        max_down = max_down_year = None
        for block in blocks:
            if block is None:
                continue
            row = next((c for c in block["crops"] if c["Crop"] == crop_name), None)
            if row is None:
                continue
            trend.append({"Year": block["year_label"], "Area": row["Area"], "Pct": row["Pct"], "Dev": row["Dev"]})
            if first_pct is None:
                first_pct = row["Pct"]
            last_pct = row["Pct"]
            dev = row["Dev"]
            if dev is not None:
                if max_up is None or dev > max_up:
                    max_up, max_up_year = dev, block["year_label"]
                if max_down is None or dev < max_down:
                    max_down, max_down_year = dev, block["year_label"]
        net = round(last_pct - first_pct, 2) if (first_pct is not None and last_pct is not None) else 0.0
        result[crop_name] = {
            "net": net,
            "max_up_year": max_up_year or "-",
            "max_up": max_up if max_up is not None else 0.0,
            "max_down_year": max_down_year or "-",
            "max_down": max_down if max_down is not None else 0.0,
            "trend": trend,
        }
    return result


@st.cache_data(show_spinner=False)
def compute_crop_pattern_payload(division, district, tehsil, circle):
    """Build the crop-pattern-maps payload (pairs / overall / short_names /
    all_crops) live from the database for the selected Division / District /
    Tehsil / Circle, across every Kharif/Rabi year this app knows about.
    Returns None if none of the years have any matching row at all."""
    pairs = []
    for i, y in enumerate(YEARS):
        kharif = _crop_pattern_season_block(
            division, district, tehsil, circle, y, "Kharif", CROP_PATTERN_KHARIF_CROPS, str(y)
        )
        rabi = None
        if i < len(RABI_YEARS):
            rabi = _crop_pattern_season_block(
                division, district, tehsil, circle, RABI_YEARS[i], "Rabi", CROP_PATTERN_RABI_CROPS, RABI_YEARS[i]
            )
        pairs.append({"pair_id": str(y), "kharif": kharif, "rabi": rabi})

    kharif_blocks = [p["kharif"] for p in pairs]
    rabi_blocks = [p["rabi"] for p in pairs]
    if not any(kharif_blocks) and not any(rabi_blocks):
        return None

    _crop_pattern_attach_dev(kharif_blocks)
    _crop_pattern_attach_dev(rabi_blocks)

    overall = {
        "Kharif": _crop_pattern_overall(kharif_blocks, CROP_PATTERN_KHARIF_CROPS),
        "Rabi": _crop_pattern_overall(rabi_blocks, CROP_PATTERN_RABI_CROPS),
    }
    all_crops = {
        "Kharif": [{"id": c, "name": CROP_SHORT_NAMES.get(c, c)} for c in CROP_PATTERN_KHARIF_CROPS],
        "Rabi": [{"id": c, "name": CROP_SHORT_NAMES.get(c, c)} for c in CROP_PATTERN_RABI_CROPS],
    }
    return {"pairs": pairs, "overall": overall, "short_names": CROP_SHORT_NAMES, "all_crops": all_crops}


def build_crop_pattern_maps_html(payload: dict, location_label: str) -> str:
    """Fill the theme-matched crop-pattern-maps template with a live
    (the database-sourced) payload for one Division/District/Tehsil/Circle."""
    html_out = CROP_PATTERN_MAPS_TEMPLATE.replace("__PAYLOAD_JSON__", json.dumps(payload))
    html_out = html_out.replace("__LOCATION_LABEL__", html.escape(location_label))
    return html_out


# ---------------- TIMING SETTINGS (easy to change) -----------

SLIDE_SECONDS = 2              # dashboard slider: every image stays for 2 seconds
LOGIN_REDIRECT_SECONDS = 2.6   # how long the "Login successful" screen is shown


# ---- PAGE 3 : automatic image slider (below the top menu) ------------
# Illustrative images: they can be replaced with local MRSAC/project
# images or any other URL without changing the dashboard logic.
# Format: (image URL / file path, caption).  3 to 5 images work best.
SLIDER_IMAGES = [
    ("https://images.unsplash.com/photo-1728895604559-a4e16081504e?fm=jpg&q=60&w=3000&auto=format&fit=crop&ixlib=rb-4.1.0&ixid=M3wxMjA3fDB8MHxzZWFyY2h8M3x8cmljZSUyMGZhcm1pbmd8ZW58MHx8MHx8fDA%3D", "Farming across Maharashtra, Wheat"),
    ("https://static.vecteezy.com/system/resources/thumbnails/077/347/859/small/healthy-young-lettuce-plants-being-irrigated-with-water-drops-photo.jpg", "Water irrigation & monitoring"),
    ("https://static.vecteezy.com/system/resources/thumbnails/048/661/874/small_2x/green-corn-field-under-blue-sky-a-vibrant-green-corn-field-stretches-under-a-clear-blue-sky-the-young-corn-plants-stand-tall-basking-in-the-sunlight-video.jpg", "Agricultural Crop, Maize"),
    ("https://img.magnific.com/free-photo/tractor-field-ai-generated_268835-11230.jpg?semt=ais_hybrid&w=740&q=80", "Fields seen from the ground"),
    ("https://images.pexels.com/photos/29294526/pexels-photo-29294526.jpeg?cs=srgb&dl=pexels-madakar25-29294526.jpg&fm=jpg", "Farming"),
]
# (local paths in SLIDER_IMAGES are converted here; URLs stay unchanged)
# Each picture is saved once as a small JPEG in the assets folder (see _image_to_assets), so a link that
# dies later cannot empty the slider. Layers per slide: saved copy -> original link.
_SLIDES = [
    (_best_image(u, f"slide_{i + 1}.jpg", max_w=1280), str(u) if str(u).startswith("http") else "", caption)
    for i, (u, caption) in enumerate(SLIDER_IMAGES)
]

# ---- PAGE 1 : image on the RIGHT side of the blue (hero) section -----
# ---- PAGE 1 : satellite picture on the right (always shows) ----------
# 1) Esri "World Imagery" satellite view of Maharashtra (free, no key). It is downloaded ONCE on the
#    server and kept as assets/hero_satellite.jpg, so afterwards it works even without internet.
# 2) If that is not possible, the browser tries the same picture straight from the web.
# 3) The last layer is a satellite-style picture drawn inside the program (no download, cannot fail).
HERO_SAT_URL = ("https://services.arcgisonline.com/arcgis/rest/services/World_Imagery/MapServer/export"
                "?bbox=72.6,15.6,80.9,22.1&bboxSR=4326&imageSR=4326&size=1200,940&format=jpg&f=image")


HERO_PHOTO_URL = "https://cdn.mos.cms.futurecdn.net/ivDMoYPyqyUHYyiKjkAeK3.jpg"   # <- paste a new image link here


def _hero_satellite_image() -> str:
    return _image_to_assets(HERO_SAT_URL, "hero_satellite.jpg")


def _hero_satellite_svg() -> str:
    """A satellite-style farmland picture drawn in code (patchwork fields, irrigation circles, river,
    clouds). Used as the guaranteed last layer, so the hero image can never be empty."""
    import random
    rnd = random.Random(11)
    W, H, cols, rows = 1200, 800, 17, 11
    cw, ch = W / cols, H / rows
    pal = ["#2f5d2a", "#3f7a31", "#527f2b", "#6b8f2e", "#8a9a35", "#a39a3f", "#b79d4a", "#7a6a3a",
           "#5b4a2d", "#9a7b44", "#476b3a", "#35552c", "#c2a65a", "#6a7d2f"]
    pts = [[(c * cw + rnd.uniform(-.3, .3) * cw, r * ch + rnd.uniform(-.3, .3) * ch) for c in range(cols + 1)]
           for r in range(rows + 1)]
    parts = []
    for r in range(rows):
        for c in range(cols):
            q = [pts[r][c], pts[r][c + 1], pts[r + 1][c + 1], pts[r + 1][c]]
            d = "M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in q) + "Z"
            parts.append(f'<path d="{d}" fill="{rnd.choice(pal)}" fill-opacity="{rnd.uniform(.8, 1):.2f}"/>')
            if rnd.random() < .6:
                parts.append(f'<path d="{d}" fill="url(#f{rnd.randint(1, 3)})"/>')
    circles = "".join(
        f'<circle cx="{rnd.randint(120, 1080)}" cy="{rnd.randint(110, 700)}" r="{rnd.randint(38, 68)}" '
        'fill="#79c142" stroke="#2f6b25" stroke-width="2"/>' for _ in range(7))
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" preserveAspectRatio="xMidYMid slice">'
        '<defs>'
        '<pattern id="f1" width="7" height="7" patternUnits="userSpaceOnUse" patternTransform="rotate(18)"><rect width="7" height="3" fill="#000" fill-opacity=".14"/></pattern>'
        '<pattern id="f2" width="9" height="9" patternUnits="userSpaceOnUse" patternTransform="rotate(-32)"><rect width="9" height="4" fill="#fff" fill-opacity=".10"/></pattern>'
        '<pattern id="f3" width="5" height="5" patternUnits="userSpaceOnUse" patternTransform="rotate(76)"><rect width="5" height="2" fill="#000" fill-opacity=".10"/></pattern>'
        '<filter id="n"><feTurbulence type="fractalNoise" baseFrequency=".85" numOctaves="2" seed="4"/>'
        '<feColorMatrix values="0 0 0 0 .5  0 0 0 0 .5  0 0 0 0 .5  0 0 0 .55 -.12"/></filter>'
        '<filter id="b"><feGaussianBlur stdDeviation="26"/></filter>'
        '<radialGradient id="v" cx=".5" cy=".5" r=".75"><stop offset=".55" stop-color="#000" stop-opacity="0"/><stop offset="1" stop-color="#04101f" stop-opacity=".62"/></radialGradient>'
        '</defs>'
        f'<rect width="{W}" height="{H}" fill="#2c4d28"/>' + "".join(parts) + circles +
        '<path d="M-30,540 C200,430 330,660 570,545 S910,330 1240,430" fill="none" stroke="#1d4a5c" stroke-width="15" stroke-linecap="round"/>'
        '<path d="M-30,540 C200,430 330,660 570,545 S910,330 1240,430" fill="none" stroke="#4f93a6" stroke-width="5" stroke-linecap="round" stroke-opacity=".75"/>'
        '<ellipse cx="930" cy="610" rx="95" ry="44" fill="#1b4558" stroke="#4f93a6" stroke-width="3" stroke-opacity=".6"/>'
        '<g filter="url(#b)" fill="#fff" fill-opacity=".20"><ellipse cx="260" cy="170" rx="230" ry="60"/><ellipse cx="900" cy="130" rx="260" ry="55"/><ellipse cx="640" cy="690" rx="300" ry="50"/></g>'
        f'<rect width="{W}" height="{H}" filter="url(#n)" opacity=".5"/>'
        '<g stroke="#DDA83A" stroke-opacity=".16" stroke-width="1"><path d="M300,0V800M600,0V800M900,0V800M0,267H1200M0,533H1200" fill="none"/></g>'
        f'<rect width="{W}" height="{H}" fill="url(#v)"/></svg>'
    )
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode("utf-8")).decode()


_HERO_CUSTOM = Path(__file__).resolve().parent / "assets" / "hero_custom.jpg"     # your own file (optional)
HERO_PHOTO_LOCAL = image_src(str(_HERO_CUSTOM)) if _HERO_CUSTOM.is_file() else _image_to_assets(HERO_PHOTO_URL, "hero_photo.jpg", 1400)
HERO_SAT_LOCAL = _hero_satellite_image()
HERO_SAT_SVG = _hero_satellite_svg()
# order: your photo (saved copy) -> your photo (direct link) -> satellite (saved) -> satellite (direct) -> drawn picture
HERO_BG = ",".join(f"url('{u}')" for u in (HERO_PHOTO_LOCAL, HERO_PHOTO_URL, HERO_SAT_LOCAL, HERO_SAT_URL, HERO_SAT_SVG) if u) \
    + ",linear-gradient(135deg,#244A78,#132847)"

# ---- Page-to-page navigation URLs (used by the buttons / links) ------
#   ?go=login                 -> Page 2 (login)  /  Page 3 if already logged in
#   ?go=home                  -> Page 1 (landing page)
#   ?go=login&metric=NDVI     -> login, then open "Statistical Analysis"
# These are plain query-string links, so no extra web server is needed.

# Database now uses the SAME year pattern for Kharif and Rabi: 2019-20 ... 2025-26
YEARS = [f"{y}-{str(y + 1)[-2:]}" for y in range(2019, 2026)]
RABI_YEARS = YEARS          # kept so older references keep working

def years_for_season(season):
    """Year list for the selected season (Kharif and Rabi both: 2019-20 ... 2025-26)."""
    return YEARS


def crops_for_season(season):
    """Crop-name list for the selected season."""
    return RABI_CROPS if season == "Rabi" else KHARIF_CROPS


# ADDED: "nothing selected" options of the Season / Year / Crop fields.
# While they are left on these values the record book shows EVERYTHING
# (both seasons, all years, all crops) for each district / tehsil.
ALL_SEASONS = "All"
ALL_YEARS = "All Years"
ALL_CROPS = "All Crops"


def _rabi_year_label(y: int) -> str:
    """2024 -> '2024-25' (the Rabi year that starts in Kharif year y)."""
    return f"{y}-{str(y + 1)[-2:]}"


def _effective_filters(season_sel, year_sel, crop_sel):
    """Concrete Season / Year / Crop used by the existing book pages when
    the field is still on its 'All' option (same defaults as before:
    Kharif, latest year, first crop)."""
    season = season_sel
    if season == ALL_SEASONS:
        season = "Rabi" if crop_sel in RABI_CROPS else "Kharif"
    if year_sel == ALL_YEARS:
        year = years_for_season(season)[-1]
    elif year_sel in YEARS:
        year = year_sel
    else:
        lbl = _rabi_year_label(int(str(year_sel).split("-")[0]))
        year = lbl if lbl in YEARS else YEARS[-1]
    crop = crops_for_season(season)[0] if crop_sel == ALL_CROPS else crop_sel
    return season, year, crop


# ============================================================
# DATABASE INTEGRATION  (PostgreSQL database, module: db.py)
# ------------------------------------------------------------
# the database holds the real MRSAC crop-area records.
# db.py handles ingestion from data.csv, connection, and queries.
# ============================================================

import db
import jarvis_llm as jarvis      # JARVIS powered by Groq (Llama) + the PostgreSQL tools in jarvis_llm.py

# Auto-initialize database from data.csv if missing or invalid
db.init_db(force=False)

CROP_DB_COLUMN = db.CROP_DB_COLUMN
HECTARE_TO_ACRE = 2.47   # 1 hectare = 2.47 acre (record book + page-3 map)


def _inr(v):
    """Whole number (rounded, nothing after the point) in Indian grouping: 2575300 -> 25,75,300"""
    n = int(round(float(v)))
    sign = "-" if n < 0 else ""
    d = str(abs(n))
    if len(d) > 3:
        head, tail = d[:-3], d[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        d = ",".join(parts) + "," + tail
    return sign + d


def get_db_connection():
    """Get thread-safe connection to the database."""
    return db.get_connection(readonly=True)


def db_available() -> bool:
    """Check if the database is available and valid."""
    return db.is_db_valid()


@st.cache_data(show_spinner=False)
def load_location_tree_from_db():
    """Build Division -> District -> Tehsil -> [Circle, ...] straight from the database."""
    return db.get_location_tree()


@st.cache_data(show_spinner=False)
def get_crop_record(division, district, tehsil, circle, year, season):
    """Look up the real crop_records row for this exact selection."""
    return db.get_crop_record(division, district, tehsil, circle, year, season)


def get_crop_value(record, crop_name):
    """Pull the value for the selected crop out of a crop_records row dict."""
    if not record:
        return None
    column = CROP_DB_COLUMN.get(crop_name)
    if not column:
        return None
    value = record.get(column)
    return float(value) if value is not None else None


def _clean_select(value, placeholder):
    """Turn a Streamlit selectbox value back into None when it is still the
    placeholder ("Select division", "Select district", ...)."""
    if not value or value == placeholder:
        return None
    return value


@st.cache_data(show_spinner=False)
def get_crop_area(division, district, tehsil, circle, year, season, crop):
    """Real crop-area figure (hectare) for the selection from the database."""
    return db.get_crop_area(division, district, tehsil, circle, year, season, crop)


# ------------------------ PAGE CSS ---------------------------

st.markdown(
    f"""
    <style>
    @import url('https://fonts.googleapis.com/css2?family=Space+Grotesk:wght@400;500;600;700&family=Inter:wght@400;500;600&family=Baloo+2:wght@700;800&display=swap');

    :root {{
        --yt-navy:{COLORS["navy"]};
        --yt-navy2:{COLORS["navy2"]};
        --yt-blue:{COLORS["blue"]};
        --yt-gold:{COLORS["gold"]};
        --yt-gold2:{COLORS["gold2"]};
        --yt-cream:{COLORS["cream"]};
        --yt-paper:{COLORS["paper"]};
        --yt-ink:{COLORS["ink"]};
        --yt-muted:{COLORS["muted"]};
        --yt-sage:{COLORS["sage"]};
        --yt-water:{COLORS["water"]};
        --yt-danger:{COLORS["danger"]};
        --yt-line:{COLORS["line"]};
        /* side padding of normal page content; full-width bars cancel it */
        --pad:2.2rem;
    }}

    html, body, [class*="css"] {{
        font-family:'Inter',sans-serif;
    }}

    .stApp {{
        background:var(--yt-cream);
        color:var(--yt-ink);
    }}

    /* hide Streamlit's own chrome so the app uses the whole browser page */
    #MainMenu, footer, header,
    [data-testid="stHeader"],
    [data-testid="stToolbar"],
    [data-testid="stDecoration"],
    [data-testid="stStatusWidget"] {{
        display:none !important;
    }}

    /* style-only markdown blocks must not create empty gaps */
    .element-container:has(style),
    [data-testid="stElementContainer"]:has(style) {{
        display:none !important;
    }}

    /* full-width bars must not be clipped by Streamlit's element wrapper */
    .element-container:has(.fullbleed),
    [data-testid="stElementContainer"]:has(.fullbleed) {{
        overflow:visible !important;
    }}

    /* Streamlit pulls markdown blocks up by 1rem; keep full-width bars exact */
    [data-testid="stMarkdownContainer"]:has(> .fullbleed) {{
        margin-bottom:0 !important;
    }}

    [data-testid="stAppViewContainer"] > .main {{
        padding-top:0;
    }}

    [data-testid="stMain"], .main {{
        overflow-x:hidden;
    }}

    /* FULL BROWSER WIDTH: no max-width, no white side margins */
    .block-container,
    [data-testid="stMainBlockContainer"] {{
        max-width:100% !important;
        padding:0 var(--pad) 0 var(--pad) !important;
    }}

    /* Streamlit buttons */
    div.stButton > button {{
        border-radius:999px;
        border:1px solid var(--yt-gold);
        background:var(--yt-gold);
        color:var(--yt-navy);
        font-weight:700;
        padding:.65rem 1.4rem;
        transition:.2s;
    }}
    div.stButton > button:hover {{
        background:var(--yt-gold2);
        border-color:var(--yt-gold2);
        color:#fff;
        transform:translateY(-1px);
    }}

    /* Inputs */
    div[data-baseweb="select"] > div,
    div[data-baseweb="input"] > div {{
        border-radius:12px !important;
        border-color:var(--yt-line) !important;
        background:#fff !important;
    }}

    .top-strip {{
        background:var(--yt-navy);
        color:#cbd5e5;
        padding:7px max(var(--pad),1.4rem);
        font-size:.78rem;
        display:flex;
        justify-content:space-between;
        gap:12px;
    }}

    .brand-bar {{
        background:var(--yt-paper);
        border-bottom:1px solid var(--yt-line);
        padding:14px max(var(--pad),1.4rem);
        display:flex;
        align-items:center;
        justify-content:space-between;
        gap:18px;
        box-shadow:0 10px 28px rgba(11,25,48,.06);
        position:relative;
        z-index:2;
    }}

    .brand-left {{
        display:flex;
        align-items:center;
        gap:15px;
    }}

    .brand-icon {{
        width:52px;height:52px;
        flex:none;
        border-radius:14px;
        background:linear-gradient(145deg,var(--yt-navy2),#07111f);
        color:var(--yt-gold);
        display:flex;align-items:center;justify-content:center;
        font-family:'Space Grotesk',sans-serif;
        font-weight:800;
        letter-spacing:.04em;
    }}

    .brand-title {{
        font-family:'Space Grotesk',sans-serif;
        color:var(--yt-navy);
        font-size:1.05rem;
        font-weight:800;
    }}

    .brand-sub {{
        color:var(--yt-muted);
        font-size:.72rem;
    }}

    /* ---------- PAGE 1 : blue hero section ---------- */
    .hero {{
        background:
          radial-gradient(circle at 78% 18%, rgba(64,120,154,.55), transparent 32%),
          linear-gradient(135deg,var(--yt-navy),#091527 75%);
        border-radius:0;
        padding:58px max(var(--pad),1.6rem) 46px;
        color:#f7f2e7;
        position:relative;
        overflow:hidden;
    }}

    .hero:after {{
        content:"";
        position:absolute;
        inset:0;
        background-image:
          linear-gradient(rgba(221,168,58,.08) 1px,transparent 1px),
          linear-gradient(90deg,rgba(221,168,58,.08) 1px,transparent 1px);
        background-size:42px 42px;
        mask-image:radial-gradient(circle at 78% 40%,black,transparent 62%);
        pointer-events:none;
    }}

    .eyebrow {{
        display:inline-block;
        padding:6px 13px;
        border:1px solid rgba(221,168,58,.45);
        border-radius:999px;
        color:var(--yt-gold);
        background:rgba(221,168,58,.08);
        font-size:.76rem;
        font-weight:700;
        letter-spacing:.05em;
    }}

    .hero-title {{
        font-family:'Space Grotesk',sans-serif;
        font-size:clamp(2.1rem,3.9vw,3.8rem);
        line-height:1.05;
        font-weight:700;
        margin:22px 0 18px;
    }}

    .hero-title span {{ color:var(--yt-gold); }}

    .hero-text {{
        color:#c9d3e2;
        max-width:520px;
        line-height:1.7;
        font-size:1rem;
    }}

    .stat-num {{
        font-family:'Space Grotesk',sans-serif;
        font-weight:800;
        font-size:1.55rem;
        line-height:1.1;
        color:var(--yt-gold);
    }}
    .stat-label {{
        color:#c3cee0;
        font-size:.76rem;
        margin-top:2px;
    }}

    .section-card {{
        background:var(--yt-paper);
        border:1px solid var(--yt-line);
        border-radius:20px;
        padding:28px;
        box-shadow:0 12px 30px rgba(11,25,48,.05);
        height:100%;
    }}

    .section-label {{
        color:var(--yt-gold2);
        font-size:.75rem;
        font-weight:800;
        letter-spacing:.05em;
    }}

    .section-title {{
        color:var(--yt-navy);
        font-family:'Space Grotesk',sans-serif;
        font-size:1.65rem;
        font-weight:700;
        margin:7px 0 12px;
    }}

    .muted {{ color:var(--yt-muted); }}

    .feature-grid {{
        display:grid;
        grid-template-columns:repeat(2,minmax(0,1fr));
        gap:12px;
        height:100%;
    }}
    .feature-link {{
        display:block;
        color:inherit !important;
        text-decoration:none !important;
        height:100%;
    }}
    .feature {{
        background:#fff;
        border:1px solid var(--yt-line);
        border-radius:16px;
        padding:18px;
        min-height:0;
        height:100%;
        margin:0;
    }}

    .feature-icon {{
        width:42px;height:42px;border-radius:12px;
        display:flex;align-items:center;justify-content:center;
        background:rgba(100,138,104,.12);
        font-size:1.15rem;
        margin-bottom:10px;
    }}

    .feature h4 {{
        font-family:'Space Grotesk',sans-serif;
        color:var(--yt-navy);
        font-size:1rem;
        margin:0 0 6px;
    }}

    .partner {{
        margin-top:26px;
        background:linear-gradient(135deg,var(--yt-navy),var(--yt-navy2));
        border-radius:22px;
        padding:25px 30px;
        color:#f7f2e7;
    }}

    /* footer (full width) */
    .footer {{
        border-top:1px solid var(--yt-line);
        margin-top:30px;
        padding:20px max(var(--pad),1.4rem);
        background:var(--yt-paper);
        color:var(--yt-muted);
        font-size:.78rem;
        display:flex;
        justify-content:space-between;
        align-items:center;
        gap:16px;
    }}

    .footer-text {{
        display:flex;
        flex-wrap:wrap;
        gap:6px 30px;
    }}

    /* LOGIN */
    .login-left {{
        background:
          radial-gradient(circle at 20% 15%, rgba(221,168,58,.18), transparent 35%),
          linear-gradient(150deg,var(--yt-navy),#081222);
        min-height:max(520px, calc(100vh - 176px));
        padding:60px 45px;
        color:#f7f2e7;
        display:flex;
        flex-direction:column;
        justify-content:center;
        align-items:center;
        text-align:center;
    }}

    .login-logo {{
        width:250px;height:auto;
        object-fit:contain;
        background:transparent;
        filter:drop-shadow(0 18px 28px rgba(0,0,0,.35));
        margin-bottom:28px;
    }}

    .mrsac-name {{
        font-family:'Space Grotesk',sans-serif;
        font-size:1.32rem;
        line-height:1.55;
        font-weight:800;
        max-width:430px;
        text-align:center;
    }}

    .mrsac-city {{
        font-family:'Space Grotesk',sans-serif;
        font-size:1.55rem;
        font-weight:800;
        letter-spacing:.08em;
        color:var(--yt-gold);
        text-align:center;
        margin-top:6px;
    }}

    .login-partner-line {{
        position:absolute;
        right:28px;
        bottom:22px;
        max-width:min(430px,70%);
        color:#aebbd0;
        font-size:.78rem;
        line-height:1.55;
        text-align:right;
    }}

    /* right half of the login page (Streamlit container with key="loginform") */
    .st-key-loginform {{
        background:var(--yt-paper);
        min-height:max(520px, calc(100vh - 176px));
        padding:40px clamp(24px,7vw,110px);
        justify-content:center;
    }}

    .login-field-label {{
        color:var(--yt-muted);
        font-size:.76rem;
        font-weight:800;
        letter-spacing:.03em;
        margin:9px 0 5px;
    }}

    .login-button {{
        margin-top:15px;
    }}

    .status-success {{
        padding:18px 20px;
        border-radius:16px;
        background:rgba(100,138,104,.12);
        border:1px solid rgba(100,138,104,.28);
        color:#3e6845;
        text-align:center;
        font-weight:700;
    }}

    .status-error {{
        padding:18px 20px;
        border-radius:16px;
        background:rgba(181,66,50,.10);
        border:1px solid rgba(181,66,50,.25);
        color:var(--yt-danger);
        text-align:center;
        font-weight:700;
    }}

    /* DASHBOARD */
    .dash-hero {{
        background:linear-gradient(135deg,var(--yt-navy),#132A48);
        color:#f8f3e8;
        border-radius:24px;
        padding:28px 30px;
        box-shadow:0 20px 42px rgba(11,25,48,.16);
    }}

    .dash-title {{
        font-family:'Space Grotesk',sans-serif;
        font-size:1.9rem;
        font-weight:800;
        margin:0 0 6px;
    }}

    .dash-sub {{
        color:#aebbd0;
        font-size:.86rem;
        line-height:1.6;
    }}

    .filter-card {{
        background:var(--yt-paper);
        border:1px solid var(--yt-line);
        border-radius:20px;
        padding:22px 24px 8px;
        box-shadow:0 16px 35px rgba(11,25,48,.07);
        margin-top:-18px;
        position:relative;
        z-index:2;
    }}

    .filter-title {{
        color:var(--yt-gold2);
        font-size:.76rem;
        font-weight:800;
        letter-spacing:.05em;
        margin-bottom:7px;
    }}

    .book-cover {{
        background:
          linear-gradient(145deg,rgba(221,168,58,.08),transparent 45%),
          linear-gradient(135deg,var(--yt-navy),#081222);
        color:#f8f3e8;
        border-radius:12px 22px 22px 12px;
        padding:55px 45px;
        min-height:340px;
        text-align:center;
        border-left:12px solid var(--yt-gold2);
        box-shadow:0 28px 50px rgba(11,25,48,.24);
        position:relative;
        overflow:hidden;
    }}

    .book-cover:after {{
        content:"";
        position:absolute;
        width:260px;height:260px;
        right:-110px;top:-100px;
        border:1px solid rgba(221,168,58,.24);
        border-radius:50%;
        box-shadow:0 0 0 35px rgba(221,168,58,.04),0 0 0 70px rgba(221,168,58,.025);
    }}

    .book-title {{
        font-family:'Space Grotesk',sans-serif;
        font-size:1.45rem;
        font-weight:800;
        margin:14px 0 7px;
    }}

    .book-pages {{
        background:#fffdf7;
        border:1px solid var(--yt-line);
        border-left:12px solid var(--yt-gold2);
        border-radius:12px 22px 22px 12px;
        padding:25px;
        box-shadow:0 22px 45px rgba(11,25,48,.13);
    }}

    .kpi {{
        background:var(--yt-paper);
        border:1px solid var(--yt-line);
        border-radius:16px;
        padding:18px;
        min-height:118px;
    }}
    .kpi-label {{ color:var(--yt-muted); font-size:.72rem; }}
    .kpi-value {{
        color:var(--yt-navy);
        font-family:'Space Grotesk',sans-serif;
        font-size:1.55rem;
        font-weight:800;
        margin-top:7px;
    }}
    .kpi-delta {{ color:var(--yt-sage); font-size:.73rem; margin-top:3px; }}

    .data-panel {{
        background:var(--yt-paper);
        border:1px solid var(--yt-line);
        border-radius:18px;
        padding:22px;
        height:100%;
    }}

    .data-panel h3 {{
        font-family:'Space Grotesk',sans-serif;
        color:var(--yt-navy);
        font-size:1rem;
        font-weight:800;
        margin-bottom:12px;
    }}

    .mini-note {{
        color:var(--yt-muted);
        font-size:.74rem;
        line-height:1.5;
    }}

    /* JARVIS AI Assistant Styles */
    div[data-testid="stDialog"] div[role="dialog"] {{
        border-radius: 20px !important;
        border: 1px solid var(--yt-gold) !important;
        background: var(--yt-paper) !important;
        box-shadow: 0 24px 60px rgba(11, 25, 48, 0.35) !important;
    }}
    /* JARVIS chat look */
    div[data-testid="stDialog"] [data-testid="stChatMessage"] {{
        background: #FFFFFF;
        border: 1px solid var(--yt-line);
        border-left: 5px solid var(--yt-gold);
        border-radius: 14px;
        padding: 14px 18px;
        margin-bottom: 10px;
        font-size: 1rem;
        line-height: 1.6;
        box-shadow: 0 4px 14px rgba(11, 25, 48, 0.07);
    }}
    div[data-testid="stDialog"] [data-testid="stChatMessage"] h3 {{
        color: var(--yt-navy);
        font-weight: 800;
        margin: 0.2rem 0 0.4rem 0;
    }}
    div[data-testid="stDialog"] [data-testid="stChatMessage"] h4 {{
        color: var(--yt-navy2);
        font-weight: 700;
        margin: 0.9rem 0 0.3rem 0;
    }}
    div[data-testid="stDialog"] [data-testid="stChatMessage"] table {{
        border-collapse: collapse;
        width: 100%;
        font-size: 0.9rem;
    }}
    div[data-testid="stDialog"] [data-testid="stChatMessage"] thead th {{
        background: var(--yt-navy) !important;
        color: var(--yt-gold) !important;
        font-weight: 700;
    }}
    div[data-testid="stDialog"] [data-testid="stChatMessage"] tbody tr:nth-child(even) {{
        background: var(--yt-cream);
    }}
    div[data-testid="stDialog"] [data-testid="stChatInput"] > div:focus-within,
    div[data-testid="stDialog"] [data-testid="stChatInput"] div:focus-within {{
        border-color: var(--yt-gold) !important;
        box-shadow: 0 0 0 3px rgba(212, 160, 23, 0.28) !important;
    }}
    /* JARVIS real-chatbot look (gold theme) */
    div[data-testid="stDialog"] div[role="dialog"] {{
        background: linear-gradient(180deg, #FFFBF1 0%, var(--yt-paper) 100%) !important;
        border-radius: 24px !important;
        border: 2px solid var(--yt-gold) !important;
        box-shadow: 0 28px 70px rgba(11, 25, 48, 0.45), 0 0 0 6px rgba(221, 168, 58, 0.20) !important;
    }}
    [data-jv-title],
    div[data-testid="stDialog"] [data-testid="stDialogTitle"],
    div[data-testid="stDialog"] h2:not([data-testid="stChatMessage"] *) {{
        background: linear-gradient(135deg, #0B1930 0%, #244A78 65%, #3B6EA5 100%);
        border-bottom: 3px solid var(--yt-gold);
        color: var(--yt-gold) !important;
        font-weight: 800 !important;
        font-size: 1.05rem !important;
        letter-spacing: .01em;
        padding: 12px 18px !important;
        border-radius: 16px;
        box-shadow: 0 6px 16px rgba(11, 25, 48, 0.25);
    }}
    .jv-sub {{
        display: flex; align-items: center; gap: 9px;
        font-size: .82rem; color: #667180; margin: 2px 0 10px 0;
    }}
    .jv-dot {{
        width: 9px; height: 9px; border-radius: 50%; background: #2EBE6B; flex: none;
        box-shadow: 0 0 0 0 rgba(46, 190, 107, .55);
        animation: jvpulse 1.8s infinite;
    }}
    @keyframes jvpulse {{
        0% {{ box-shadow: 0 0 0 0 rgba(46, 190, 107, .55); }}
        70% {{ box-shadow: 0 0 0 8px rgba(46, 190, 107, 0); }}
        100% {{ box-shadow: 0 0 0 0 rgba(46, 190, 107, 0); }}
    }}
    div[data-testid="stDialog"] [data-testid="stChatMessage"] {{
        border-radius: 18px 18px 18px 6px;
        border: 1px solid #EADFC3;
        border-left: 1px solid #EADFC3;
        box-shadow: 0 2px 8px rgba(11, 25, 48, 0.06);
        padding: 12px 16px;
        animation: jvpop .18s ease-out;
    }}
    div[data-testid="stDialog"] [data-testid="stChatMessage"] h2 {{
        color: #B98220;
        font-size: 1.45rem;
        font-weight: 800;
        margin: 0.1rem 0 0.2rem 0;
        padding: 0;
    }}
    /* nothing is cut off: long text wraps, wide tables scroll inside the bubble */
    div[data-testid="stDialog"] [data-testid="stChatMessage"] {{
        min-width: 0; max-width: 100%; box-sizing: border-box; overflow-x: auto;
    }}
    div[data-testid="stDialog"] [data-testid="stChatMessageContent"] {{
        min-width: 0; max-width: 100%; overflow-wrap: anywhere; word-break: break-word;
    }}
    div[data-testid="stDialog"] [data-testid="stChatMessage"] table {{
        display: block; max-width: 100%; overflow-x: auto;
    }}
    .jv-name {{
        font-size: .7rem; font-weight: 800; letter-spacing: .08em; text-transform: uppercase;
        color: #B98220; margin: 0 0 3px 0;
    }}
    .jv-you {{ color: var(--yt-navy); text-align: right; }}
    /* close (X) button: clearly visible gold circle */
    div[data-testid="stDialog"] button[aria-label="Close" i] {{
        background: var(--yt-gold) !important;
        color: var(--yt-navy) !important;
        border-radius: 50% !important;
        width: 32px !important; height: 32px !important;
        box-shadow: 0 3px 10px rgba(0, 0, 0, .35);
        opacity: 1 !important;
        z-index: 5;
    }}
    div[data-testid="stDialog"] button[aria-label="Close" i] svg,
    div[data-testid="stDialog"] button[aria-label="Close" i] svg * {{
        color: var(--yt-navy) !important; fill: var(--yt-navy) !important; stroke: var(--yt-navy) !important;
    }}
    div[data-testid="stDialog"] button[aria-label="Close" i]:hover {{
        background: #FFFFFF !important; transform: rotate(90deg); transition: transform .2s;
    }}
    .st-key-jv_chat_box {{
        background: linear-gradient(180deg, #FFF8E6 0%, #FFFFFF 100%);
        border-radius: 18px;
        padding: 6px;
    }}
    @keyframes jvpop {{
        from {{ opacity: 0; transform: translateY(6px); }}
        to {{ opacity: 1; transform: none; }}
    }}
    div[data-testid="stDialog"] [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) {{
        flex-direction: row-reverse;
        width: fit-content;
        max-width: 88%;
        margin-left: auto;
        background: linear-gradient(135deg, #F6CC63, var(--yt-gold));
        border: none;
        border-radius: 18px 18px 6px 18px;
        color: var(--yt-navy);
    }}
    div[data-testid="stDialog"] [data-testid="stChatMessageAvatarUser"] {{
        background: var(--yt-navy) !important;
        color: var(--yt-gold) !important;
    }}
    div[data-testid="stDialog"] [data-testid="stChatInput"] {{
        border-radius: 999px !important;
        background: #FFFFFF !important;
        box-shadow: 0 4px 14px rgba(11, 25, 48, 0.10);
    }}
    div[data-testid="stDialog"] [data-testid="stChatInputSubmitButton"] {{
        background: var(--yt-gold) !important;
        color: var(--yt-navy) !important;
        border-radius: 50% !important;
    }}
    div[data-testid="stDialog"] .st-key-clear_chat_btn button,
    div[data-testid="stDialog"] .st-key-sa_clear_chat_btn button {{
        border-radius: 999px !important;
        border: 1.5px solid var(--yt-gold) !important;
        background: #FFFFFF !important;
        color: var(--yt-navy) !important;
        font-weight: 700 !important;
    }}
    div[data-testid="stDialog"] .st-key-clear_chat_btn button:hover,
    div[data-testid="stDialog"] .st-key-sa_clear_chat_btn button:hover {{
        background: var(--yt-gold) !important;
    }}
    .jarvis-launcher-wrap {{
        position: fixed;
        bottom: 26px;
        right: 28px;
        z-index: 99999;
    }}
    [data-testid="stElementContainer"]:has(.jarvis-launcher-wrap) + [data-testid="stElementContainer"],
    [data-testid="stElementContainer"]:has(.jarvis-launcher-wrap) + [data-testid="stElementContainer"] > div,
    [data-testid="stElementContainer"]:has(.jarvis-launcher-wrap) + [data-testid="stElementContainer"] .stButton {{
        width: auto !important;
        overflow: visible !important;
    }}
    .element-container:has(.jarvis-launcher-wrap) + .element-container button,
    [data-testid="stElementContainer"]:has(.jarvis-launcher-wrap) + [data-testid="stElementContainer"] button {{
        position: fixed !important;
        bottom: 24px !important;
        right: 28px !important;
        left: auto !important;
        width: auto !important;
        min-width: 0 !important;
        max-width: calc(100vw - 56px) !important;
        height: auto !important;
        white-space: nowrap !important;
        z-index: 999999 !important;
        border-radius: 999px !important;
        padding: 13px 24px !important;
        font-family: 'Space Grotesk', sans-serif !important;
        font-size: 0.95rem !important;
        font-weight: 700 !important;
        background: linear-gradient(135deg, var(--yt-navy), #244A78) !important;
        color: var(--yt-gold) !important;
        border: 2px solid var(--yt-gold) !important;
        box-shadow: 0 10px 30px rgba(11, 25, 48, 0.45) !important;
        transition: all 0.25s ease !important;
    }}
    .element-container:has(.jarvis-launcher-wrap) + .element-container button:hover,
    [data-testid="stElementContainer"]:has(.jarvis-launcher-wrap) + [data-testid="stElementContainer"] button:hover {{
        transform: translateY(-3px) scale(1.04) !important;
        background: linear-gradient(135deg, var(--yt-navy2), var(--yt-gold2)) !important;
        color: #fff !important;
        border-color: #fff !important;
        box-shadow: 0 14px 34px rgba(11, 25, 48, 0.6) !important;
    }}
    </style>
    """,
    unsafe_allow_html=True,
)

# ------------- NEW COMPONENT CSS (buttons, hero, slider, login) -------------

EXTRA_CSS = """
/* full-width bars: cancel the page side padding */
.fullbleed {
    margin-left:calc(-1 * var(--pad));
    margin-right:calc(-1 * var(--pad));
}

/* ---------- link buttons (Login to Dashboard / Home) ---------- */
.yt-btn {
    display:inline-flex;
    align-items:center;
    gap:8px;
    padding:.62rem 1.35rem;
    border-radius:999px;
    font-family:'Inter',sans-serif;
    font-weight:700;
    font-size:.84rem;
    letter-spacing:.01em;
    text-decoration:none !important;
    white-space:nowrap;
    cursor:pointer;
    transition:all .2s ease;
}
.yt-btn .arrow { display:inline-block; transition:transform .2s ease; }
.yt-btn:hover .arrow { transform:translateX(3px); }

/* header button : gold */
.yt-btn-gold {
    background:linear-gradient(135deg,#DDA83A,#EFC160);
    color:#0B1930 !important;
    border:1px solid #DDA83A;
    box-shadow:0 8px 20px rgba(221,168,58,.32);
}
.yt-btn-gold:hover {
    background:#0B1930;
    border-color:#0B1930;
    color:#DDA83A !important;
    transform:translateY(-1px);
}

/* footer button : navy, matches the footer theme */
.yt-btn-navy {
    background:#0B1930;
    color:#DDA83A !important;
    border:1px solid #0B1930;
    box-shadow:0 8px 20px rgba(11,25,48,.22);
}
.yt-btn-navy:hover {
    background:#DDA83A;
    border-color:#DDA83A;
    color:#0B1930 !important;
    transform:translateY(-1px);
}

/* Home button on login page */
.yt-btn-ghost {
    background:transparent;
    color:#0B1930 !important;
    border:1.5px solid #0B1930;
}
.yt-btn-ghost:hover {
    background:#0B1930;
    color:#DDA83A !important;
}

.brand-actions { display:flex; align-items:center; gap:22px; }
.brand-note { color:#667180; font-size:.78rem; }

/* ---------- PAGE 1 : hero layout ---------- */
.hero > * { position:relative; z-index:1; }

.hero-grid {
    display:grid;
    grid-template-columns:1.05fr .95fr;
    gap:56px;
    align-items:center;
}

.hero-visual { position:relative; }

.hero-img {
    position:relative;
    height:clamp(260px,32vw,390px);
    border-radius:0;
    background-size:cover;
    background-position:center;
    border:none;
    box-shadow:none;
    overflow:hidden;
    /* no frame: the picture fades softly into the blue section, so it does not look like a box */
    -webkit-mask-image:
        linear-gradient(to right,transparent 0,#000 14%,#000 86%,transparent 100%),
        linear-gradient(to bottom,transparent 0,#000 14%,#000 86%,transparent 100%);
    -webkit-mask-composite:source-in;
    mask-image:
        linear-gradient(to right,transparent 0,#000 14%,#000 86%,transparent 100%),
        linear-gradient(to bottom,transparent 0,#000 14%,#000 86%,transparent 100%);
    mask-composite:intersect;
}
.hero-img:after {
    content:"";
    position:absolute;
    inset:0;
    background:linear-gradient(180deg,transparent 55%,rgba(9,21,39,.55));
}
.hero-chip {
    position:absolute;
    z-index:3;
    padding:8px 14px;
    border-radius:999px;
    background:rgba(11,25,48,.82);
    border:1px solid rgba(221,168,58,.5);
    color:#f7f2e7;
    font-size:.74rem;
    font-weight:700;
    animation:ytFloat 4s ease-in-out infinite;
}
.chip-a { top:22px; left:-18px; }
.chip-b { bottom:70px; right:-16px; animation-delay:1.3s; }

@keyframes ytFloat {
    0%,100% { transform:translateY(0); }
    50% { transform:translateY(-6px); }
}

/* ---------- PAGE 1 : Marathi tagline below hero image ---------- */
.hero-tagline {
    margin-top:34px;
    display:flex;
    align-items:center;
    justify-content:center;
    gap:14px;
    text-align:center;
}
.hero-tagline-text {
    font-family:'Baloo 2','Noto Sans Devanagari','Mangal',sans-serif;
    font-weight:800;
    font-size:clamp(1.35rem,2.6vw,2.05rem);
    line-height:1.25;
    letter-spacing:.01em;
    background:linear-gradient(90deg,#F3D48B,#DDA83A 45%,#FFF1C7 70%,#DDA83A);
    -webkit-background-clip:text;
    background-clip:text;
    -webkit-text-fill-color:transparent;
    color:#F3D48B;
    filter:drop-shadow(0 3px 10px rgba(0,0,0,.35));
}
.hero-tagline-line {
    flex:1 1 0;
    max-width:70px;
    height:2px;
    border-radius:2px;
    background:linear-gradient(90deg,transparent,#DDA83A);
    position:relative;
}
.hero-tagline-line.r { background:linear-gradient(270deg,transparent,#DDA83A); }
.hero-tagline-line:after {
    content:"";
    position:absolute;
    top:50%;
    width:7px;
    height:7px;
    background:#DDA83A;
    transform:translateY(-50%) rotate(45deg);
    right:-2px;
}
.hero-tagline-line.r:after { right:auto; left:-2px; }

.hero-stats {
    display:grid;
    grid-template-columns:repeat(5,1fr);
    gap:16px;
    margin-top:46px;
}
.stat-card {
    display:flex;
    align-items:center;
    gap:14px;
    padding:18px 20px;
    border-radius:18px;
    background:linear-gradient(145deg,rgba(255,255,255,.09),rgba(255,255,255,.03));
    border:1px solid rgba(221,168,58,.28);
    transition:all .25s ease;
}
.stat-card:hover {
    transform:translateY(-4px);
    border-color:#DDA83A;
    background:rgba(221,168,58,.10);
}
.stat-ic {
    width:48px;
    height:48px;
    flex:none;
    border-radius:14px;
    background:rgba(221,168,58,.15);
    border:1px solid rgba(221,168,58,.3);
    display:flex;
    align-items:center;
    justify-content:center;
    font-size:1.35rem;
}

/* ---------- PAGE 3 : automatic slider ---------- */
.yt-slider {
    position:relative;
    height:clamp(210px,38vh,400px);
    overflow:hidden;
    background:#0B1930;
    contain:layout paint style;     /* the endless slide animation never re-lays-out / repaints the page */
    transform:translateZ(0);
}
.yt-slide {
    position:absolute;
    inset:0;
    background-size:cover;
    background-position:center;
    opacity:0;
    will-change:opacity;
}
.yt-slide:after {
    content:"";
    position:absolute;
    inset:0;
    background:linear-gradient(90deg,rgba(11,25,48,.50) 0%,rgba(11,25,48,.14) 50%,rgba(11,25,48,0) 100%);
}
.yt-slide-cap {
    position:absolute;
    z-index:2;
    left:max(var(--pad),1.6rem);
    bottom:28px;
    color:#fff;
}
.yt-slide-count {
    display:inline-block;
    font-size:.74rem;
    font-weight:700;
    letter-spacing:.08em;
    color:#DDA83A;
    padding:4px 11px;
    border:1px solid rgba(221,168,58,.5);
    border-radius:999px;
    background:rgba(11,25,48,.55);
}
.yt-slide-title {
    font-family:'Space Grotesk',sans-serif;
    font-size:clamp(1.3rem,3vw,2.3rem);
    font-weight:800;
    margin-top:10px;
    text-shadow:0 2px 6px rgba(0,0,0,.55),0 4px 18px rgba(0,0,0,.45);
}
.yt-dots {
    position:absolute;
    z-index:5;
    right:max(var(--pad),1.6rem);
    bottom:30px;
    display:flex;
    align-items:center;
    gap:7px;
}
.yt-dots i {
    display:block;
    height:8px;
    width:8px;
    border-radius:99px;
    background:rgba(255,255,255,.55);
}

/* ---------- YES-TECH logo image (Page 1 + Page 2 header) ---------- */
.brand-logo {
    width:52px;
    height:52px;
    flex:none;
    display:block;
    border-radius:14px;
    object-fit:contain;
    background:#ffffff;          /* same white as the logo picture -> no coloured bands above / below it */
    padding:2px;
    box-sizing:border-box;
    box-shadow:0 6px 16px rgba(11,25,48,.18);
}

.brand-bar { position:relative; }

/* MRSAC logo - top right of the Page 1 / Page 2 header */
.mrsac-top {
    height:58px;
    width:58px;
    flex:none;
    display:block;
    object-fit:contain;
    border-radius:50%;
    background:#ffffff;
    box-shadow:0 4px 12px rgba(11,25,48,.16);
}

/* Clear button (dashboard filter card) : outlined navy */
.st-key-clear_btn .stButton > button {
    background:transparent !important;
    border:1.5px solid #0B1930 !important;
}
.st-key-clear_btn .stButton > button p { color:#0B1930 !important; font-weight:800; }
.st-key-clear_btn .stButton > button:hover {
    background:#0B1930 !important;
}
.st-key-clear_btn .stButton > button:hover p { color:#DDA83A !important; }

/* Logout button (top right of the dashboard) */
.st-key-logout_top .stButton > button {
    background:#0B1930 !important;
    border-color:#0B1930 !important;
}
.st-key-logout_top .stButton > button p { color:#DDA83A !important; }
.st-key-logout_top .stButton > button:hover {
    background:#B54232 !important;
    border-color:#B54232 !important;
}
.st-key-logout_top .stButton > button:hover p { color:#fff !important; }

/* ---------- PAGE 2 : login success screen ---------- */
.login-overlay {
    position:fixed;
    inset:0;
    z-index:99999;
    display:flex;
    align-items:center;
    justify-content:center;
    overflow:hidden;
    background:
      radial-gradient(circle at 25% 20%,rgba(221,168,58,.22),transparent 40%),
      radial-gradient(circle at 80% 85%,rgba(62,120,154,.35),transparent 42%),
      linear-gradient(135deg,#0B1930,#07111f);
    animation:loFade .35s ease both;
}
.lo-card {
    position:relative;
    z-index:2;
    text-align:center;
    padding:52px 64px;
    width:min(92vw,520px);
    box-sizing:border-box;
    border-radius:30px;
    background:rgba(255,255,255,.06);
    border:1px solid rgba(221,168,58,.35);
    box-shadow:0 40px 90px rgba(0,0,0,.45);
    animation:loPop .6s cubic-bezier(.2,.9,.3,1.2) both;
}
.lo-ring {
    width:116px;
    height:116px;
    margin:0 auto 26px;
    border-radius:50%;
    display:flex;
    align-items:center;
    justify-content:center;
    background:rgba(221,168,58,.12);
    animation:loPulse 1.6s ease-out infinite;
}
.lo-check { width:72px; height:72px; }
.lo-circle {
    fill:none;
    stroke:#DDA83A;
    stroke-width:2.5;
    stroke-dasharray:145;
    stroke-dashoffset:145;
    animation:loDraw .7s .15s ease forwards;
}
.lo-tick {
    fill:none;
    stroke:#fff;
    stroke-width:3.2;
    stroke-linecap:round;
    stroke-linejoin:round;
    stroke-dasharray:40;
    stroke-dashoffset:40;
    animation:loDraw .45s .8s ease forwards;
}
.lo-eyebrow {
    color:#DDA83A;
    font-size:.74rem;
    font-weight:800;
    letter-spacing:.22em;
}
.lo-title {
    font-family:'Space Grotesk',sans-serif;
    font-size:clamp(1.8rem,4vw,2.6rem);
    font-weight:800;
    color:#fff;
    margin:10px 0 8px;
}
.lo-welcome { color:#e9eef7; font-size:1.05rem; }
.lo-welcome b { color:#DDA83A; }
.lo-sub { color:#9eabc0; font-size:.85rem; margin:14px 0 24px; }
.lo-bar {
    height:6px;
    border-radius:99px;
    background:rgba(255,255,255,.12);
    overflow:hidden;
}
.lo-bar span {
    display:block;
    height:100%;
    width:0;
    border-radius:99px;
    background:linear-gradient(90deg,#B98220,#DDA83A,#F3D48B);
    animation:loBar 2.6s linear forwards;
}
.lo-dots { position:absolute; inset:0; z-index:1; pointer-events:none; }
.lo-dots i {
    position:absolute;
    bottom:-20px;
    width:8px;
    height:8px;
    border-radius:50%;
    background:#DDA83A;
    opacity:0;
    animation:loRise 3.4s linear infinite;
}

@keyframes loFade { from { opacity:0; } to { opacity:1; } }
@keyframes loPop {
    from { opacity:0; transform:translateY(24px) scale(.94); }
    to { opacity:1; transform:none; }
}
@keyframes loDraw { to { stroke-dashoffset:0; } }
@keyframes loBar { from { width:0; } to { width:100%; } }
@keyframes loPulse {
    0% { box-shadow:0 0 0 0 rgba(221,168,58,.45); }
    100% { box-shadow:0 0 0 32px rgba(221,168,58,0); }
}
@keyframes loRise {
    0% { transform:translateY(0) scale(.6); opacity:0; }
    15% { opacity:.9; }
    100% { transform:translateY(-105vh) scale(1.2); opacity:0; }
}

@media (max-width:900px) {
    .hero-grid { grid-template-columns:1fr; gap:36px; }
    .hero-stats { grid-template-columns:repeat(2,1fr); }
    .hero-visual:before { display:none; }
    .chip-a { left:8px; }
    .chip-b { right:8px; }
    .brand-note { display:none; }
    .mrsac-top { height:46px; width:46px; }
    .brand-bar { flex-wrap:wrap; gap:12px; }
    .brand-left { flex:1 1 220px; min-width:0; }
    .brand-title { font-size:.92rem; }
    .brand-sub { display:none; }
    .top-strip { flex-direction:column; gap:2px; }
    .lo-card { padding:40px 26px; }
}

@media (max-width:600px) {
    .feature-grid { grid-template-columns:1fr; }
    .feature { min-height:135px; }
    .login-logo { width:190px;height:auto; }
    .mrsac-name { font-size:1.15rem; }
    .login-partner-line {
        position:static;
        max-width:100%;
        margin-top:28px;
        text-align:center;
    }
    .dash-title { font-size:1.5rem; }
    .dash-hero { padding:22px 18px; }
}

@media (prefers-reduced-motion:reduce) {
    .hero-chip, .lo-ring, .lo-dots i { animation:none; }
}

"""


def slider_css() -> str:
    """Keyframes for the automatic slider (built from SLIDE_SECONDS).

    Cross-fade without a gap: the picture that is leaving stays FULLY visible until the next one has
    completely faded in on top of it (the incoming picture is raised with z-index), then it is switched off.
    So the background behind the slides never shows through in the middle of a change. The caption of the
    leaving picture fades out first, so two captions are never mixed."""
    n = len(SLIDER_IMAGES)
    if n <= 1:
        return ".yt-slide { opacity:1; }"
    total = n * SLIDE_SECONDS
    slot = 100 / n                 # share of the cycle for one image
    fade = min(4.0, slot / 3)      # share used for the cross-fade
    return f"""
    @keyframes ytSlide {{
        0% {{ opacity:0; z-index:2; }}
        {fade:.2f}% {{ opacity:1; z-index:2; }}
        {slot:.2f}% {{ opacity:1; z-index:1; }}
        {slot + fade:.2f}% {{ opacity:1; z-index:1; }}
        {slot + fade + 0.01:.2f}% {{ opacity:0; z-index:0; }}
        100% {{ opacity:0; z-index:0; }}
    }}
    @keyframes ytCap {{
        0% {{ opacity:0; }}
        {fade:.2f}% {{ opacity:1; }}
        {slot - fade / 2:.2f}% {{ opacity:1; }}
        {slot:.2f}% {{ opacity:0; }}
        100% {{ opacity:0; }}
    }}
    @keyframes ytDot {{
        0% {{ background:#DDA83A; width:26px; }}
        {slot:.2f}% {{ background:#DDA83A; width:26px; }}
        {slot + fade:.2f}% {{ background:rgba(255,255,255,.55); width:8px; }}
        100% {{ background:rgba(255,255,255,.55); width:8px; }}
    }}
    .yt-slide {{ animation:ytSlide {total}s linear infinite; }}
    .yt-slide .yt-slide-cap {{ animation:ytCap {total}s linear infinite; animation-delay:var(--d,0s); }}
    .yt-dots i {{ animation:ytDot {total}s linear infinite; }}
    """


st.markdown(
    "<style>" + EXTRA_CSS + slider_css() + "</style>",
    unsafe_allow_html=True,
)

# ----------------------- SESSION STATE ----------------------

if "page" not in st.session_state:
    st.session_state.page = 1
if "logged_in" not in st.session_state:
    st.session_state.logged_in = False
if "user" not in st.session_state:
    st.session_state.user = ""
if "login_status" not in st.session_state:
    st.session_state.login_status = ""
if "selected_nav" not in st.session_state:
    st.session_state.selected_nav = "Data Overview"
if "requested_metric" not in st.session_state:
    st.session_state.requested_metric = ""

# ------------------------- HELPERS --------------------------


def go(page: int):
    st.session_state.page = page
    st.rerun()


def md(markup: str):
    """Render an HTML block. Blank lines and indentation are removed so
    Streamlit's markdown parser never turns the HTML into a code block."""
    cleaned = "\n".join(line.strip() for line in markup.splitlines() if line.strip())
    st.markdown(cleaned, unsafe_allow_html=True)


def brand_logo_html() -> str:
    """YES-TECH logo image used in the Page 1 and Page 2 header."""
    return f'<img class="brand-logo" src="{YESTECH_LOGO}" alt="YES-TECH logo" {_ONERR_YT}>'


def mrsac_top_logo_html() -> str:
    """MRSAC logo at the top-right of the Page 1 and Page 2 header."""
    return f'<img class="mrsac-top" src="{MRSAC_LOGO}" alt="MRSAC logo" {_ONERR_MR}>'


def reset_filters():
    """Put every dashboard field back to its empty / default value."""
    st.session_state.division_select = "Select division"
    st.session_state.district_select = "Select district"
    st.session_state.tehsil_select = "Select tehsil"
    st.session_state.circle_select = "Select circle"
    st.session_state.season_radio = ALL_SEASONS
    st.session_state.year_select = ALL_YEARS
    st.session_state.crop_select = ALL_CROPS
    st.session_state.book_open = False
    st.session_state.map_from_book = 0      # side card of the map stays closed


def clear_filters():
    """CLEAR button: empties all fields, the book closes and is ready
    for the next selection (runs as a callback before the page reruns)."""
    reset_filters()


def open_book():
    """VIEW BOOK button: the book opens only after this button is clicked
    (runs as a callback before the page reruns)."""
    st.session_state.book_open = True


MAP_SEARCH_PLACEHOLDER = "— type to search —"


def view_in_map():
    """VIEW IN MAP button: the selected Division / District / Tehsil / Circle
    is shown on the map and the page scrolls down to it."""
    st.session_state["map_search_select"] = MAP_SEARCH_PLACEHOLDER
    st.session_state["scroll_to_map"] = True
    # opened from the record book: the side card is shown (a new number = reopen it)
    st.session_state["map_book_runs"] = st.session_state.get("map_book_runs", 0) + 1
    st.session_state["map_from_book"] = st.session_state["map_book_runs"]


def logout():
    st.session_state.logged_in = False
    st.session_state.user = ""
    st.session_state.login_status = ""
    reset_filters()
    go(2)


# Header buttons that are plain links (?go=...) are handled here.
_go = st.query_params.get("go")
_metric = st.query_params.get("metric")
if _metric:
    st.session_state.requested_metric = str(_metric)
if _go:
    st.query_params.clear()
    if _go == "login":
        st.session_state.page = 3 if st.session_state.logged_in else 2
    elif _go == "home":
        st.session_state.page = 1
        st.session_state.login_status = ""


def top_strip_html(right: str = "") -> str:
    return f"""
        <div class="top-strip fullbleed">
            
            <span>{right}</span>
        </div>
    """


def footer(show_login: bool = False):
    login_button = (
        '<a class="yt-btn yt-btn-navy" href="?go=login" target="_self">'
        'Login to Dashboard <span class="arrow">→</span></a>'
        if show_login
        else ""
    )
    md(
        f"""
        <div class="footer fullbleed">
            <div class="footer-text">
                <span>© 2026 YES-TECH · Maharashtra crop monitoring dashboard</span>
                <span>Data & technical partner: Maharashtra Remote Sensing Application Centre</span>
            </div>
            {login_button}
        </div>
        """
    )


def _slider_fade_seconds() -> float:
    """Length (seconds) of one cross-fade - the same value slider_css() uses."""
    n = len(SLIDER_IMAGES)
    if n <= 1:
        return 0.0
    return round(min(4.0, 100 / n / 3) / 100 * n * SLIDE_SECONDS, 3)


def slider_html() -> str:
    """Full-width automatic image slider (pure CSS, changes every SLIDE_SECONDS).

    No flash when the page opens: the animation of every slide is shifted back by one cross-fade, so
    picture 1 is ALREADY fully visible at second 0 (it also has opacity:1 as its starting style, before any
    animation runs). The backdrop behind the slides is plain navy - never a picture."""
    total = len(SLIDER_IMAGES)
    shift = _slider_fade_seconds()
    slides, dots = "", ""
    for i, (img, url, caption) in enumerate(_SLIDES):
        delay = round(i * SLIDE_SECONDS - shift, 3)
        layers = f"url('{img}')" + (f",url('{url}')" if url and url != img else "")
        if i > 0 and not str(img).startswith("data:"):
            layers += f",url('{HERO_SAT_SVG}')"          # picture only reachable by link: drawn fallback behind it
        first = "opacity:1;z-index:2;" if i == 0 else ""
        slides += f"""<div class="yt-slide" style="{first}background-image:{layers};--d:{delay}s;animation-delay:{delay}s;"><div class="yt-slide-cap"><span class="yt-slide-count">{i + 1:02d} / {total:02d}</span><div class="yt-slide-title">{html.escape(caption)}</div></div></div>"""
        dots += f'<i style="animation-delay:{delay}s"></i>'
    # web pictures are loaded in the background first, so a slide never appears before its picture is ready
    pre = "".join(
        f'<img src="{img}" alt="" aria-hidden="true" style="position:absolute;width:1px;height:1px;opacity:0;pointer-events:none;">'
        for img, _u, _c in _SLIDES if str(img).startswith("http")
    )
    return (f'<div class="yt-slider fullbleed" style="background:#0B1930;">'
            f'{slides}{pre}<div class="yt-dots">{dots}</div></div>')


def login_success_screen(user: str):
    """Centered full-page 'login successful' message."""
    particles = "".join(
        f'<i style="left:{4 + k * 7}%;animation-delay:{(k * 0.37) % 2.2:.2f}s;'
        f'animation-duration:{2.8 + (k % 4) * 0.5:.1f}s"></i>'
        for k in range(14)
    )
    md(
        f"""
        <div class="login-overlay">
            <div class="lo-dots">{particles}</div>
            <div class="lo-card">
                <div class="lo-ring">
                    <svg class="lo-check" viewBox="0 0 52 52">
                        <circle class="lo-circle" cx="26" cy="26" r="23"></circle>
                        <path class="lo-tick" d="M14 27l8 8 16-17"></path>
                    </svg>
                </div>
                <div class="lo-eyebrow">ACCESS GRANTED</div>
                <div class="lo-title">Login Successful</div>
                <div class="lo-welcome">Welcome to YES-TECH, <b>{html.escape(user)}</b></div>
                <div class="lo-sub">Opening your crop monitoring dashboard…</div>
                <div class="lo-bar"><span style="animation-duration:{LOGIN_REDIRECT_SECONDS}s"></span></div>
            </div>
        </div>
        """
    )


def make_demo_values(year, season, circle, crop="", division="", district="", tehsil=""):
    """Build the values shown in the record book / report.

    If the database has a matching row for this exact Division / District /
    Tehsil / Circle / Year / Season, the real crop area/production figure
    from the database is used to seed the numbers and is returned as
    "crop_value" / "data_source" = "database". Otherwise the numbers stay
    fully simulated, same as before ("data_source" = "simulated"), so the
    dashboard keeps working for combinations the database doesn't cover.
    """
    record = get_crop_record(division, district, tehsil, circle, year, season) if (
        division and district and tehsil and circle
    ) else None
    crop_value = get_crop_value(record, crop)
    data_source = "database" if record is not None else "simulated"

    # Seed: real crop value when we have one (so the indicators move with
    # the actual dataset), otherwise the original deterministic demo seed.
    if crop_value is not None:
        seed = int(crop_value * 100) % 100000
    else:
        seed = sum(ord(c) for c in f"{year}{season}{circle}{crop}")

    ndvi = 0.38 + (seed % 31) / 100
    ndwi = 0.18 + (seed % 22) / 100
    rain = 520 + (seed % 430)
    mai = 54 + (seed % 42)
    vci = 48 + (seed % 48)

    months = (
        ["Jun", "Jul", "Aug", "Sep", "Oct", "Nov"]
        if season == "Kharif"
        else ["Nov", "Dec", "Jan", "Feb", "Mar", "Apr"]
    )
    ndvi_series = [
        round(max(.15, ndvi + ((i % 3) - 1) * .035), 3)
        for i in range(len(months))
    ]
    ndwi_series = [
        round(max(.05, ndwi + ((i % 4) - 1.5) * .025), 3)
        for i in range(len(months))
    ]
    rainfall_series = [
        max(20, int(rain / 6 + ((i * 37 + seed) % 75) - 30))
        for i in range(len(months))
    ]
    mai_series = [max(20, min(100, mai + ((i * 7 + seed) % 13) - 6)) for i in range(len(months))]

    return {
        "ndvi": round(ndvi, 3),
        "ndwi": round(ndwi, 3),
        "rain": int(rain),
        "mai": int(mai),
        "vci": int(vci),
        "months": months,
        "ndvi_series": ndvi_series,
        "ndwi_series": ndwi_series,
        "rainfall_series": rainfall_series,
        "mai_series": mai_series,
        "crop_value": crop_value,        # real value (ha) from the database, or None
        "data_source": data_source,      # "database" or "simulated"
    }


# ============================================================
# NDVI TABLE DATA FOR THE BOOK PAGES
# ------------------------------------------------------------
# Only these book pages read the `ndvi` table (via db.get_ndvi_analysis):
#   Key indicators, NDVI/NDWI trend, Rainfall/MAI trend,
#   Monthly record and Summary.
# Every other page keeps using crop_records exactly as before.
# ============================================================
_MONTH_ABBR = {1: "Jan", 2: "Feb", 3: "Mar", 4: "Apr", 5: "May", 6: "Jun",
               7: "Jul", 8: "Aug", 9: "Sep", 10: "Oct", 11: "Nov", 12: "Dec"}


def get_ndvi_book_data(division, district, tehsil, circle, season_sel, year_sel):
    """Monthly NDVI / NDWI / rainfall / MAI / VCI for the selected location,
    read from the `ndvi` table. Returns None when the table has no rows for
    the selection (or cannot be read).

    season_sel : "Kharif" (Jun-Nov) | "Rabi" (Nov-Apr) | "All" (Jun-Apr)
    year_sel   : "2025-26" style crop year (Rabi's Jan-Apr belong to the
                 next calendar year) | "All Years" (every year in the table)

    Whatever level is left unselected (district / tehsil / circle) is averaged
    over all circles below it. Rainfall is the per-circle average, so a
    division-wide pick is not inflated by summing many circles. When more
    than one crop year is shown, the month labels carry the year ("Jun 2025")
    and the season rainfall is the yearly average.
    """
    if not division:
        return None
    if season_sel == ALL_SEASONS:
        months_sel = [6, 7, 8, 9, 10, 11, 12, 1, 2, 3, 4]
    elif season_sel == "Rabi":
        months_sel = [11, 12, 1, 2, 3, 4]
    else:
        months_sel = [6, 7, 8, 9, 10, 11]

    all_years = (year_sel == ALL_YEARS)
    if all_years:
        parts = [(None, months_sel)]
    else:
        try:
            y0 = int(str(year_sel).split("-")[0])
        except (ValueError, TypeError):
            return None
        parts = [(y0, [m for m in months_sel if m >= 5]),
                 (y0 + 1, [m for m in months_sel if m <= 4])]
        parts = [(y, ms) for y, ms in parts if ms]

    # the ndvi table may spell a taluka differently from crop_records
    taluka_names = [tehsil] if tehsil else [None]
    if tehsil:
        taluka_names += [k for k, v in db.TAHSIL_ALIASES.items() if v == tehsil]

    rows, circles = {}, 0
    for tname in taluka_names:
        rows, circles = {}, 0
        try:
            for yr, ms in parts:
                res = db.get_ndvi_analysis(
                    division=division, district=district, taluka=tname,
                    circle=circle, years=[yr] if yr else None, months=ms,
                )
                circles = max(circles, res["meta"]["circles"])
                for r in res["trend"]:
                    rows[(r["year"], r["month"])] = r
        except Exception:
            return None
        if rows:
            break
    if not rows:
        return None

    keys = sorted(rows)
    n_circ = max(circles, 1)
    show_year = len({y for (y, _m) in keys}) > 1
    months = [f"{_MONTH_ABBR[m]} {y}" if show_year else _MONTH_ABBR[m] for (y, m) in keys]
    ndvi_s = [rows[k]["ndvi"] for k in keys]
    ndwi_s = [rows[k]["ndwi"] for k in keys]
    mai_s = [rows[k]["mai"] for k in keys]
    vci_s = [rows[k]["vci"] for k in keys]
    rain_s = [rows[k]["rain"] / n_circ for k in keys]

    # crop years (a month before May belongs to the crop year that started the year before)
    periods = len({y if m >= 5 else y - 1 for (y, m) in keys})
    multi = periods > 1

    def avg(vals):
        vals = [v for v in vals if v is not None]
        return (sum(vals) / len(vals)) if vals else None

    if multi:
        rain_label = "Rainfall \u00b7 yearly average"
    elif season_sel == ALL_SEASONS:
        rain_label = "Rainfall \u00b7 total"
    else:
        rain_label = "Rainfall \u00b7 season total"

    return {
        "months": months,
        "ndvi_series": ndvi_s, "ndwi_series": ndwi_s,
        "rainfall_series": rain_s, "mai_series": mai_s, "vci_series": vci_s,
        "ndvi": avg(ndvi_s), "ndwi": avg(ndwi_s),
        "rain": sum(rain_s) / periods, "mai": avg(mai_s), "vci": avg(vci_s),
        "circles": circles, "periods": periods, "multi": multi,
        "rain_label": rain_label,
        "partial": (not all_years) and len(keys) < len(months_sel),
    }


def _selection_area(division, district, tehsil, circle, season_sel, year_sel, crop_sel, year_eff):
    """Crop area (hectare) summed over every Season / Year / Crop that is left on
    its 'All' option, for the selected location level. Returns (area, level);
    area is None when the database has no row for the selection."""
    seasons = ["Kharif", "Rabi"] if season_sel == ALL_SEASONS else [season_sel]
    years = list(YEARS) if year_sel == ALL_YEARS else [year_eff]
    level = "Division"
    if district:
        level = "District"
    if district and tehsil:
        level = "Tehsil"
    if district and tehsil and circle:
        level = "Circle"
    total, found = 0.0, False
    for s_ in seasons:
        s_crops = crops_for_season(s_)
        wanted = [c for c in s_crops if not c.startswith("Total")] if crop_sel == ALL_CROPS \
            else [c for c in s_crops if c == crop_sel]
        if not wanted:
            continue
        for y_ in years:
            summ = db.get_location_crops_summary(division, district, tehsil, circle, y_, s_)
            if not summ:
                continue
            found = True
            total += sum(summ.get(c, 0.0) for c in wanted)
    return (total if found else None), level


def _any_circle_record(division, district, tehsil, circle, season_sel, year_sel, year_eff):
    """True when a circle has a crop_records row in any of the selected seasons / years."""
    seasons = ["Kharif", "Rabi"] if season_sel == ALL_SEASONS else [season_sel]
    years = list(YEARS) if year_sel == ALL_YEARS else [year_eff]
    return any(
        get_crop_record(division, district, tehsil, circle, y_, s_) is not None
        for s_ in seasons for y_ in years
    )


def _label_stride(months):
    """Show every n-th month name on a chart axis so long labels ('Jun 2025') never overlap."""
    cap = 12 if max((len(m) for m in months), default=3) <= 3 else 6
    return max(1, math.ceil(len(months) / cap))


def _nfmt(v, d=1):
    """Number -> text; None (no reading) -> an em dash."""
    if v is None:
        return "\u2014"
    return str(int(round(v))) if d == 0 else f"{v:.{d}f}"


def _ndvi_grades(r):
    """Text grades for the book pages. NDVI / NDWI / VCI use the same limits
    as the NDVI Analysis section (db.NDVI_LIMITS)."""
    def g(v, limits, names):
        return "No data" if v is None else _grade(v, limits, names)
    return (
        g(r["ndvi"], db.NDVI_LIMITS["ndvi"], ("Low vigour", "Moderate vigour", "Good vigour")),
        g(r["ndwi"], db.NDVI_LIMITS["ndwi"], ("Low moisture", "Moderate moisture", "Good moisture")),
        g(r["rain"], (650, 800), ("Lower rainfall", "Moderate rainfall", "High rainfall")),
        g(r["mai"], (60, 80), ("Moisture stress", "Adequate", "Very adequate")),
        g(r["vci"], db.NDVI_LIMITS["vci_pct"], ("Poor condition", "Fair condition", "Good condition")),
    )


# ============================================================
# PAGE 3 — REAL 3D RECORD BOOK
# ------------------------------------------------------------
# * Closed book  : shown while the location fields are incomplete
# * Book opens   : automatically (cover swings open) as soon as
#                  Division, District, Tehsil and Circle are selected
# * Page turning : real page-flip animation (Prev / Next buttons,
#                  page-edge click, dots, arrow keys, swipe)
# * Clear button : (in the filter card) empties every field and the
#                  book closes again, ready for the next selection
#
# The book is drawn inside a small self-contained HTML component
# (iframe) so that the 3D animation and the page turning run
# smoothly in the browser without reloading the Streamlit app.
# ============================================================

BOOK_HEIGHT_PX = 1040  # height of the book area on the dashboard (was 1120 -> a little smaller)
BOOK_MAX_SCALE = 1.55  # how much bigger than its base size (860 x 570) the book may grow (was 1.7 -> a little smaller)


def _nice_max(value: float) -> float:
    """Round a chart maximum up to a clean axis value (0.8, 150, 200 ...)."""
    if value <= 0:
        return 1.0
    magnitude = 10 ** math.floor(math.log10(value))
    for step in (1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10):
        if value <= step * magnitude:
            return step * magnitude
    return 10 * magnitude


def _svg_trend_chart(months, ndvi, ndwi) -> str:
    """NDVI & NDWI monthly line chart (inline SVG, drawn on book page)."""
    w, h = 360, 264
    left, right, top, bottom = 40, 14, 14, 32
    pw, ph = w - left - right, h - top - bottom
    ymax = _nice_max(max([v for v in list(ndvi) + list(ndwi) if v is not None] or [0]) * 1.08)
    n = len(months)

    def x(i):
        return left + pw * (i / (n - 1)) if n > 1 else left + pw / 2

    def y(v):
        return top + ph * (1 - v / ymax)

    grid = ""
    for k in range(5):
        val = ymax * k / 4
        yy = y(val)
        grid += (
            f'<line x1="{left}" x2="{w - right}" y1="{yy:.1f}" y2="{yy:.1f}" '
            f'stroke="#E4DCC8" stroke-width="1" stroke-dasharray="{"0" if k == 0 else "3 4"}"/>'
            f'<text x="{left - 7}" y="{yy + 3.5:.1f}" text-anchor="end" '
            f'font-size="11" fill="#7b8494">{val:.2f}</text>'
        )
    stride = _label_stride(months)
    labels = "".join(
        f'<text x="{x(i):.1f}" y="{h - 12}" text-anchor="middle" font-size="{11.5 if stride == 1 and n <= 12 else 9.5}" fill="#667180">{m}</text>'
        for i, m in enumerate(months) if i % stride == 0
    )

    def line(values, colour, name):
        valid = [(i, v) for i, v in enumerate(values) if v is not None]
        if not valid:
            return ""
        pts = " ".join(f"{x(i):.1f},{y(v):.1f}" for i, v in valid)
        area = f"{x(valid[0][0]):.1f},{y(0):.1f} " + pts + f" {x(valid[-1][0]):.1f},{y(0):.1f}"
        dr, dfill = (3.6, "#fff") if n <= 18 else (1.6, colour)
        dots = "".join(
            f'<circle cx="{x(i):.1f}" cy="{y(v):.1f}" r="{dr}" fill="{dfill}" stroke="{colour}" stroke-width="2">'
            f"<title>{name} · {months[i]} : {v:.3f}</title></circle>"
            for i, v in valid
        )
        return (
            f'<polygon points="{area}" fill="{colour}" opacity=".08"/>'
            f'<polyline class="draw" pathLength="1" points="{pts}" fill="none" stroke="{colour}" '
            f'stroke-width="2.6" stroke-linejoin="round" stroke-linecap="round"/>'
            f"{dots}"
        )

    return (
        f'<svg viewBox="0 0 {w} {h}" width="100%" role="img" aria-label="NDVI and NDWI monthly trend">'
        f"{grid}{labels}{line(ndvi, '#4E8A5B', 'NDVI')}{line(ndwi, '#3E789A', 'NDWI')}</svg>"
    )


def _svg_rain_chart(months, rain, mai) -> str:
    """Rainfall (bars, mm) and MAI (line, %) monthly chart (inline SVG)."""
    w, h = 360, 264
    left, right, top, bottom = 40, 40, 14, 32
    pw, ph = w - left - right, h - top - bottom
    rmax = _nice_max(max([v for v in rain if v is not None] or [0]) * 1.12)
    n = len(months)
    slot = pw / n
    stride = _label_stride(months)

    def yr(v):
        return top + ph * (1 - v / rmax)

    def ym(v):
        return top + ph * (1 - v / 100)

    grid = ""
    for k in range(5):
        yy = top + ph * (1 - k / 4)
        grid += (
            f'<line x1="{left}" x2="{w - right}" y1="{yy:.1f}" y2="{yy:.1f}" '
            f'stroke="#E4DCC8" stroke-width="1" stroke-dasharray="{"0" if k == 0 else "3 4"}"/>'
            f'<text x="{left - 7}" y="{yy + 3.5:.1f}" text-anchor="end" font-size="11" fill="#7b8494">{rmax * k / 4:.0f}</text>'
            f'<text x="{w - right + 7}" y="{yy + 3.5:.1f}" text-anchor="start" font-size="11" fill="#B98220">{25 * k}</text>'
        )
    bars, labels = "", ""
    for i, (m, r) in enumerate(zip(months, rain)):
        r = round(r or 0)
        cx = left + slot * (i + 0.5)
        bw = slot * 0.46
        bars += (
            f'<rect class="bar" x="{cx - bw / 2:.1f}" y="{yr(r):.1f}" width="{bw:.1f}" '
            f'height="{yr(0) - yr(r):.1f}" rx="3" fill="#3E789A" opacity=".88">'
            f"<title>Rainfall · {m} : {r} mm</title></rect>"
            + (f'<text x="{cx:.1f}" y="{yr(r) - 4:.1f}" text-anchor="middle" font-size="10" fill="#3E789A">{r}</text>' if n <= 8 else "")
        )
        if i % stride == 0:
            labels += f'<text x="{cx:.1f}" y="{h - 12}" text-anchor="middle" font-size="{11.5 if stride == 1 and n <= 12 else 9.5}" fill="#667180">{m}</text>'

    mai_valid = [(i, v) for i, v in enumerate(mai) if v is not None]
    mr, mf = (3.6, "#fff") if n <= 18 else (1.6, "#B98220")
    pts = " ".join(f"{left + slot * (i + 0.5):.1f},{ym(v):.1f}" for i, v in mai_valid)
    dots = "".join(
        f'<circle cx="{left + slot * (i + 0.5):.1f}" cy="{ym(v):.1f}" r="{mr}" fill="{mf}" stroke="#B98220" stroke-width="2">'
        f"<title>MAI · {months[i]} : {v:.1f} %</title></circle>"
        for i, v in mai_valid
    )
    return (
        f'<svg viewBox="0 0 {w} {h}" width="100%" role="img" aria-label="Rainfall and MAI monthly chart">'
        f'{grid}{bars}{labels}' + (f'<polyline class="draw" pathLength="1" points="{pts}" fill="none" '
        f'stroke="#B98220" stroke-width="2.6" stroke-linejoin="round" stroke-linecap="round"/>' if mai_valid else "") + f'{dots}</svg>'
    )


def _grade(value, limits, names):
    """Return the label for `value` given ascending `limits` and len(limits)+1 `names`."""
    for limit, name in zip(limits, names):
        if value < limit:
            return name
    return names[-1]


def _grades(values):
    """Text grades for the five indicators (shared by the book and the PDF)."""
    return (
        _grade(values["ndvi"], (0.45, 0.58), ("Low vigour", "Moderate vigour", "Good vigour")),
        _grade(values["ndwi"], (0.25, 0.32), ("Low moisture", "Moderate moisture", "Good moisture")),
        _grade(values["rain"], (650, 800), ("Lower rainfall", "Moderate rainfall", "High rainfall")),
        _grade(values["mai"], (60, 80), ("Moisture stress", "Adequate", "Very adequate")),
        _grade(values["vci"], (50, 70), ("Poor condition", "Fair condition", "Good condition")),
    )


def _page(inner: str, number: int, side: str) -> str:
    """One paper page. side = 'pr' (right-hand page) or 'pl' (left-hand page)."""
    return (
        f'<div class="pg {side}"><div class="pgc">{inner}</div>'
        f'<div class="pnum">{number}</div></div>'
    )


def _book_pages(values, division, district, tehsil, circle, season, year, crop=""):
    """Build the eight printed pages of the record book (left/right of 4 spreads)."""
    e = html.escape
    months = values["months"]
    logo = YESTECH_LOGO
    # what the user really chose (may be "All ..."), not the fallback used for the demo series
    s_lbl = values.get("season_label", season)
    y_lbl = values.get("year_label", year)
    c_lbl = values.get("crop_label", crop)
    sea_txt = "seasons" if s_lbl == "Kharif & Rabi" else "season"

    # ADDED: district-wise / tehsil-wise crop-total pages. They are shown
    # right after the record-details page, BEFORE the key indicators,
    # trends, data table, summary and guide pages.
    _overview_pages = _entity_overview_pages(values, 1)
    extra_pages = _overview_pages + _entity_pages(values, 1 + len(_overview_pages))

    # ---- Page 1 (left of spread 1) : record details ----
    location_name = circle or tehsil or district or division

    # Crop area (hectare), rolled up from the database to whichever level was
    # actually selected — Division / District / Tehsil / Circle — plus the
    # matching acre figure (1 hectare = 2.47 acre).
    area_ha = values.get("crop_area_ha")
    area_acre = values.get("crop_area_acre")
    area_level = values.get("crop_area_level") or "Division"
    level_note = {
        "Division": "sum of all districts &amp; tehsils in this division",
        "District": "sum of all tehsils in this district",
        "Tehsil": "sum of all circles in this tehsil",
        "Circle": "this circle only",
    }.get(area_level, "")

    kv = "".join(
        f'<div class="kv"><span>{k}</span><b>{v}</b></div>'
        for k, v in [
            ("Division", e(str(division)) if division else "—"),
            ("District", e(str(district)) if district else "All Districts"),
            ("Tehsil", e(str(tehsil)) if tehsil else "All Tehsils"),
            ("Circle", e(str(circle)) if circle else "All Circles"),
            ("Season", e(str(s_lbl))),
            *([("Crop name", e(str(c_lbl)))] if c_lbl else []),
            ("Year", e(str(y_lbl))),
            *(
                [(
                    "Crop area (Hectare)",
                    f'{_inr(area_ha)} ha <span style="font-weight:400;color:var(--muted)">'
                    f'({e(area_level)} total)</span>' if area_level != "Circle"
                    else f'{_inr(area_ha)} ha',
                )]
                if area_ha is not None
                else [("Crop area (Hectare)", "No matching record in the database")]
            ),
            *(
                [("Crop area (Acre)", f'{_inr(area_acre)} acre <span style="font-weight:400;color:var(--muted)">(1 ha = {HECTARE_TO_ACRE} acre)</span>')]
                if area_acre is not None
                else []
            ),
            ("Months covered", "Jun – Apr" if s_lbl == "Kharif & Rabi" else f"{months[0]} – {months[-1]}"),
            ("Prepared on", datetime.now().strftime("%d %b %Y")),
        ]
    )
    p1 = _page(
        f"""
        <div class="kick">RECORD DETAILS</div>
        <div class="h1">{e(location_name)}</div>
        <div class="sub">{e(s_lbl)} {sea_txt} · {e(str(y_lbl))} · Maharashtra</div>
        <div class="rule"></div>
        <div class="kvs">{kv}</div>
        <div class="sub" style="margin-top:auto">
            {("Crop area shown as the " + e(area_level) + " total — " + level_note + "." + values.get("area_sum_note", "")) if area_ha is not None else ""}
            {"Turn the page to see the crop totals." if extra_pages else "Turn the page to see the season's key indicators."}
        </div>
        """,
        1, "pl",
    )

    # ---- Pages 2-6 : data comes from the `ndvi` table (not crop_records) ----
    nd = values.get("ndvi_real")   # None -> no rows in the ndvi table for this selection

    def _no_ndvi_page(kick, title, number, side):
        return _page(
            f"""
            <div class="kick">{kick}</div>
            <div class="h1">{title}</div>
            <div class="sub">{e(location_name)} \u00b7 {e(s_lbl)} {e(str(y_lbl))}</div>
            <div class="rule"></div>
            <div class="note-box">No NDVI data is available in the ndvi table for this location, season and year.</div>
            """,
            number, side,
        )

    def kpi(label, val, note, pct, cls=""):
        return (
            f'<div class="kpi {cls}"><div class="kl">{label}</div>'
            f'<div class="kn2">{val}</div>'
            f'<div class="kbar"><i style="width:{max(4, min(100, pct)):.0f}%"></i></div>'
            f'<div class="kt">{note}</div></div>'
        )

    if nd is None:
        p2 = _no_ndvi_page("KEY INDICATORS", "Season at a glance", 2 + len(extra_pages), "pr")
        p3 = _no_ndvi_page("TREND", "NDVI &amp; NDWI", 3 + len(extra_pages), "pl")
        p4 = _no_ndvi_page("TREND", "Rainfall &amp; MAI", 4 + len(extra_pages), "pr")
        p5 = _no_ndvi_page("DATA TABLE", "Monthly record", 5 + len(extra_pages), "pl")
        p6 = _no_ndvi_page("SUMMARY", "Reading the season", 6 + len(extra_pages), "pr")
    else:
        n_months, n_ndvi, n_ndwi = nd["months"], nd["ndvi_series"], nd["ndwi_series"]
        n_rain, n_mai = nd["rainfall_series"], nd["mai_series"]
        ndvi_g, ndwi_g, rain_g, mai_g, vci_g = _ndvi_grades(nd)
        circ_txt = f' \u00b7 {nd["circles"]} circles' if nd.get("circles", 0) > 1 else ""
        if nd.get("multi"):
            circ_txt += f' · {nd["periods"]} years of data'
        elif nd.get("partial"):   # the ndvi table has fewer months than the full season
            circ_txt += (f' · data only for {n_months[0]}–{n_months[-1]}' if len(n_months) > 1
                         else f' · data only for {n_months[0]}')
        rain_sfx = " per year (average)" if nd.get("multi") else ""

        # ---- Page 2 (right of spread 1) : key indicators ----
        p2 = _page(
            f"""
            <div class="kick">KEY INDICATORS</div>
            <div class="h1">Season at a glance</div>
            <div class="sub">Average readings for {e(location_name)}, {e(s_lbl)} {e(str(y_lbl))}{circ_txt}.</div>
            <div class="rule"></div>
            <div class="kpis">
                {kpi("NDVI \u00b7 vegetation", _nfmt(nd["ndvi"], 3), ndvi_g, (nd["ndvi"] or 0) * 100)}
                {kpi("NDWI \u00b7 moisture", _nfmt(nd["ndwi"], 3), ndwi_g, (nd["ndwi"] or 0) * 200)}
                {kpi(nd["rain_label"], f'{_nfmt(nd["rain"], 0)} mm', rain_g, (nd["rain"] or 0) / 12)}
                {kpi("MAI \u00b7 adequacy", f'{_nfmt(nd["mai"], 1)} %', mai_g, nd["mai"] or 0)}
                {kpi("VCI \u00b7 vegetation condition", f'{_nfmt(nd["vci"], 1)} %', vci_g, nd["vci"] or 0, "wide")}
            </div>
            """,
            2 + len(extra_pages), "pr",
        )

        # ---- Page 3 (left of spread 2) : NDVI & NDWI chart ----
        p3 = _page(
            f"""
            <div class="kick">TREND</div>
            <div class="h1">NDVI &amp; NDWI</div>
            <div class="sub">Monthly vegetation and moisture indices.</div>
            <div class="rule"></div>
            <div class="legend"><span><i style="background:#4E8A5B"></i>NDVI</span><span><i style="background:#3E789A"></i>NDWI</span></div>
            <div class="chart">{_svg_trend_chart(n_months, n_ndvi, n_ndwi)}</div>
            <div class="sub" style="margin-top:auto">Higher NDVI means denser, healthier crop cover.</div>
            """,
            3 + len(extra_pages), "pl",
        )

        # ---- Page 4 (right of spread 2) : rainfall & MAI chart ----
        p4 = _page(
            f"""
            <div class="kick">TREND</div>
            <div class="h1">Rainfall &amp; MAI</div>
            <div class="sub">Monthly rainfall (bars) against moisture adequacy (line).</div>
            <div class="rule"></div>
            <div class="legend"><span><i style="background:#3E789A"></i>Rainfall (mm)</span><span><i style="background:#B98220"></i>MAI (%)</span></div>
            <div class="chart">{_svg_rain_chart(n_months, n_rain, n_mai)}</div>
            <div class="sub" style="margin-top:auto">Left axis: rainfall in mm \u00b7 Right axis: MAI in %.</div>
            """,
            4 + len(extra_pages), "pr",
        )

        # ---- Page 5 (left of spread 3) : monthly data table ----
        rows = "".join(
            f"<tr><td>{m}</td><td>{_nfmt(a_, 3)}</td><td>{_nfmt(b_, 3)}</td><td>{_nfmt(c_, 0)}</td><td>{_nfmt(d_, 1)}</td></tr>"
            for m, a_, b_, c_, d_ in zip(n_months, n_ndvi, n_ndwi, n_rain, n_mai)
        )
        p5 = _page(
            f"""
            <div class="kick">DATA TABLE</div>
            <div class="h1">Monthly record</div>
            <div class="sub">{e(location_name)} \u00b7 {e(s_lbl)} {e(str(y_lbl))}</div>
            <div class="rule"></div>
            <div class="tscroll"><table class="tbl{" nm" if len(n_months) > 7 else ""}">
                <thead><tr><th>Month</th><th>NDVI</th><th>NDWI</th><th>Rain (mm)</th><th>MAI (%)</th></tr></thead>
                <tbody>{rows}</tbody>
                <tfoot><tr><td>Season</td><td>{_nfmt(nd["ndvi"], 3)}</td><td>{_nfmt(nd["ndwi"], 3)}</td><td>{_nfmt(nd["rain"], 0)}</td><td>{_nfmt(nd["mai"], 1)}</td></tr></tfoot>
            </table></div>
            """,
            5 + len(extra_pages), "pl",
        )

        # ---- Page 6 (right of spread 3) : reading of the season ----
        ndvi_pts = [(v, m) for v, m in zip(n_ndvi, n_months) if v is not None]
        peak_ndvi = max(ndvi_pts)[1] if ndvi_pts else "\u2014"
        wet_month = n_months[n_rain.index(max(n_rain))] if n_rain and max(n_rain) > 0 else "\u2014"
        p6 = _page(
            f"""
            <div class="kick">SUMMARY</div>
            <div class="h1">Reading the season</div>
            <div class="sub">A short plain-language summary of the values.</div>
            <div class="rule"></div>
            <ul class="notes">
                <li><i style="background:#4E8A5B"></i><span><b>Vegetation:</b> {ndvi_g.lower()} (NDVI {_nfmt(nd["ndvi"], 3)}), greenest in <b>{peak_ndvi}</b>.</span></li>
                <li><i style="background:#3E789A"></i><span><b>Moisture:</b> {ndwi_g.lower()} (NDWI {_nfmt(nd["ndwi"], 3)}).</span></li>
                <li><i style="background:#3E789A"></i><span><b>Rainfall:</b> {rain_g.lower()} \u2014 {_nfmt(nd["rain"], 0)} mm{rain_sfx}, wettest month <b>{wet_month}</b>.</span></li>
                <li><i style="background:#B98220"></i><span><b>Adequacy:</b> MAI {_nfmt(nd["mai"], 1)} % \u2014 {mai_g.lower()}.</span></li>
                <li><i style="background:#B54232"></i><span><b>Condition:</b> VCI {_nfmt(nd["vci"], 1)} % \u2014 {vci_g.lower()}.</span></li>
            </ul>
            <div class="note-box">Values are taken from the ndvi table for the selected location, season and year.</div>
            """,
            6 + len(extra_pages), "pr",
        )

    # ---- Page 7 (left of spread 4) : how to read the indices ----
    p7 = _page(
        """
        <div class="kick">GUIDE</div>
        <div class="h1">Understanding the indices</div>
        <div class="sub">What each indicator in this book means.</div>
        <div class="rule"></div>
        <dl class="guide">
            <dt>NDVI</dt><dd>Normalised Difference Vegetation Index — greenness and vigour of the crop cover.</dd>
            <dt>NDWI</dt><dd>Normalised Difference Water Index — moisture held in vegetation and soil surface.</dd>
            <dt>Rainfall</dt><dd>Total rainfall received in the season, in millimetres.</dd>
            <dt>MAI</dt><dd>Moisture Adequacy Index — how much of the crop's water need was met, in %.</dd>
            <dt>VCI</dt><dd>Vegetation Condition Index — current NDVI compared with its long-term range, in %.</dd>
        </dl>
        """,
        7 + len(extra_pages), "pl",
    )

    # ---- Page 8 (right of spread 4) : closing page ----
    p8 = _page(
        f"""
        <div class="end">
            <img src="{logo}" alt="YES-TECH" {_ONERR_YT}>
            <div class="h1" style="margin-top:14px">End of record</div>
            <div class="sub">{e(location_name)} · {e(s_lbl)} {e(str(y_lbl))}</div>
            <div class="rule" style="margin:14px auto"></div>
            <div class="sub">To view another circle, press <b>CLEAR</b> above and choose new fields.</div>
            <button class="again" id="again" type="button">↺ &nbsp;Back to cover</button>
            <div class="foot">YES-TECH · Maharashtra Remote Sensing Application Centre</div>
        </div>
        """,
        8 + len(extra_pages), "pr",
    )
    return [p1] + extra_pages + [p2, p3, p4, p5, p6, p7, p8]


BOOK_CSS = """
:root{--navy:#0B1930;--navy2:#132847;--gold:#DDA83A;--gold2:#B98220;--ink:#17202D;
      --muted:#667180;--line:#E4DCC8;--paper:#FFFDF6;--sage:#4E8A5B;--water:#3E789A;--danger:#B54232}
*{box-sizing:border-box;margin:0;padding:0}
html,body{width:100%;height:100%;overflow:hidden;background:transparent;
    font-family:'Inter',system-ui,-apple-system,'Segoe UI',Roboto,sans-serif;color:var(--ink);
    -webkit-font-smoothing:antialiased}
#stage{position:relative;width:100%;height:100%;user-select:none;-webkit-user-select:none}

/* the whole book is laid out at 860 x 570 and scaled to fit the browser */
#scaler{position:absolute;left:50%;top:20px;width:860px;height:570px;margin-left:-430px;transform-origin:top center}
#book{position:absolute;inset:0;perspective:3800px;
      transition:transform 1.05s cubic-bezier(.55,.05,.25,1)}
#book.closed{transform:translateX(-215px)}
#book.closed.locked{animation:bob 4.2s ease-in-out infinite}
@keyframes bob{0%,100%{transform:translateX(-215px) translateY(0)}50%{transform:translateX(-215px) translateY(-7px)}}
#book.shake{animation:shake .5s ease}
@keyframes shake{0%,100%{transform:translateX(-215px)}20%{transform:translateX(-225px)}40%{transform:translateX(-205px)}60%{transform:translateX(-222px)}80%{transform:translateX(-209px)}}

/* soft shadow on the table under the book */
.floor{position:absolute;left:2%;width:96%;bottom:-30px;height:40px;border-radius:50%;z-index:0;
       background:radial-gradient(ellipse at center,rgba(11,25,48,.42),transparent 68%);filter:blur(5px);
       transition:left 1.05s cubic-bezier(.55,.05,.25,1),width 1.05s cubic-bezier(.55,.05,.25,1)}
#book.closed .floor{left:53%;width:44%}

/* back board (hard back cover) */
.board{position:absolute;left:50%;top:-8px;bottom:-8px;width:calc(50% + 8px);z-index:1;
       border-radius:0 12px 12px 0;
       background:linear-gradient(135deg,#132847,#07111f);
       box-shadow:0 14px 34px rgba(11,25,48,.45)}

/* ---------- leaves (sheets that turn) ---------- */
.leaf{position:absolute;left:50%;top:0;width:50%;height:100%;transform-origin:left center;
      transform-style:preserve-3d;
      transition:transform 1.05s cubic-bezier(.5,.05,.25,1)}
.leaf.flipped{transform:rotateY(-180deg)}
#book.closed .leaf.cover:not(.flipped){transform:rotateY(-3deg)}
.face{position:absolute;inset:0;overflow:hidden;backface-visibility:hidden;-webkit-backface-visibility:hidden;
      background:var(--paper)}
.face.back{transform:rotateY(180deg)}
.face:after{content:"";position:absolute;inset:0;pointer-events:none;opacity:0;background:rgba(30,18,0,.30);z-index:9}
.leaf.turning .face:after{animation:shade 1.05s ease-in-out}
@keyframes shade{0%{opacity:0}45%{opacity:1}100%{opacity:0}}

/* the base right page (last page, under all leaves) */
.base{position:absolute;left:50%;top:0;width:50%;height:100%;z-index:5;background:var(--paper);
      box-shadow:1px 1px 0 #e6dec9,2px 2px 0 #ddd3bb,3px 3px 0 #d3c8ad}

/* ---------- hard cover ---------- */
.leaf.cover .face{top:-8px;bottom:-8px;right:-8px;left:0}
.leaf.cover .front{border-radius:3px 12px 12px 3px;
    background:
      radial-gradient(circle at 78% 12%,rgba(221,168,58,.20),transparent 40%),
      linear-gradient(145deg,#173058,#0B1930 55%,#07111f);
    box-shadow:inset 0 0 0 1px rgba(221,168,58,.22)}
.leaf.cover .front:before{content:"";position:absolute;left:0;top:0;bottom:0;width:26px;z-index:3;
    background:linear-gradient(90deg,rgba(0,0,0,.55),rgba(255,255,255,.07) 45%,rgba(0,0,0,.30) 70%,transparent)}
.leaf.cover .back{background:linear-gradient(135deg,#132847,#07111f);border-radius:12px 3px 3px 12px}
.leaf.cover .back .pg{top:8px;bottom:8px;left:8px;right:0}
.c-frame{position:absolute;inset:26px 26px 26px 44px;border:1.5px solid rgba(221,168,58,.65);border-radius:6px;
    display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center;color:#f7f2e7;padding:20px}
.c-frame:before{content:"";position:absolute;inset:6px;border:1px solid rgba(221,168,58,.28);border-radius:3px;pointer-events:none}
.c-logo{width:92px;height:92px;border-radius:22px;object-fit:contain;box-shadow:0 12px 28px rgba(0,0,0,.45);margin-bottom:22px}
.c-eyebrow{font-size:11.5px;letter-spacing:.24em;font-weight:700;color:var(--gold)}
.c-title{font-family:'Space Grotesk',sans-serif;font-size:34px;font-weight:700;line-height:1.08;margin:14px 0 6px;
    text-shadow:0 3px 14px rgba(0,0,0,.4)}
.c-rule{width:54px;height:2px;background:var(--gold);border-radius:9px;margin:16px 0}
.c-sub{font-size:15px;color:#d8e0ee;line-height:1.55;max-width:270px}
.c-sub b{color:var(--gold)}
.c-foot{position:absolute;bottom:18px;left:0;right:0;font-size:10.5px;letter-spacing:.2em;color:var(--gold);opacity:.9}
.c-lock{font-size:13px;margin-bottom:8px}

/* ---------- pages ---------- */
.pg{position:absolute;inset:0;background:linear-gradient(180deg,#FFFEF9,#FBF7EA)}
.pg:before{content:"";position:absolute;inset:0;pointer-events:none;z-index:4}
.pg.pr:before{background:linear-gradient(90deg,rgba(70,45,10,.26) 0,rgba(70,45,10,.08) 4.5%,transparent 12%)}
.pg.pl:before{background:linear-gradient(270deg,rgba(70,45,10,.26) 0,rgba(70,45,10,.08) 4.5%,transparent 12%)}
.face.back .pg{box-shadow:none}
.pgc{position:absolute;inset:0;padding:34px 30px 46px 30px;display:flex;flex-direction:column;z-index:2}
.pr .pgc{padding-left:46px}
.pl .pgc{padding-right:46px}
.pnum{position:absolute;bottom:17px;font-family:'Space Grotesk',sans-serif;font-size:12px;color:#9a917c;z-index:2}
.pr .pnum{right:32px}
.pl .pnum{left:32px}

.kick{font-size:11px;letter-spacing:.18em;font-weight:800;color:var(--gold2)}
.h1{font-family:'Space Grotesk',sans-serif;font-size:26px;font-weight:700;color:var(--navy);margin:6px 0 4px;line-height:1.15}
.sub{font-size:13.5px;color:var(--muted);line-height:1.55}
.rule{height:2px;width:44px;background:var(--gold);margin:11px 0 14px;border-radius:9px}

.kvs{display:flex;flex-direction:column}
.kv{display:flex;justify-content:space-between;gap:12px;padding:5px 0;border-bottom:1px dashed var(--line);font-size:13.4px}
.kv span{color:var(--muted)}
.kv b{color:var(--navy);text-align:right;font-weight:600}

.kpis{display:grid;grid-template-columns:1fr 1fr;gap:13px}
.kpi{background:#fff;border:1px solid var(--line);border-radius:12px;padding:15px 14px}
.kpi.wide{grid-column:span 2}
.kl{font-size:11.5px;color:var(--muted);letter-spacing:.02em}
.kn2{font-family:'Space Grotesk',sans-serif;font-weight:800;font-size:26px;color:var(--navy);margin-top:4px}
.kbar{height:5px;border-radius:9px;background:#EEE7D5;margin:8px 0 6px;overflow:hidden}
.kbar i{display:block;height:100%;border-radius:9px;background:linear-gradient(90deg,var(--gold2),var(--gold));transform-origin:left}
.kt{font-size:12px;color:var(--sage);font-weight:600}
#book.st1 .kbar i{animation:grow 1.1s .7s cubic-bezier(.2,.8,.2,1) both}
@keyframes grow{from{transform:scaleX(0)}to{transform:scaleX(1)}}

.legend{display:flex;gap:16px;font-size:12.5px;color:var(--muted);margin-bottom:4px}
.legend i{display:inline-block;width:9px;height:9px;border-radius:3px;margin-right:6px;vertical-align:-1px}
.chart{background:#fff;border:1px solid var(--line);border-radius:12px;padding:10px 8px 4px}
.draw{stroke-dasharray:1;stroke-dashoffset:0}
#book.st2 .draw{animation:draw 1.5s .8s ease both}
@keyframes draw{from{stroke-dashoffset:1}to{stroke-dashoffset:0}}
.bar{transform-box:fill-box;transform-origin:bottom}
#book.st2 .bar{animation:rise .9s .7s cubic-bezier(.2,.8,.2,1) both}
@keyframes rise{from{transform:scaleY(0)}to{transform:scaleY(1)}}

.tbl{width:100%;border-collapse:collapse;font-size:13.5px}
.tbl th{font-size:11px;letter-spacing:.04em;text-align:right;color:var(--muted);font-weight:700;padding:7px 5px;border-bottom:2px solid var(--gold)}
.tbl th:first-child,.tbl td:first-child{text-align:left}
.tbl td{text-align:right;padding:12px 5px;border-bottom:1px solid var(--line);color:var(--ink)}
.tbl td:first-child{font-weight:600;color:var(--navy)}
.tbl tfoot td{font-weight:800;color:var(--navy);background:rgba(221,168,58,.14);border-bottom:0}

.notes{list-style:none;display:flex;flex-direction:column;gap:15px}
.notes li{display:flex;gap:10px;font-size:14px;line-height:1.5;color:var(--ink)}
.notes li i{flex:none;width:9px;height:9px;border-radius:50%;margin-top:6px}
.note-box{margin-top:auto;padding:10px 12px;border:1px dashed var(--line);border-radius:10px;font-size:12.5px;color:var(--muted);background:#fff}

.guide dt{font-family:'Space Grotesk',sans-serif;font-weight:700;color:var(--navy);font-size:14.5px;margin-top:16px}
.guide dd{font-size:13.5px;color:var(--muted);line-height:1.5;margin-top:2px}

.end{flex:1;display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center}
.end img{width:76px;height:76px;border-radius:20px;object-fit:contain;box-shadow:0 10px 24px rgba(11,25,48,.25)}
.end .foot{margin-top:26px;font-size:10px;letter-spacing:.06em;color:#9a917c}
.again{margin-top:16px;cursor:pointer;border:1px solid var(--gold);background:var(--gold);color:var(--navy);
       font:700 13.5px 'Inter',sans-serif;padding:9px 18px;border-radius:999px;transition:.2s}
.again:hover{background:var(--navy);border-color:var(--navy);color:var(--gold)}

/* page-edge click zones */
.hot{position:absolute;top:0;bottom:0;width:13%;z-index:300;cursor:pointer;display:none}
.hot.r{right:0}
.hot.l{left:0}
.hot span{position:absolute;top:50%;margin-top:-16px;width:32px;height:32px;border-radius:50%;background:rgba(11,25,48,.86);
          color:var(--gold);font-size:20px;line-height:31px;text-align:center;opacity:0;transition:opacity .2s}
.hot.r span{right:12px}
.hot.l span{left:12px}
.hot:hover span{opacity:1}

/* controls below the book */
#ctrl{position:absolute;left:0;right:0;bottom:10px;display:flex;flex-direction:column;align-items:center;gap:8px}
#bar{display:flex;align-items:center;gap:14px}
.nb{width:40px;height:40px;border-radius:50%;border:1px solid var(--gold);background:var(--gold);color:var(--navy);
    font-size:22px;line-height:36px;cursor:pointer;transition:.2s;font-family:inherit}
.nb:hover:not(:disabled){background:var(--navy);border-color:var(--navy);color:var(--gold);transform:translateY(-1px)}
.nb:disabled{opacity:.35;cursor:default}
#dots{display:flex;gap:8px;align-items:center}
#dots button{width:10px;height:10px;border-radius:99px;border:0;background:#c9c1ad;cursor:pointer;padding:0;transition:all .3s}
#dots button.on{width:28px;background:var(--gold2)}
#cap{font-size:12px;color:var(--muted);text-align:center;min-height:16px}
#cap b{color:var(--navy)}
"""

BOOK_JS = """
(function(){
  var LOCKED = __LOCKED__;
  var AUTO_OPEN = __AUTO__;
  var CAPTIONS = __CAPTIONS__;

  var stage = document.getElementById('stage');
  var scaler = document.getElementById('scaler');
  var book = document.getElementById('book');
  var leaves = Array.prototype.slice.call(document.querySelectorAll('.leaf'));
  var N = leaves.length;            /* sheets that can turn */
  var state = 0;                    /* how many sheets are turned (0 = closed book) */
  var target = 0, running = false;
  var prev = document.getElementById('prev'), next = document.getElementById('next');
  var dots = Array.prototype.slice.call(document.querySelectorAll('#dots button'));
  var cap = document.getElementById('cap');
  var hotR = document.getElementById('hotR'), hotL = document.getElementById('hotL');

  function sleep(ms){ return new Promise(function(r){ setTimeout(r, ms); }); }

  /* fit the 860 x 570 book into the available browser width / height */
  function fit(){
    var w = stage.clientWidth, h = stage.clientHeight;
    var s = Math.min(__MAXSCALE__, (w - 20) / 900, (h - (LOCKED ? 70 : 118)) / 592);
    if (s < 0.2) s = 0.2;
    var top = Math.max(34, (h - (LOCKED ? 70 : 118) - 570 * s) / 2 + 8);
    scaler.style.transform = 'scale(' + s + ')';
    scaler.style.top = top + 'px';
  }
  window.addEventListener('resize', fit);

  /* stacking order: un-turned sheets stack down from the top,
     turned sheets stack up, so pages always overlap like paper */
  leaves.forEach(function(l, i){ l.style.zIndex = 10 + (N - i); l._v = 0; });

  function flip(i, forward){
    var leaf = leaves[i];
    leaf._v++;
    var v = leaf._v;
    leaf.style.zIndex = 100;                 /* stays on top while it swings */
    leaf.classList.add('turning');
    leaf.classList.toggle('flipped', forward);
    setTimeout(function(){
      if (leaf._v !== v) return;
      leaf.style.zIndex = forward ? (10 + i) : (10 + (N - i));
      leaf.classList.remove('turning');
    }, 1080);
  }

  function ui(){
    book.className = (state === 0 ? 'closed ' : '') + (LOCKED ? 'locked ' : '') + 'st' + state;
    if (LOCKED) return;
    prev.disabled = state === 0;
    next.disabled = state >= N;
    dots.forEach(function(d, i){ d.classList.toggle('on', i === state); });
    cap.innerHTML = CAPTIONS[state] || '';
    hotL.style.display = state >= 1 ? 'block' : 'none';
    hotR.style.display = (state >= 1 && state < N) ? 'block' : 'none';
  }

  async function run(){
    if (running) return;
    running = true;
    while (state !== target){
      if (state < target){ flip(state, true); state++; }
      else { state--; flip(state, false); }
      ui();
      await sleep(Math.abs(target - state) > 0 ? 430 : 0);
    }
    running = false;
  }
  function goTo(t){ target = Math.max(0, Math.min(N, t)); run(); }

  if (!LOCKED){
    next.addEventListener('click', function(){ goTo(target + 1); });
    prev.addEventListener('click', function(){ goTo(target - 1); });
    dots.forEach(function(d, i){ d.addEventListener('click', function(){ goTo(i); }); });
    hotR.addEventListener('click', function(){ goTo(target + 1); });
    hotL.addEventListener('click', function(){ goTo(target - 1); });
    var again = document.getElementById('again');
    if (again) again.addEventListener('click', function(){ goTo(0); });
    document.addEventListener('keydown', function(e){
      if (e.key === 'ArrowRight' || e.key === 'PageDown') goTo(target + 1);
      if (e.key === 'ArrowLeft' || e.key === 'PageUp') goTo(target - 1);
    });
    var sx = null;
    stage.addEventListener('touchstart', function(e){ sx = e.touches[0].clientX; }, {passive:true});
    stage.addEventListener('touchend', function(e){
      if (sx === null) return;
      var dx = e.changedTouches[0].clientX - sx; sx = null;
      if (Math.abs(dx) > 40) goTo(target + (dx < 0 ? 1 : -1));
    }, {passive:true});
    /* click on the closed cover opens it */
    leaves[0].addEventListener('click', function(){ if (state === 0) goTo(1); });
    document.querySelector('.leaf.cover .front').style.cursor = 'pointer';
  } else {
    /* locked: the book is waiting for the selection, cover gives a small shake */
    leaves[0].addEventListener('click', function(){
      book.classList.remove('locked'); book.classList.add('shake');
      setTimeout(function(){ book.classList.remove('shake'); book.classList.add('locked'); }, 520);
    });
  }

  fit();
  ui();
  if (AUTO_OPEN){
    /* short pause so the closed book is seen, then the cover swings open */
    setTimeout(function(){ goTo(1); }, 850);
  }
})();
"""

# ============================================================
# ADDED: district-wise / tehsil-wise crop-total pages of the book
# ------------------------------------------------------------
#   Division only            -> one page for EACH DISTRICT of the division
#   Division + District      -> one page for EACH TEHSIL of the district
# Each page lists the crop-wise sums (hectare) following the selection:
#   Season / Year / Crop left on "All" -> both seasons, all years, all crops
#   a Season / Year / Crop chosen      -> only that season / year / crop
# ============================================================

BOOK_CSS += """
.tbl.et{table-layout:fixed;font-size:9.8px;margin-bottom:4px}
.tbl.et th{font-size:8.8px;padding:5px 2px;letter-spacing:0}
.tbl.et td{font-size:9.8px;padding:4px 2px;white-space:nowrap;overflow:hidden}
.tbl.et td:first-child,.tbl.et th:first-child{width:27%;font-size:9.2px;overflow-wrap:anywhere;white-space:normal;line-height:1.15}
.tbl.et tr.tot td{font-weight:800;background:rgba(221,168,58,.14)}
.tbl.et.many td{font-size:7.2px;padding:4px 1px;letter-spacing:-.1px}
.tbl.et.many td:first-child,.tbl.et.many th:first-child{width:22%}
.tbl.et.many tr.tot td:not(:first-child){font-size:6.9px}
.tbl.et.many th{font-size:7.5px;padding:5px 1px}
.stitle{font-size:10.5px;letter-spacing:.14em;font-weight:800;color:var(--navy);margin:8px 0 3px}
.stitle.k{color:var(--gold2)}.stitle.r{color:var(--water)}
.h1[style]+.sub{font-size:12px}   /* sub-line on the dense crop-total pages */
.kvs+.sub{font-size:11.8px;line-height:1.4;padding-top:6px}   /* note under the record-details list */
"""

_ET_SHORT = {
    "Total Kharif Crops": "Total Kharif",
    "Total Rabi Crops": "Total Rabi",
}


def compute_entity_breakdown(location_tree, division, district, season_sel, year_sel, crop_sel, tehsil=None):
    """Crop sums (hectare) for every district of the division (no district
    selected) or every tehsil of the district, following the selection.
    With a `tehsil` (and no circle) the breakdown is that ONE tehsil: its own
    page with every crop of the chosen season(s) for every year."""
    if not division or division not in location_tree:
        return None
    single = False
    if district and tehsil:
        level, parent = "Tehsil", district
        children = [tehsil]
        single = True
    elif district:
        level, parent = "Tehsil", district
        children = list(location_tree[division].get(district, {}).keys())
    else:
        level, parent = "District", division
        children = list(location_tree[division].keys())

    seasons = ["Kharif", "Rabi"] if season_sel == ALL_SEASONS else [season_sel]
    plan = []  # (season, crops, years)
    for s in seasons:
        s_crops = crops_for_season(s)
        crops = list(s_crops) if crop_sel == ALL_CROPS else [c for c in s_crops if c == crop_sel]
        if not crops:
            continue
        if year_sel == ALL_YEARS:
            years = list(years_for_season(s))
        else:
            y0 = int(str(year_sel).split("-")[0])
            lbl = _rabi_year_label(y0)
            years = [lbl] if lbl in years_for_season(s) else []
        if years:
            plan.append((s, crops, years))

    data = {}
    for child in children:
        per_season = {}
        for s, crops, years in plan:
            grid = {}
            for c in crops:
                for y in years:
                    if district:
                        area, _lvl = get_crop_area(division, district, child, None, y, s, c)
                    else:
                        area, _lvl = get_crop_area(division, child, None, None, y, s, c)
                    grid[(c, y)] = area
            per_season[s] = grid
        data[child] = per_season

    tables = []
    for s, crops, years in plan:
        # hide year columns that have no data at all (e.g. a future year)
        keep = [y for y in years if any(data[ch][s].get((c, y)) is not None for ch in children for c in crops)]
        tables.append({"season": s, "crops": crops, "years": keep})
    return {"child_level": level, "parent": parent, "division": division,
            "children": children, "tables": tables, "data": data, "single": single,
            "season_sel": season_sel, "year_sel": year_sel, "crop_sel": crop_sel}


BOOK_CSS += """
.tscroll{overflow-y:auto;max-height:330px;scrollbar-width:thin}
.tbl.nm th{position:sticky;top:0;background:#FFFDF6;z-index:1}
.tbl.nm td{padding:4px 5px;font-size:11px}
.tbl.nm tfoot td{position:sticky;bottom:0;background:#F6EBCB}
"""
BOOK_CSS += """
.tbl.ov{table-layout:fixed;font-size:8.5px}
.tbl.ov th{font-size:6.5px;padding:5px 1px;letter-spacing:0;line-height:1.15;vertical-align:bottom}
.tbl.ov td{font-size:7.4px;padding:4px 0;white-space:nowrap;overflow:hidden}
.tbl.ov td:first-child,.tbl.ov th:first-child{width:17%;font-size:8px;white-space:normal;line-height:1.15;padding-left:2px}
.tbl.ov.dense td{padding:2px 1px}
.tbl.ov.wide td:not(:first-child){font-size:6.2px;letter-spacing:-.1px}
.tbl.ov tfoot td{font-weight:800;color:var(--navy);background:rgba(221,168,58,.14);border-bottom:0}
"""


_OV_SHORT = {
    "Total Kharif Crops": "Total Kharif",
    "Total Rabi Crops": "Total Rabi",
}


def _entity_overview_pages(values, first_index):
    """ADDED: overview table pages (first pages after the record details).

    Rows = every district (Division selected) or every tehsil (Division +
    District selected); columns = every crop. One page per season. Each
    value is the crop sum over all years (or only the chosen year), for the
    chosen season(s) / crop; a Total row sums all districts / tehsils."""
    eb = (values or {}).get("entity_breakdown")
    if not eb or not eb.get("children") or eb.get("single"):
        return []
    e = html.escape
    level, children = eb["child_level"], eb["children"]
    scope = "district" if level == "Tehsil" else "division"
    pages = []
    for t in eb["tables"]:
        s, crops, years = t["season"], t["crops"], t["years"]
        if not years:
            continue
        yr_txt = (
            f"all years {years[0]}–{years[-1]}" if len(years) > 1 else f"year {years[0]}"
        )
        head = "".join(
            "<th>" + e(_OV_SHORT.get(c, CROP_SHORT_NAMES.get(c, c))).replace("+", "+<wbr>") + "</th>"
            for c in crops
        )

        def total_of(child, c):
            vals = [eb["data"][child][s].get((c, y)) for y in years]
            vals = [v for v in vals if v is not None]
            return sum(vals) if vals else None

        many = len(crops) > 4

        # many columns -> values in '000 hectare (1 decimal) so they fit the page
        def fmt(v):
            if v is None:
                return "—"
            return _inr(v)

        unit_txt = "area in hectare (ha)"

        body, col_sums = "", {c: [] for c in crops}
        for child in children:
            cells = ""
            for c in crops:
                v = total_of(child, c)
                if v is not None:
                    col_sums[c].append(v)
                cells += f"<td>{fmt(v)}</td>"
            body += f"<tr><td>{e(str(child))}</td>{cells}</tr>"
        foot = "".join(
            f"<td>{fmt(sum(col_sums[c]) if col_sums[c] else None)}</td>" for c in crops
        )
        idx = first_index + len(pages)
        dense = " dense" if len(children) > 12 else ""
        pages.append(
            _page(
                f"""
                <div class="kick">OVERVIEW · {s.upper()}</div>
                <div class="h1" style="font-size:20px">{e(str(eb['parent']))} — {level.lower()}-wise crop sum</div>
                <div class="sub">{e(str(eb['parent']))} {scope} · {s} · {yr_txt} (sum) · {unit_txt}</div>
                <div class="rule" style="margin:8px 0 6px"></div>
                <table class="tbl ov{dense}{' wide' if many else ''}">
                    <thead><tr><th>{level}</th>{head}</tr></thead>
                    <tbody>{body}</tbody>
                    <tfoot><tr><td>Total</td>{foot}</tr></tfoot>
                </table>
                """,
                idx + 1, "pl" if idx % 2 == 0 else "pr",
            )
        )
    return pages


def _entity_pages(values, first_index):
    """One book page per district / tehsil. `first_index` = how many pages
    already come before (so left/right side and page number stay correct).
    The number of pages is kept even so the book closes properly."""
    eb = (values or {}).get("entity_breakdown")
    if not eb or not eb.get("children"):
        return []
    e = html.escape
    level, children = eb["child_level"], eb["children"]
    pages = []

    def yl(s, y, many):
        if many:
            return str(y)[2:]
        return str(y)

    for i, child in enumerate(children):
        tbls = ""
        for t in eb["tables"]:
            s, crops, years = t["season"], t["crops"], t["years"]
            cls = "k" if s == "Kharif" else "r"
            tbls += f'<div class="stitle {cls}">{s.upper()}</div>'
            if not years:
                tbls += '<div class="sub">No data in the database for this selection.</div>'
                continue
            many = len(years) > 3
            head = "".join(f"<th>{e(yl(s, y, many))}</th>" for y in years)
            body = ""
            for c in crops:
                cells = ""
                for y in years:
                    v = eb["data"][child][s].get((c, y))
                    if v is None:
                        cells += "<td>—</td>"
                    else:
                        cells += f"<td>{_inr(v)}</td>"
                tot = ' class="tot"' if c.startswith("Total") else ""
                body += f"<tr{tot}><td>{e(_ET_SHORT.get(c, CROP_SHORT_NAMES.get(c, c)))}</td>{cells}</tr>"
            tbls += (
                f'<table class="tbl et{" many" if many else ""}">'
                f"<thead><tr><th>Crop</th>{head}</tr></thead><tbody>{body}</tbody></table>"
            )
        scope = "district" if level == "Tehsil" else "division"
        season_txt = "Kharif &amp; Rabi" if eb["season_sel"] == ALL_SEASONS else e(eb["season_sel"])
        year_txt = "all years" if eb["year_sel"] == ALL_YEARS else e(str(eb["year_sel"]))
        crop_txt = "all crops" if eb["crop_sel"] == ALL_CROPS else e(eb["crop_sel"])
        idx = first_index + len(pages)
        pages.append(
            _page(
                f"""
                <div class="kick">{level.upper() + " · CROP TOTALS" if eb.get("single") else f"{level.upper()} {i + 1} / {len(children)} · CROP TOTALS"}</div>
                <div class="h1" style="font-size:21px">{e(str(child))}</div>
                <div class="sub">{e(str(eb['parent']))} {scope} · {season_txt} · {year_txt} · {crop_txt} · area in hectare (ha)</div>
                <div class="rule" style="margin:8px 0 4px"></div>
                {tbls}
                """,
                idx + 1, "pl" if idx % 2 == 0 else "pr",
            )
        )
    # closing page must land on a right-hand side -> keep the count even
    if (first_index + len(pages)) % 2 == 0:
        idx = first_index + len(pages)
        pages.append(
            _page(
                '<div class="kick">NOTES</div>'
                '<div class="sub" style="margin:auto;text-align:center">This page is intentionally left blank.</div>',
                idx + 1, "pl" if idx % 2 == 0 else "pr",
            )
        )
    return pages


def build_book_html(values, division, district, tehsil, circle, season, year, crop="", ready=False, no_data=False) -> str:
    """Complete HTML document of the book.

    values is None  -> book stays CLOSED (locked) until the fields are complete
                       AND the VIEW BOOK button is clicked (ready=True means the
                       fields are complete and only the button click is missing).
    values is dict  -> book opens automatically and the pages can be turned.
    no_data=True    -> a circle was fully selected but the database has no
                       matching row for it (this exact Year/Season) — the
                       book shows a clear "data not present" cover instead
                       of any simulated numbers.
    """
    e = html.escape
    locked = values is None

    if locked and no_data:
        location_name = circle or tehsil or district or division
        cover_sub = (
            '<div class="c-lock">🚫</div>'
            f"Data not present for <b>{e(location_name)}</b><br>"
            f"({e(season)} {year}) in the database.<br>"
            "Try a different circle, year or season."
        )
        pages = []
        captions = ["No matching record in the database for this selection."]
    elif locked and ready:
        cover_sub = (
            '<div class="c-lock">📖</div>'
            "Division is selected.<br>"
            "Press <b>View Book</b> above to open it."
        )
        pages = []
        captions = ["Press View Book to open the book."]
    elif locked:
        cover_sub = (
            '<div class="c-lock">🔒</div>'
            "Select at least a <b>division</b> above,<br>"
            "then press <b>View Book</b>."
        )
        pages = []
        captions = ["Select at least a division, then press View Book."]
    else:
        # Deepest location actually selected — used as the cover heading.
        location_name = circle or tehsil or district or division
        _sl = values.get("season_label", season)
        _yl = values.get("year_label", year)
        _cl = values.get("crop_label", crop)
        cover_sub = f"<b>{e(location_name)}</b><br>{e(_sl)} · {_yl}"
        if _cl:
            cover_sub += f"<br>{e(_cl)}"
        pages = _book_pages(values, division, district, tehsil, circle, season, year, crop)
        captions = [
            "<b>Cover</b> · press <b>Next</b> or click the cover to open",
            "<b>Spread 1 / 4</b> · Record details &amp; key indicators",
            "<b>Spread 2 / 4</b> · NDVI, NDWI, rainfall &amp; MAI trends",
            "<b>Spread 3 / 4</b> · Monthly data &amp; season summary",
            "<b>Spread 4 / 4</b> · Guide to the indices",
        ]
        book_spread_titles = None
        if len(pages) > 8:  # ADDED: crop-total pages present (they come after the record details)
            _n = len(pages) // 2
            _lvl = ((values or {}).get("entity_breakdown") or {}).get("child_level", "District")
            _ov = 0 if ((values or {}).get("entity_breakdown") or {}).get("single") else len([t for t in ((values or {}).get("entity_breakdown") or {}).get("tables", []) if t["years"]])
            _kinds = (
                ["details"] + ["overview"] * _ov + ["entity"] * (len(pages) - 8 - _ov)
                + ["indicators", "trend", "trend", "data", "summary", "guide", "end"]
            )
            _long = {"details": "Record details", "entity": f"{_lvl}-wise crop totals",
                     "overview": f"{_lvl}-wise crop overview (sum)",
                     "indicators": "Key indicators", "trend": "NDVI, NDWI, rainfall &amp; MAI trends",
                     "data": "Monthly data", "summary": "Season summary",
                     "guide": "Guide to the indices", "end": "End of record"}
            _short = {"details": "Details", "overview": "Overview", "entity": "Crop totals", "indicators": "Indicators",
                      "trend": "Trends", "data": "Data", "summary": "Summary",
                      "guide": "Guide", "end": "End"}
            captions = [captions[0]]
            book_spread_titles = ["Cover"]
            for _k in range(1, _n + 1):
                _pair = [_kinds[2 * _k - 2], _kinds[2 * _k - 1]]
                _uniq = list(dict.fromkeys(_pair))
                captions.append(f"<b>Spread {_k} / {_n}</b> · " + " &amp; ".join(_long[x] for x in _uniq))
                book_spread_titles.append(" · ".join(_short[x] for x in _uniq))

    cover_front = f"""
        <div class="face front">
            <div class="c-frame">
                <img class="c-logo" src="{YESTECH_LOGO}" alt="YES-TECH" {_ONERR_YT}>
                <div class="c-eyebrow">YES-TECH · MAHARASHTRA</div>
                <div class="c-title">Circle<br>Record Book</div>
                <div class="c-rule"></div>
                <div class="c-sub">{cover_sub}</div>
                <div class="c-foot">DIGITAL AGRICULTURE RECORD</div>
            </div>
        </div>"""

    if locked:
        leaves_html = f'<div class="leaf cover">{cover_front}<div class="face back"></div></div>'
        base_html = ""
        controls = '<div id="cap"></div>'
    else:
        # sheet 0 = cover (front) + page 1 (back)
        leaves_html = f'<div class="leaf cover">{cover_front}<div class="face back">{pages[0]}</div></div>'
        # sheets 1..3 = right page (front) + next left page (back)
        for k in range(1, len(pages) // 2):
            leaves_html += (
                f'<div class="leaf"><div class="face front">{pages[2 * k - 1]}</div>'
                f'<div class="face back">{pages[2 * k]}</div></div>'
            )
        base_html = f'<div class="base">{pages[-1]}</div>'
        dot_html = "".join(f'<button type="button" title="{t}" aria-label="{t}"></button>'
                           for t in (book_spread_titles or ["Cover", "Details", "Trends", "Data", "Guide"]))
        controls = (
            '<div id="bar"><button class="nb" id="prev" type="button" aria-label="Previous page">‹</button>'
            f'<div id="dots">{dot_html}</div>'
            '<button class="nb" id="next" type="button" aria-label="Next page">›</button></div>'
            '<div id="cap"></div>'
        )

    hot = (
        ""
        if locked
        else '<div class="hot l" id="hotL"><span>‹</span></div><div class="hot r" id="hotR"><span>›</span></div>'
    )

    js = (
        BOOK_JS.replace("__LOCKED__", "true" if locked else "false")
        .replace("__AUTO__", "false" if locked else "true")
        .replace("__MAXSCALE__", str(BOOK_MAX_SCALE))
        .replace("__CAPTIONS__", json.dumps(captions))
    )

    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Space+Grotesk:wght@400;500;600;700&family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">
<style>{BOOK_CSS}</style></head>
<body>
<div id="stage">
  <div id="scaler">
    <div id="book" class="closed">
      <div class="floor"></div>
      <div class="board"></div>
      {base_html}
      {leaves_html}
      {hot}
    </div>
  </div>
  <div id="ctrl">{controls}</div>
</div>
<script>{js}</script>
</body></html>"""


def show_book(book_html: str):
    """Display the 3D book (self-contained HTML) on the dashboard.

    Newer Streamlit: st.iframe (st.components.v1.html is deprecated/removed).
    Older Streamlit: falls back to st.components.v1.html.
    """
    if hasattr(st, "iframe"):
        st.iframe(book_html, height=BOOK_HEIGHT_PX)
    elif components is not None:
        components.html(book_html, height=BOOK_HEIGHT_PX, scrolling=False)
    else:
        st.error("Please upgrade Streamlit:  pip install -U streamlit")


# ============================================================
# PAGE 3 — PDF REPORT (Report Download)
# ------------------------------------------------------------
# Builds a clean, printable A4 PDF that contains everything the
# record book shows: record details, key indicators, both trend
# charts, monthly table, season summary and the index guide.
#
# Needs one extra package:   pip install reportlab
# (imported only when a PDF is requested, so the rest of the app
#  still runs even if reportlab is not installed yet)
# ============================================================


@st.cache_data(ttl=3600, show_spinner=False)
def _fetch_logo_bytes(url: str):
    """Download the logo once (PNG/JPG only). Returns None if it fails."""
    try:
        import urllib.request

        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=4) as resp:
            data = resp.read(3_000_000)
        if data[:8] == b"\x89PNG\r\n\x1a\n" or data[:3] == b"\xff\xd8\xff":
            return data
    except Exception:
        pass
    return None


def _pdf_logo_reader():
    """Logo for the PDF header (PNG/JPG from URL or local file), else None.
    When None, a built-in vector YES-TECH emblem is drawn instead."""
    try:
        from reportlab.lib.utils import ImageReader

        src = str(YESTECH_LOGO_URL or "").strip()
        data = None
        _lg = str(YESTECH_LOGO)
        if _lg.startswith(("data:image/png;base64,", "data:image/jpeg;base64,")):
            data = base64.b64decode(_lg.split(",", 1)[1])
        elif src.startswith(("http://", "https://")):
            data = _fetch_logo_bytes(src)
        elif src and not src.startswith("data:"):
            path = Path(src)
            if not path.is_absolute():
                path = Path(__file__).resolve().parent / path
            if path.is_file():
                data = path.read_bytes()
        if data and (data[:8] == b"\x89PNG\r\n\x1a\n" or data[:3] == b"\xff\xd8\xff"):
            return ImageReader(io.BytesIO(data))
    except Exception:
        pass
    return None


def _ensure_reportlab() -> bool:
    """True when 'reportlab' can be imported.

    If it is missing, one automatic install is tried into the SAME Python that
    is running this app (so it works even if VS Code / the terminal use another
    Python), then the import is tried again.
    """
    import importlib
    import subprocess

    try:
        import reportlab  # noqa: F401
        return True
    except ImportError:
        pass
    if st.session_state.get("_reportlab_install_tried", False):
        return False
    st.session_state["_reportlab_install_tried"] = True
    try:
        subprocess.run(
            [sys.executable, "-m", "pip", "install", "reportlab"],
            check=True, capture_output=True, timeout=240,
        )
        importlib.invalidate_caches()
        import reportlab  # noqa: F401
        return True
    except Exception:
        return False


def build_report_pdf(values, division, district, tehsil, circle, season, year, crop="",
                      location_title=None, sample_season=None, sample_year=None,
                      sample_crop=None) -> bytes:
    """Return the record-book report as PDF bytes (A4, 3 pages).

    `circle` is shown verbatim in the RECORD DETAILS table's "Circle" row
    (e.g. "All circles" when no circle was picked). `location_title`, if
    given, is the page heading / running title instead (the deepest
    location actually selected — division, district, tehsil or circle);
    it defaults to `circle` when not given, same as before.

    `season` / `year` / `crop` are what is shown everywhere in the report
    (so they can be "All Years" / "All Crops" / "Kharif & Rabi" when the
    selection was left on "All"). The KPI cards, charts and monthly table
    are always computed from one concrete Season/Year/Crop combination
    (passed in `values`); `sample_season` / `sample_year` / `sample_crop`
    name that combination for the explanatory note, defaulting to
    `season` / `year` / `crop` when not given.
    """
    location_title = location_title if location_title else circle
    sample_season = sample_season if sample_season is not None else season
    sample_year = sample_year if sample_year is not None else year
    sample_crop = sample_crop if sample_crop is not None else crop
    from xml.sax.saxutils import escape as esc

    from reportlab.graphics.shapes import Circle, Drawing, Line, Polygon, PolyLine, Rect, String
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.pdfbase.pdfmetrics import stringWidth
    from reportlab.platypus import (
        HRFlowable,
        KeepTogether,
        PageBreak,
        Paragraph,
        SimpleDocTemplate,
        Spacer,
        Table,
        TableStyle,
    )

    # ------------------------------------------------ colours / sizes
    hx = colors.HexColor
    NAVY, NAVY2, GOLD, GOLD2 = hx("#0B1930"), hx("#132847"), hx("#DDA83A"), hx("#B98220")
    INK, MUTED, LINE = hx("#17202D"), hx("#667180"), hx("#E4DCC8")
    SAGE, WATER = hx("#4E8A5B"), hx("#3E789A")
    CREAM, TRACK, WHITE = hx("#FBF8EE"), hx("#EEE7D5"), colors.white
    GRID = hx("#D5DAE3")          # neutral grey for chart grid lines (no yellow tint)

    PW, PH = A4
    MX = 40                      # left / right margin
    W = PW - 2 * MX              # usable width
    BAND_H = 118                 # navy header band on page 1
    TOP_M = 50                   # top margin (clears the small header strip)

    months = values["months"]
    ndvi_s, ndwi_s = values["ndvi_series"], values["ndwi_series"]
    rain_s, mai_s = values["rainfall_series"], values["mai_series"]
    ndvi_g, ndwi_g, rain_g, mai_g, vci_g = _grades(values)
    crop_txt = crop or ""
    logo = _pdf_logo_reader()

    # ------------------------------------------------ text styles
    def ps(name, **kw):
        base = dict(fontName="Helvetica", fontSize=9.5, leading=13, textColor=INK)
        base.update(kw)
        return ParagraphStyle(name, **base)

    st_kick = ps("kick", fontName="Helvetica-Bold", fontSize=8, leading=10, textColor=GOLD2)
    st_h2 = ps("h2", fontName="Helvetica-Bold", fontSize=18, leading=22, textColor=NAVY, spaceBefore=2)
    st_sub = ps("sub", textColor=MUTED)
    st_lab = ps("lab", textColor=MUTED)
    st_val = ps("val", fontName="Helvetica-Bold", textColor=NAVY)
    st_txt = ps("txt", fontSize=10, leading=14.5)
    st_term = ps("term", fontName="Helvetica-Bold", textColor=NAVY)
    st_note = ps("note", fontSize=8.5, leading=12, textColor=MUTED)

    def section(kicker, title, sub=None):
        items = [
            Paragraph(kicker, st_kick),
            Paragraph(title, st_h2),
            HRFlowable(width=40, thickness=2, color=GOLD, spaceBefore=3, spaceAfter=7,
                       hAlign="LEFT", lineCap="round"),
        ]
        if sub:
            items += [Paragraph(sub, st_sub), Spacer(1, 9)]
        return items

    # ------------------------------------------------ page decoration
    def emblem(c, x, y, size):
        """YES-TECH mark: the real logo if available, otherwise a vector emblem."""
        c.saveState()
        if logo is not None:
            c.setFillColor(WHITE)
            c.roundRect(x, y, size, size, 10, stroke=0, fill=1)
            c.drawImage(logo, x + 5, y + 5, size - 10, size - 10,
                        preserveAspectRatio=True, anchor="c", mask="auto")
        else:
            c.setFillColor(NAVY2)
            c.setStrokeColor(GOLD)
            c.setLineWidth(1)
            c.roundRect(x, y, size, size, 10, stroke=1, fill=1)
            c.translate(x, y + size)                 # draw in the 64 x 64 logo grid
            c.scale(size / 64.0, -size / 64.0)
            c.setStrokeColor(GOLD)
            c.setLineWidth(2.6)
            c.setLineCap(1)
            c.line(32, 51, 32, 31)
            c.setFillColor(GOLD)
            p = c.beginPath()
            p.moveTo(32, 39)
            p.curveTo(23.5, 39, 19.5, 34.8, 19.5, 27.5)
            p.curveTo(28, 27.5, 32, 31.5, 32, 39)
            p.close()
            c.drawPath(p, stroke=0, fill=1)
            c.setFillColor(hx("#F3D48B"))
            p = c.beginPath()
            p.moveTo(32, 33)
            p.curveTo(32, 25.5, 36.2, 21.5, 44.5, 21.5)
            p.curveTo(44.5, 29, 40.5, 33, 32, 33)
            p.close()
            c.drawPath(p, stroke=0, fill=1)
            c.circle(51.5, 20, 3.2, stroke=0, fill=1)
        c.restoreState()

    def fit_size(text, font, size, max_w, min_size=8):
        while size > min_size and stringWidth(text, font, size) > max_w:
            size -= 0.5
        return size

    def footer(c, doc):
        c.saveState()
        c.setStrokeColor(LINE)
        c.setLineWidth(0.8)
        c.line(MX, 36, PW - MX, 36)
        c.setFont("Helvetica", 7.5)
        c.setFillColor(MUTED)
        c.drawString(MX, 24, "YES-TECH  ·  Maharashtra Remote Sensing Application Centre")
        c.drawRightString(PW - MX, 24, f"Page {doc.page}")
        c.restoreState()

    def first_page(c, doc):
        c.saveState()
        c.setFillColor(NAVY)
        c.rect(0, PH - BAND_H, PW, BAND_H, stroke=0, fill=1)
        c.setFillColor(GOLD)
        c.rect(0, PH - BAND_H - 3, PW, 3, stroke=0, fill=1)
        c.restoreState()

        emblem(c, MX, PH - BAND_H + (BAND_H - 56) / 2, 56)
        tx = MX + 56 + 18
        max_w = PW - MX - tx
        c.setFillColor(GOLD)
        c.setFont("Helvetica-Bold", 8.5)
        c.drawString(tx, PH - 34, "YES-TECH  ·  MAHARASHTRA")
        c.setFillColor(WHITE)
        c.setFont("Helvetica-Bold", 25)
        c.drawString(tx, PH - 62, "Circle Record Book")

        line1 = str(location_title)
        s1 = fit_size(line1, "Helvetica-Bold", 13, max_w)
        c.setFillColor(hx("#F3D48B"))
        c.setFont("Helvetica-Bold", s1)
        c.drawString(tx, PH - 82, line1)

        line2 = "  ·  ".join(x for x in [str(season), crop_txt, str(year)] if x)
        s2 = fit_size(line2, "Helvetica", 10.5, max_w)
        c.setFillColor(hx("#D8E0EE"))
        c.setFont("Helvetica", s2)
        c.drawString(tx, PH - 99, line2)
        footer(c, doc)

    def later_pages(c, doc):
        c.saveState()
        c.setFillColor(NAVY)
        c.rect(0, PH - 28, PW, 28, stroke=0, fill=1)
        c.setFillColor(GOLD)
        c.rect(0, PH - 30, PW, 2, stroke=0, fill=1)
        c.setFont("Helvetica-Bold", 8)
        c.setFillColor(WHITE)
        c.drawString(MX, PH - 18, "YES-TECH  ·  Circle Record Book")
        c.setFillColor(GOLD)
        c.setFont("Helvetica", 8)
        tag = "  ·  ".join(x for x in [str(location_title), str(season), crop_txt, str(year)] if x)
        c.drawRightString(PW - MX, PH - 18, tag[:95])
        c.restoreState()
        footer(c, doc)

    # ------------------------------------------------ key indicator cards
    def kpi_card(label, val, note, pct, width):
        h = 68
        d = Drawing(width, h)
        d.add(Rect(0, 0, width, h, rx=9, ry=9, fillColor=WHITE, strokeColor=LINE, strokeWidth=0.9))
        d.add(String(14, 52, label, fontName="Helvetica", fontSize=8, fillColor=MUTED))
        d.add(String(14, 32, str(val), fontName="Helvetica-Bold", fontSize=18, fillColor=NAVY))
        bw = width - 28
        d.add(Rect(14, 21, bw, 4.5, rx=2.2, ry=2.2, fillColor=TRACK, strokeColor=None))
        d.add(Rect(14, 21, bw * max(4, min(100, pct)) / 100.0, 4.5, rx=2.2, ry=2.2,
                   fillColor=GOLD, strokeColor=None))
        d.add(String(14, 8, note, fontName="Helvetica-Bold", fontSize=8, fillColor=SAGE))
        return d

    # ------------------------------------------------ charts
    def chart_frame(width, height):
        d = Drawing(width, height)
        d.add(Rect(0, 0, width, height, rx=9, ry=9, fillColor=WHITE, strokeColor=LINE, strokeWidth=0.9))
        return d

    def legend(d, x, y, items):
        for label, colour in items:
            d.add(Rect(x, y, 8, 8, rx=2, ry=2, fillColor=colour, strokeColor=None))
            d.add(String(x + 12, y + 0.5, label, fontName="Helvetica", fontSize=8, fillColor=MUTED))
            x += 22 + stringWidth(label, "Helvetica", 8) + 12

    def trend_chart(width=W, height=228):
        d = chart_frame(width, height)
        left, right, top, bottom = 46, 18, 34, 30
        pw, ph = width - left - right, height - top - bottom
        ymax = _nice_max(max(ndvi_s + ndwi_s) * 1.08)
        n = len(months)

        def x(i):
            return left + pw * i / (n - 1)

        def y(v):
            return bottom + ph * v / ymax

        for k in range(5):
            yy = bottom + ph * k / 4
            d.add(Line(left, yy, width - right, yy, strokeColor=GRID, strokeWidth=0.7,
                       strokeDashArray=None if k == 0 else [2, 3]))
            d.add(String(left - 7, yy - 3, f"{ymax * k / 4:.2f}", fontName="Helvetica",
                         fontSize=7.5, fillColor=hx("#7b8494"), textAnchor="end"))
        for i, m in enumerate(months):
            if i % _label_stride(months):
                continue
            d.add(String(x(i), 11, m, fontName="Helvetica", fontSize=8.5, fillColor=MUTED,
                         textAnchor="middle"))
        for vals, colour in ((ndvi_s, SAGE), (ndwi_s, WATER)):
            pts = [c for i, v in enumerate(vals) for c in (x(i), y(v))]
            area = [left, y(0)] + pts + [x(n - 1), y(0)]
            d.add(Polygon(area, fillColor=colour, fillOpacity=0.09, strokeColor=None))
            d.add(PolyLine(pts, strokeColor=colour, strokeWidth=2.2, strokeLineJoin=1, strokeLineCap=1))
            for i, v in enumerate(vals):
                d.add(Circle(x(i), y(v), 3.2, fillColor=WHITE, strokeColor=colour, strokeWidth=1.7))
        legend(d, left, height - 22, [("NDVI", SAGE), ("NDWI", WATER)])
        return d

    def rain_chart(width=W, height=228):
        d = chart_frame(width, height)
        left, right, top, bottom = 46, 44, 34, 30
        pw, ph = width - left - right, height - top - bottom
        rmax = _nice_max(max(rain_s) * 1.12)
        n = len(months)
        slot = pw / n

        def yr(v):
            return bottom + ph * v / rmax

        def ym(v):
            return bottom + ph * v / 100.0

        for k in range(5):
            yy = bottom + ph * k / 4
            d.add(Line(left, yy, width - right, yy, strokeColor=GRID, strokeWidth=0.7,
                       strokeDashArray=None if k == 0 else [2, 3]))
            d.add(String(left - 7, yy - 3, f"{rmax * k / 4:.0f}", fontName="Helvetica",
                         fontSize=7.5, fillColor=hx("#7b8494"), textAnchor="end"))
            d.add(String(width - right + 7, yy - 3, f"{25 * k}", fontName="Helvetica",
                         fontSize=7.5, fillColor=GOLD2, textAnchor="start"))
        pts = []
        for i, (m, r, mv) in enumerate(zip(months, rain_s, mai_s)):
            cx = left + slot * (i + 0.5)
            bw = slot * 0.46
            d.add(Rect(cx - bw / 2, bottom, bw, yr(r) - bottom, rx=2.5, ry=2.5,
                       fillColor=WATER, fillOpacity=0.9, strokeColor=None))
            if i % _label_stride(months) == 0:
                d.add(String(cx, 11, m, fontName="Helvetica", fontSize=8.5, fillColor=MUTED,
                             textAnchor="middle"))
            pts += [cx, ym(mv)]
        d.add(PolyLine(pts, strokeColor=WHITE, strokeWidth=4.6, strokeLineJoin=1, strokeLineCap=1))  # halo
        d.add(PolyLine(pts, strokeColor=GOLD2, strokeWidth=2.2, strokeLineJoin=1, strokeLineCap=1))
        for i in range(n):
            d.add(Circle(pts[2 * i], pts[2 * i + 1], 3.2, fillColor=WHITE,
                         strokeColor=GOLD2, strokeWidth=1.7))
        # rainfall value labels: inside the bar (white) when tall enough, else just above it,
        # so the yellow MAI line / dots never sit on top of the numbers
        for i, r in enumerate(rain_s if n <= 12 else []):
            cx = left + slot * (i + 0.5)
            if yr(r) - bottom >= 22:
                d.add(String(cx, yr(r) - 11, str(r), fontName="Helvetica-Bold", fontSize=7.5,
                             fillColor=WHITE, textAnchor="middle"))
            else:
                d.add(String(cx, yr(r) + 3.5, str(r), fontName="Helvetica", fontSize=7,
                             fillColor=WATER, textAnchor="middle"))
        legend(d, left, height - 22, [("Rainfall (mm)", WATER), ("MAI (%)", GOLD2)])
        return d

    # ------------------------------------------------ story
    story = [Spacer(1, BAND_H + 3 + 22 - TOP_M)]

    # ---- page 1 : details + key indicators
    story += section(
        "RECORD DETAILS", esc(str(location_title)),
        f"{esc(str(season))} season  ·  {esc(crop_txt) + '  ·  ' if crop_txt else ''}{esc(str(year))}  ·  Maharashtra",
    )
    details = [
        ("Division", division),
        ("District", district),
        ("Tehsil", tehsil),
        ("Circle", circle),
        ("Season", season),
    ]
    if crop_txt:
        details.append(("Crop name", crop_txt))
    details.append(("Year", year))
    _pdf_area = (values or {}).get("crop_area_ha")
    if _pdf_area is not None:
        _lvl = (values or {}).get("crop_area_level") or "Division"
        details.append(("Crop area (Hectare)", f"{_inr(_pdf_area)} ha" + (f" ({_lvl} total)" if _lvl != "Circle" else "")))
        _pdf_acre = (values or {}).get("crop_area_acre")
        if _pdf_acre is not None:
            details.append(("Crop area (Acre)", f"{_inr(_pdf_acre)} acre (1 ha = {HECTARE_TO_ACRE} acre)"))
    details += [
        ("Months covered", f"{months[0]} – {months[-1]}"),
        ("Prepared on", datetime.now().strftime("%d %b %Y")),
    ]
    det_tbl = Table(
        [[Paragraph(esc(k), st_lab), Paragraph(esc(str(v)), st_val)] for k, v in details],
        colWidths=[150, W - 150],
    )
    det_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), CREAM),
        ("BOX", (0, 0), (-1, -1), 0.9, LINE),
        ("ROUNDEDCORNERS", [9, 9, 9, 9]),
        ("LINEBELOW", (0, 0), (-1, -2), 0.6, LINE, 1, (2, 2)),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 14),
        ("RIGHTPADDING", (0, 0), (-1, -1), 14),
        ("TOPPADDING", (0, 0), (-1, -1), 6.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6.5),
    ]))
    story += [det_tbl]
    if (values or {}).get("entity_breakdown"):
        sample_crop_txt = esc(str(sample_crop)) if sample_crop else ""
        story.append(Spacer(1, 7))
        story.append(Paragraph(
            "The seasonal indicators and monthly table below are a representative "
            f"sample for {esc(str(sample_season))} {esc(str(sample_year))}"
            f"{(' · ' + sample_crop_txt) if sample_crop_txt else ''}. "
            "The district/tehsil-wise crop totals for the full selection are on the "
            "overview pages at the end of this report.",
            st_note,
        ))
    story.append(Spacer(1, 18))

    story += section(
        "KEY INDICATORS", "Season at a glance",
        f"Average readings for {esc(str(location_title))}, {esc(str(season))} {esc(str(year))}.",
    )
    half = W / 2.0
    cw = half - 6
    cards = Table(
        [
            [kpi_card("NDVI · vegetation", values["ndvi"], ndvi_g, values["ndvi"] * 100, cw),
             kpi_card("NDWI · moisture", values["ndwi"], ndwi_g, values["ndwi"] * 200, cw)],
            [kpi_card(values.get("rain_label", "Rainfall · season total"), f'{values["rain"]} mm', rain_g, values["rain"] / 12, cw),
             kpi_card("MAI · adequacy", f'{values["mai"]} %', mai_g, values["mai"], cw)],
            [kpi_card("VCI · vegetation condition", f'{values["vci"]} %', vci_g, values["vci"], W), ""],
        ],
        colWidths=[half, half],
    )
    cards.setStyle(TableStyle([
        ("SPAN", (0, 2), (1, 2)),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (0, -1), 6),
        ("RIGHTPADDING", (1, 0), (1, -1), 0),
        ("LEFTPADDING", (1, 0), (1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 11),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))
    story += [cards, PageBreak()]

    # ---- page 2 : charts
    story.append(KeepTogether(
        section("TREND", "NDVI &amp; NDWI", "Monthly vegetation and moisture indices.")
        + [trend_chart(), Spacer(1, 5),
           Paragraph("Higher NDVI means denser, healthier crop cover.", st_note)]
    ))
    story.append(Spacer(1, 22))
    story.append(KeepTogether(
        section("TREND", "Rainfall &amp; MAI", "Monthly rainfall (bars) against moisture adequacy (line).")
        + [rain_chart(), Spacer(1, 5),
           Paragraph("Left axis: rainfall in mm  ·  Right axis: MAI in %.", st_note)]
    ))
    story.append(PageBreak())

    # ---- page 3 : monthly table + summary + guide
    hdr = ["Month", "NDVI", "NDWI", "Rain (mm)", "MAI (%)"]
    rows = [hdr] + [
        [m, f"{a}", f"{b}", f"{c}", f"{d_}"]
        for m, a, b, c, d_ in zip(months, ndvi_s, ndwi_s, rain_s, mai_s)
    ] + [["Season", f'{values["ndvi"]}', f'{values["ndwi"]}', f'{values["rain"]}', f'{values["mai"]}']]
    last = len(rows) - 1
    mt = Table(rows, colWidths=[W * 0.24] + [W * 0.19] * 4, rowHeights=[22] + [21] * (len(rows) - 1))
    mt.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, 0), 8),
        ("TEXTCOLOR", (0, 0), (-1, 0), MUTED),
        ("LINEBELOW", (0, 0), (-1, 0), 1.6, GOLD),
        ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
        ("FONTSIZE", (0, 1), (-1, -1), 9.5),
        ("TEXTCOLOR", (0, 1), (-1, -1), INK),
        ("FONTNAME", (0, 1), (0, -1), "Helvetica-Bold"),
        ("TEXTCOLOR", (0, 1), (0, -1), NAVY),
        ("LINEBELOW", (0, 1), (-1, last - 1), 0.6, LINE),
        ("BACKGROUND", (0, last), (-1, last), hx("#FAF3E3")),
        ("FONTNAME", (0, last), (-1, last), "Helvetica-Bold"),
        ("TEXTCOLOR", (0, last), (-1, last), NAVY),
        ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
    ]))
    story += section("DATA TABLE", "Monthly record",
                     f"{esc(str(location_title))}  ·  {esc(str(season))} {esc(str(year))}")
    story += [mt, Spacer(1, 20)]

    peak_ndvi = months[ndvi_s.index(max(ndvi_s))]
    wet_month = months[rain_s.index(max(rain_s))]

    def dot(colour):
        d = Drawing(12, 14.5)
        d.add(Circle(4, 7.6, 3.2, fillColor=hx(colour), strokeColor=None))
        return d

    notes = [
        ("#4E8A5B", f"<b>Vegetation:</b> {ndvi_g.lower()} (NDVI {values['ndvi']}), greenest in <b>{peak_ndvi}</b>."),
        ("#3E789A", f"<b>Moisture:</b> {ndwi_g.lower()} (NDWI {values['ndwi']})."),
        ("#3E789A", f"<b>Rainfall:</b> {rain_g.lower()} — {values['rain']} mm, wettest month <b>{wet_month}</b>."),
        ("#B98220", f"<b>Adequacy:</b> MAI {values['mai']} % — {mai_g.lower()}."),
        ("#B54232", f"<b>Condition:</b> VCI {values['vci']} % — {vci_g.lower()}."),
    ]
    nt = Table([[dot(c), Paragraph(t, st_txt)] for c, t in notes], colWidths=[16, W - 16])
    nt.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    story.append(KeepTogether(
        section("SUMMARY", "Reading the season", "A short plain-language summary of the values.") + [nt]
    ))
    story.append(Spacer(1, 18))

    guide = [
        ("NDVI", "Normalised Difference Vegetation Index — greenness and vigour of the crop cover."),
        ("NDWI", "Normalised Difference Water Index — moisture held in vegetation and soil surface."),
        ("Rainfall", "Total rainfall received in the season, in millimetres."),
        ("MAI", "Moisture Adequacy Index — how much of the crop's water need was met, in %."),
        ("VCI", "Vegetation Condition Index — current NDVI compared with its long-term range, in %."),
    ]
    gt = Table([[Paragraph(k, st_term), Paragraph(v, st_sub)] for k, v in guide], colWidths=[62, W - 62])
    gt.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 0), (-1, -2), 0.6, LINE),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 4.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4.5),
    ]))
    story.append(KeepTogether(
        section("GUIDE", "Understanding the indices", "What each indicator in this report means.") + [gt]
    ))
    story.append(Spacer(1, 14))

    # ---- extra page(s): district / tehsil-wise crop totals, same rolled-up
    # data the 3D record book shows on its "Overview" pages, for whenever
    # a Division (or Division + District) was selected without going all
    # the way down to a single Circle.
    eb = (values or {}).get("entity_breakdown")
    if eb and eb.get("children"):
        level, children = eb["child_level"], eb["children"]
        scope = "district" if level == "Tehsil" else "division"
        for t in ([] if eb.get("single") else eb["tables"]):      # one tehsil: no comparison overview
            s, crops, years = t["season"], t["crops"], t["years"]
            if not years:
                continue
            story.append(PageBreak())
            yr_txt = (
                f"all years {years[0]}\u2013{years[-1]}" if len(years) > 1 else f"year {years[0]}"
            )
            many = len(crops) > 4

            def total_of(child, c, s=s, years=years):
                vals = [eb["data"][child][s].get((c, y)) for y in years]
                vals = [vv for vv in vals if vv is not None]
                return sum(vals) if vals else None

            def fmt(vv, many=many):
                if vv is None:
                    return "\u2014"
                return _inr(vv)

            crop_names = [_OV_SHORT.get(c, CROP_SHORT_NAMES.get(c, c)) for c in crops]
            hdr_style = ps("ethdr", fontName="Helvetica-Bold",
                            fontSize=6.6 if many else 7.6, textColor=MUTED, leading=8.5)
            child_style = ps("etchild", fontName="Helvetica-Bold",
                              fontSize=7.6 if many else 8.6, textColor=NAVY, leading=10)
            header_row = [Paragraph(level, hdr_style)] + [
                Paragraph(esc(cn), hdr_style) for cn in crop_names
            ]
            body_rows, col_sums = [], {c: [] for c in crops}
            for child in children:
                row = [Paragraph(esc(str(child)), child_style)]
                for c in crops:
                    v = total_of(child, c)
                    if v is not None:
                        col_sums[c].append(v)
                    row.append(fmt(v))
                body_rows.append(row)
            total_row = ["Total"] + [
                fmt(sum(col_sums[c]) if col_sums[c] else None) for c in crops
            ]
            rows = [header_row] + body_rows + [total_row]
            n_cols = len(crops)
            first_w = max(95, W * 0.22)
            rest_w = (W - first_w) / n_cols
            et = Table(rows, colWidths=[first_w] + [rest_w] * n_cols, repeatRows=1)
            last_r = len(rows) - 1
            et.setStyle(TableStyle([
                ("LINEBELOW", (0, 0), (-1, 0), 1.2, GOLD),
                ("FONTNAME", (1, 1), (-1, last_r - 1), "Helvetica"),
                ("FONTSIZE", (1, 1), (-1, last_r - 1), 7.0 if many else 8.6),
                ("TEXTCOLOR", (1, 1), (-1, last_r - 1), INK),
                ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LINEBELOW", (0, 1), (-1, last_r - 1), 0.4, LINE),
                ("BACKGROUND", (0, last_r), (-1, last_r), hx("#FAF3E3")),
                ("FONTNAME", (0, last_r), (-1, last_r), "Helvetica-Bold"),
                ("FONTSIZE", (0, last_r), (-1, last_r), 7.4 if many else 8.6),
                ("TEXTCOLOR", (0, last_r), (-1, last_r), NAVY),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ]))
            unit_txt = "area in hectare (ha)"
            story += section(
                f"OVERVIEW \u00b7 {s.upper()}",
                f"{esc(str(eb['parent']))} \u2014 {level.lower()}-wise crop totals",
                f"{esc(str(eb['parent']))} {scope} \u00b7 {esc(s)} \u00b7 {esc(yr_txt)} \u00b7 {unit_txt}",
            )
            story += [et, Spacer(1, 10)]

        # ---- one page per district / tehsil (same pages as the record book):
        # Kharif and Rabi crop totals for every year, whole hectare, Indian format.
        _s_txt = "Kharif & Rabi" if eb.get("season_sel") == ALL_SEASONS else str(eb.get("season_sel"))
        _y_txt = "all years" if eb.get("year_sel") == ALL_YEARS else str(eb.get("year_sel"))
        _c_txt = "all crops" if eb.get("crop_sel") == ALL_CROPS else str(eb.get("crop_sel"))
        st_stitle = ps("etstitle", fontName="Helvetica-Bold", fontSize=9, leading=11, textColor=GOLD2, spaceBefore=6, spaceAfter=3)
        for ci, child in enumerate(children):
            story.append(PageBreak())
            story += section(
                (f"{level.upper()} \u00b7 CROP TOTALS" if eb.get("single") else f"{level.upper()} {ci + 1} / {len(children)} \u00b7 CROP TOTALS"),
                esc(str(child)),
                f"{esc(str(eb['parent']))} {scope} \u00b7 {esc(_s_txt)} \u00b7 {esc(_y_txt)} \u00b7 {esc(_c_txt)} \u00b7 area in hectare (ha)",
            )
            for t in eb["tables"]:
                s, crops, years = t["season"], t["crops"], t["years"]
                story.append(Paragraph(esc(s.upper()), st_stitle))
                if not years:
                    story.append(Paragraph("No data in the database for this selection.", st_sub))
                    continue
                hdr_s = ps("etyh", fontName="Helvetica-Bold", fontSize=7.4, leading=9, textColor=MUTED, alignment=2)
                hdr_l = ps("etyl", fontName="Helvetica-Bold", fontSize=7.4, leading=9, textColor=MUTED)
                rows = [[Paragraph("Crop", hdr_l)] + [Paragraph(esc(str(y)), hdr_s) for y in years]]
                tot_rows = []
                for c in crops:
                    rr = [_ET_SHORT.get(c, CROP_SHORT_NAMES.get(c, c))]
                    for y in years:
                        vv = eb["data"][child][s].get((c, y))
                        rr.append("\u2014" if vv is None else _inr(vv))
                    if c.startswith("Total"):
                        tot_rows.append(len(rows))
                    rows.append(rr)
                fw = max(80, W * 0.22)
                yt = Table(rows, colWidths=[fw] + [(W - fw) / len(years)] * len(years), repeatRows=1)
                sty = [
                    ("LINEBELOW", (0, 0), (-1, 0), 1.2, GOLD),
                    ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
                    ("FONTSIZE", (0, 1), (-1, -1), 7.4),
                    ("TEXTCOLOR", (0, 1), (-1, -1), INK),
                    ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("LINEBELOW", (0, 1), (-1, -1), 0.4, LINE),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                    ("LEFTPADDING", (0, 0), (-1, -1), 3),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 3),
                ]
                for r_i in tot_rows:
                    sty += [
                        ("BACKGROUND", (0, r_i), (-1, r_i), hx("#FAF3E3")),
                        ("FONTNAME", (0, r_i), (-1, r_i), "Helvetica-Bold"),
                        ("TEXTCOLOR", (0, r_i), (-1, r_i), NAVY),
                    ]
                yt.setStyle(TableStyle(sty))
                story += [yt, Spacer(1, 8)]

    box = Table(
        [[Paragraph("Test version - not an official government document. Verify values before use.",
                    st_note)]],
        colWidths=[W],
    )
    box.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.9, LINE, 1, (3, 3)),
        ("LEFTPADDING", (0, 0), (-1, -1), 12),
        ("RIGHTPADDING", (0, 0), (-1, -1), 12),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
    ]))
    story.append(box)

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=A4,
        leftMargin=MX, rightMargin=MX, topMargin=TOP_M, bottomMargin=50,
        title=f"YES-TECH Record - {location_title} - {season} {year}",
        author="YES-TECH · MRSAC",
        subject="Crop monitoring record book report",
    )
    doc.build(story, onFirstPage=first_page, onLaterPages=later_pages)
    return buf.getvalue()


# ============================================================
# PAGE 1 — LANDING PAGE
# ============================================================

def page_one():
    stats = [
        ("🗺️", "36", "Districts covered"),
        ("🏛️", "358", "Tehsils covered"),
        ("🏛️", "8", "Agriculture divisions"),
        ("📅", "2019–26", "Season archive"),
        ("📡", "4", "Indices"),
    ]
    stat_cards = "".join(
        f'<div class="stat-card"><div class="stat-ic">{icon}</div>'
        f'<div><div class="stat-num">{number}</div>'
        f'<div class="stat-label">{label}</div></div></div>'
        for icon, number, label in stats
    )

    # HEADER + HERO (blue section) - one block so there is no gap between them
    #   * header logo (top-left)      -> YESTECH_LOGO   (see IMAGE / URL CONFIGURATION)
    #   * image right of blue section -> HERO_PHOTO_URL (see IMAGE / URL CONFIGURATION)
    #   * "Login to Dashboard" button -> link "?go=login" (opens Page 2)
    md(
        top_strip_html()
        + f"""
        <div class="brand-bar fullbleed">
            <div class="brand-left">
                {brand_logo_html()}
                <div>
                    <div class="brand-title">Yield Estimation System based on Technology (PMFBY)</div>
                    <div class="brand-sub">Pradhan Mantri Fasal Bima Yojana · Maharashtra</div>
                </div>
            </div>
            <div class="brand-actions">
                <span class="brand-note">Satellite-based crop monitoring</span>
                <a class="yt-btn yt-btn-gold" href="?go=login" target="_self">Login to Dashboard <span class="arrow">→</span></a>
                {mrsac_top_logo_html()}
            </div>
        </div>
        <section class="hero fullbleed">
            <div class="hero-grid">
                <div class="hero-copy">
                    <span class="eyebrow">● &nbsp; YES-TECH CROP MONITORING</span>
                    <div class="hero-title">
                        Turning satellite data into<br>
                        <span>field-level insight.</span>
                    </div>
                    <div class="hero-text">
                        Vegetation, moisture, rainfall and crop-condition indicators
                        for Maharashtra, from division to circle, season by season.
                    </div>
                </div>
                <div class="hero-visual-wrap">
                <div class="hero-visual">
                    <div class="hero-img" style="background-image:{HERO_BG};">
                    </div>
                    <span class="hero-chip chip-a">🛰️ Satellite-based</span>
                    <span class="hero-chip chip-b">🌾 Kharif · Rabi</span>
                </div>
                <div class="hero-tagline">
                    <span class="hero-tagline-line"></span>
                    <span class="hero-tagline-text">अवकाशातून वेध महाराष्ट्राचा</span>
                    <span class="hero-tagline-line r"></span>
                </div>
                </div>
            </div>
            <div class="hero-stats">{stat_cards}</div>
        </section>
        """
    )

    st.write("")
    left, right = st.columns([1.05, 0.95], gap="large")

    with left:
        st.markdown(
            """
            <div class="section-card">
                <div class="section-label">ABOUT THE PROJECT</div>
                <div class="section-title">A single window into seasonal crop condition.</div>
                <p class="muted">
                    YES-TECH is presented here as a satellite-based crop monitoring
                    interface for the Government of Maharashtra. The dashboard
                    organizes information at revenue-level geography and supports
                    Kharif and Rabi seasonal viewing.
                </p>
                <p class="muted">
                    Users can move from division → district → tehsil → circle,
                    choose a season and year, and open a digital record book for
                    the selected location.
                </p>
            </div>
            """,
            unsafe_allow_html=True,
        )

    with right:
        feature_items = [
            ("🌿", "NDVI & NDWI", "Vegetation vigour and moisture indicators.", "NDVI"),
            ("💧", "Rainfall & MAI", "Rainfall and moisture-adequacy views.", "Rainfall"),
            ("📊", "VCI analysis", "Crop-condition index and comparison.", "VCI"),
            ("📚", "Season records", "Kharif/Rabi records from 2019-20 to 2025-26.", "Season"),
        ]
        feature_html = '<div class="feature-grid">'
        for icon, title, desc, metric in feature_items:
            feature_html += (
                '<a class="feature-link" href="?go=login&metric=' + metric + '" target="_self">'
                '<div class="feature"><div class="feature-icon">' + icon + '</div>'
                '<h4>' + title + '</h4>'
                '<div class="muted" style="font-size:.82rem;">' + desc + '</div>'
                '</div></a>'
            )
        feature_html += "</div>"
        st.markdown(feature_html, unsafe_allow_html=True)

    # Partner strip: MRSAC logo comes from MRSAC_LOGO (IMAGE / URL CONFIGURATION)
    st.markdown(
        f"""
        <div class="partner">
            <div style="display:flex;align-items:center;gap:18px;">
                <img src="{MRSAC_LOGO}" style="width:66px;height:66px;border-radius:50%;object-fit:contain;background:#fff;padding:5px;" {_ONERR_MR}>
                <div>
                    <div style="font-family:'Space Grotesk';font-weight:800;font-size:1.05rem;">
                        Maharashtra Remote Sensing Application Centre
                    </div>
                    <div style="color:#aebbd0;font-size:.8rem;margin-top:4px;">
                        Technical & data partner for the YES-TECH programme
                    </div>
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # Footer now carries the "Login to Dashboard" button on its right side
    footer(show_login=True)


# ============================================================
# PAGE 2 — LOGIN
# ============================================================

def page_two():
    # page-specific layout: edge-to-edge, no gaps between header / split panels / footer
    st.markdown(
        """
        <style>
        :root { --pad:0px; }
        [data-testid="stMainBlockContainer"] > [data-testid="stVerticalBlock"],
        [data-testid="stMainBlockContainer"] > * > [data-testid="stVerticalBlock"] {
            gap:0 !important;
        }
        [data-testid="stHorizontalBlock"] { gap:0 !important; }
        .footer { margin-top:0; }
        @media (max-width:800px) {
            [data-testid="stHorizontalBlock"] { flex-direction:column !important; }
            [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {
                width:100% !important;
                flex:1 1 100% !important;
            }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    # Header: same YES-TECH logo as Page 1 (YESTECH_LOGO); "Home" link -> "?go=home"
    md(
        top_strip_html()
        + f"""
        <div class="brand-bar fullbleed">
            <div class="brand-left">
                {brand_logo_html()}
                <div>
                    <div class="brand-title">YES-TECH</div>
                    <div class="brand-sub">Pradhan Mantri Fasal Bima Yojana . Maharashtra </div>
                </div>
            </div>
            <div class="brand-actions">
                <span class="brand-note">MRSAC YES-TECH Portal</span>
                <a class="yt-btn yt-btn-ghost" href="?go=home" target="_self"><span class="arrow">←</span> Home</a>
                {mrsac_top_logo_html()}
            </div>
        </div>
        """
    )

    login_ok = False
    left, right = st.columns([0.88, 1.12], gap="small")

    # LEFT PANEL: MRSAC logo (MRSAC_LOGO) + partner text
    with left:
        md(
            f"""
            <div class="login-left">
                <img src="{MRSAC_LOGIN_LOGO}" class="login-logo" {_ONERR_MR}>
                <div class="mrsac-name">
                    Maharashtra Remote Sensing Application Centre
                </div>
                <div class="mrsac-city">Nagpur</div>
                <div style="width:60px;height:2px;background:{COLORS["gold"]};margin:22px 0;border-radius:10px;"></div>
                <div class="login-partner-line">
                    Technical and data partner for the YES-TECH crop monitoring
                    programme, Government of Maharashtra.
                </div>
            </div>
            """
        )

    with right:
        with st.container(key="loginform"):
            st.markdown(
                f"""
                <div style="color:{COLORS["gold2"]};font-size:.76rem;font-weight:800;letter-spacing:.05em;">
                    SIGN IN
                </div>
                <div style="font-family:'Space Grotesk';font-size:2rem;font-weight:800;color:{COLORS["navy"]};margin-top:7px;">
                    Welcome back
                </div>
                <div style="color:{COLORS["muted"]};font-size:.88rem;margin-bottom:22px;">
                    Enter your credentials to access the YES-TECH crop monitoring dashboard.
                </div>
                """,
                unsafe_allow_html=True,
            )

            username = st.text_input("Username", placeholder="Enter username", key="login_username")
            password = st.text_input(
                "Password",
                type="password",
                placeholder="Enter password",
                key="login_password",
            )

            if st.button("LOGIN  →", width="stretch", key="login_btn"):
                auth = db.authenticate(username, password)     # user name + password come from the database
                if auth["ok"]:
                    st.session_state.logged_in = True
                    st.session_state.user = auth["user"]["display_name"]
                    st.session_state.login_status = ""
                    login_ok = True
                else:
                    time.sleep(0.6)       # slows down password guessing
                    st.session_state.login_status = "dberror" if auth["error"] == "db" else "error"

            if st.session_state.login_status == "error" and not login_ok:
                st.markdown(
                    '<div class="status-error">✕ Login failed — Please check username and password.</div>',
                    unsafe_allow_html=True,
                )
            elif st.session_state.login_status == "dberror" and not login_ok:
                st.markdown(
                    '<div class="status-error">✕ Cannot reach the database — please check the connection settings (.env) and try again.</div>',
                    unsafe_allow_html=True,
                )

    # Login success: centered message, then the dashboard opens automatically
    if login_ok:
        login_success_screen(st.session_state.user)
        time.sleep(LOGIN_REDIRECT_SECONDS)
        go(5 if st.session_state.requested_metric else 3)

    footer()


# ============================================================
# JARVIS AI ASSISTANT FUNCTIONS
# ============================================================

def _apply_location_to_filters(loc: Dict[str, Any]):
    """Apply the location and crop discussed in JARVIS directly to dashboard filters."""
    div = loc.get("division")
    dist = loc.get("district")
    teh = loc.get("tehsil")
    circ = loc.get("circle")
    season = loc.get("season")
    year = loc.get("year")
    crop = loc.get("crop")

    tree = load_location_tree_from_db()
    if div and div in tree:
        st.session_state.division_select = div
        districts = list(tree[div].keys())
        if dist and dist in districts:
            st.session_state.district_select = dist
            tehsils = list(tree[div][dist].keys())
            if teh and teh in tehsils:
                st.session_state.tehsil_select = teh
                circles = tree[div][dist][teh]
                if circ and circ in circles:
                    st.session_state.circle_select = circ
                else:
                    st.session_state.circle_select = "Select circle"
            else:
                st.session_state.tehsil_select = "Select tehsil"
                st.session_state.circle_select = "Select circle"
        else:
            st.session_state.district_select = "Select district"
            st.session_state.tehsil_select = "Select tehsil"
            st.session_state.circle_select = "Select circle"

    if season in ["Kharif", "Rabi"]:
        st.session_state.season_radio = season
        avail_years = years_for_season(season)
        if year not in avail_years and year:
            try:
                year = _rabi_year_label(int(str(year).split("-")[0]))
            except Exception:
                pass
        if year in avail_years:
            st.session_state.year_select = year
        if crop and crop in crops_for_season(season):
            st.session_state.crop_select = crop

    st.session_state.book_open = True
    st.rerun()


def _send_jarvis_query(query: str, user_name: str):
    """Process a user question through JARVIS and append to chat history."""
    if "jarvis_messages" not in st.session_state:
        st.session_state.jarvis_messages = []
    st.session_state.jarvis_messages.append({"role": "user", "content": query, "location_data": None})
    with st.spinner("🤖 JARVIS is checking the records..."):
        res = jarvis.answer_query(query, user_name, history=st.session_state.jarvis_messages[:-1])
    st.session_state.jarvis_messages.append({
        "role": "assistant",
        "content": res["text"],
        "location_data": res.get("location_data"),
        "typed": False,          # -> shown with the typing effect once, then as normal text
    })


def _jarvis_greeting(user_name: str) -> str:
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


def _jarvis_clear_chat(user_name: str):
    """Clear button callback: resets the chat instantly (no typing effect, no extra rerun)."""
    st.session_state.jarvis_messages = [
        {
            "role": "assistant",
            "content": _jarvis_greeting(user_name),
            "location_data": None,
            "greeting": True,
            "typed": True,
        }
    ]


@st.fragment
def _jarvis_nav_button():
    """Header 'Ask JARVIS' button: a fragment, so opening JARVIS does not re-run the whole page."""
    if st.button("🤖 Ask JARVIS", width="stretch", key="jarvis_nav_btn"):
        st.session_state["_jarvis_fresh"] = True      # greeting is typed out once each time JARVIS is opened
        render_jarvis_dialog()


@st.fragment
def _jarvis_floating_launcher():
    """Floating 'Chat with JARVIS' button: a fragment, so opening JARVIS does not re-run the whole page."""
    st.markdown('<div class="jarvis-launcher-wrap"></div>', unsafe_allow_html=True)
    if st.button("🤖 Chat with JARVIS", key="jarvis_floating_btn", help="Open JARVIS AI Agricultural Assistant"):
        render_jarvis_dialog()


@st.dialog("🤖 JARVIS · Agricultural AI Assistant", width="small")
def render_jarvis_dialog():
    """Render the interactive JARVIS assistant dialog with quick prompts and chat history."""
    user_name = st.session_state.get("user") or "YesTech"

    # Initialize greeting if conversation is empty
    if "jarvis_messages" not in st.session_state or not st.session_state.jarvis_messages:
        st.session_state.jarvis_messages = [
            {
                "role": "assistant",
                "content": _jarvis_greeting(user_name),
                "location_data": None,
                "greeting": True,
                "typed": False,
            }
        ]
    # Every time JARVIS is opened, refresh the welcome message to the current time of day
    # (Good morning / afternoon / evening + "How can I help you today?")
    _first_msg = st.session_state.jarvis_messages[0]
    if _first_msg.get("role") == "assistant" and (
        _first_msg.get("greeting") or "Crop Monitoring System" in str(_first_msg.get("content", ""))[:300]
    ):
        _first_msg["content"] = _jarvis_greeting(user_name)
        _first_msg["greeting"] = True
        # type the welcome out only when JARVIS was just opened and the chat is still empty
        if st.session_state.pop("_jarvis_fresh", False):
            _first_msg["typed"] = len(st.session_state.jarvis_messages) > 1

    # Header / description
    st.markdown('<div class="jv-sub"><span class="jv-dot"></span><span>Online · Ask JARVIS about any Division, District, Tehsil, Circle, Crop, or Satellite Index.</span></div>', unsafe_allow_html=True)


    # Chat history box
    chat_box = st.container(height=400, border=False, key="jv_chat_box")
    # keep the chat scrolled to the newest message (also while the reply is being typed out)
    _typing_now = any(m.get("role") == "assistant" and not m.get("typed", True)
                      for m in st.session_state.jarvis_messages)
    jarvis.follow_latest(8 if _typing_now else 3)
    with chat_box:
        for i, msg in enumerate(st.session_state.jarvis_messages):
            with st.chat_message(msg["role"], avatar="🤖" if msg["role"] == "assistant" else None):
                st.markdown('<div class="jv-name">JARVIS</div>' if msg["role"] == "assistant"
                            else '<div class="jv-name jv-you">You</div>', unsafe_allow_html=True)
                if msg["role"] == "assistant" and not msg.get("typed", True):
                    st.write_stream(jarvis.stream_text(msg["content"]))   # ChatGPT-style typing
                    msg["typed"] = True
                else:
                    st.markdown(msg["content"])
                if msg.get("location_data"):
                    loc = msg["location_data"]
                    loc_label = loc.get("circle") or loc.get("tehsil") or loc.get("district") or loc.get("division")
                    if st.button(f"📖 Load {loc_label} in 3D Record Book", key=f"apply_loc_{i}"):
                        _apply_location_to_filters(loc)

    # Input and controls
    input_col, clear_col = st.columns([5, 1])
    with input_col:
        user_prompt = st.chat_input("Ask about any location, crop, or index...")
    with clear_col:
        st.button("Clear", width="stretch", key="clear_chat_btn", help="Reset conversation",
                  on_click=_jarvis_clear_chat, args=(user_name,))

    if user_prompt:
        _send_jarvis_query(user_prompt, user_name)
        st.rerun(scope="fragment")  # refresh only the dialog -> it stays open


# ============================================================
# PAGE 3 — DASHBOARD
# ============================================================

# ============================================================
# PAGE 3 — MAHARASHTRA LIVE CROP MAP (added)
# ------------------------------------------------------------
# Real interactive map at the bottom of Page 3.
#   * Division selected -> all its districts outlined + coloured by crop
#     total; side panel = the division's ALL-crop / ALL-year / BOTH-season
#     sum from the database (same source as the record book).
#   * Click a district  -> zoom to it, panel shows only that district.
#   * Tehsil / Circle selected above -> zoom to it, panel shows its sum.
#   * Search (bar on the map, or the "Search location" box above it) ->
#     zoom to the place AND show its crop sums + crop-mix charts.
# Free stack only: Leaflet + Esri / OpenStreetMap tiles + Nominatim.
# No API key and no extra Python package.
# ============================================================

MAP_HEIGHT_PX = 920


# 1 hectare = 2.47 acre on the Page-3 map (same value as the record book)
MAP_HECTARE_TO_ACRE = HECTARE_TO_ACRE


@st.cache_data(show_spinner=False)
def _map_entity_grid_v3(division, district, tehsil, circle):
    """Crop area (hectare) of ONE Division / District / Tehsil / Circle for every
    season, year and crop: grid[season][year][crop]  (None = no record).
    Values come from the database through get_crop_area(), exactly like the
    record book. This is read from the database once per place; the map then
    adds up whatever Season / Year / Crop is selected (see
    _map_entity_summary_v2), so changing a filter does not query again.

    The 'Total ...' rows are never allowed to be smaller than the sum of the
    individual crops of the same year: if the database total is empty / 0
    while individual crops (e.g. Paddy) have data, the total is rebuilt from
    the individual crops."""
    out = {}
    for s, crops in (("Kharif", KHARIF_CROPS), ("Rabi", RABI_CROPS)):
        years = list(years_for_season(s))
        indiv = [c for c in crops if not c.startswith("Total")]
        totals = [c for c in crops if c.startswith("Total")]
        grid = {}
        for c in crops:
            for y in years:
                try:
                    area, _lvl = get_crop_area(division, district, tehsil, circle, y, s, c)
                except Exception:
                    area = None
                grid[(c, y)] = float(area) if area is not None else None

        # fix every Total row, year by year
        for y in years:
            ind_vals = [grid[(c, y)] for c in indiv if grid[(c, y)] is not None]
            ind_sum = sum(ind_vals) if ind_vals else None
            prev_total = None
            for t in totals:  # one Kharif total ("Total Kharif Crops") + "Total Rabi Crops"
                db_val = grid[(t, y)]
                cands = [v for v in (db_val, ind_sum, prev_total) if v is not None]
                grid[(t, y)] = max(cands) if cands else None
                prev_total = grid[(t, y)]

        out[s] = {str(y): {c: grid[(c, y)] for c in crops} for y in years}
    return out


def _map_year_key(year_sel):
    """Year chosen in the Year box -> the year label used in the grid."""
    if year_sel in YEARS:
        return year_sel
    try:
        lbl = _rabi_year_label(int(str(year_sel).split("-")[0]))
        return lbl if lbl in YEARS else str(year_sel)
    except Exception:
        return str(year_sel)


def _map_selected_seasons(season_sel, crop_sel):
    """Seasons the map shows for the current Season / Crop selection."""
    seasons = ["Kharif", "Rabi"] if season_sel == ALL_SEASONS else [season_sel]
    if crop_sel != ALL_CROPS:
        keep = [s for s in seasons
                if crop_sel in (KHARIF_CROPS if s == "Kharif" else RABI_CROPS)]
        seasons = keep or seasons
    return seasons


def _map_entity_summary_v2(division, district, tehsil, circle,
                           season_sel=ALL_SEASONS, year_sel=ALL_YEARS, crop_sel=ALL_CROPS):
    """Crop area (hectare) for one Division / District / Tehsil / Circle
    (None = whole parent) exactly as selected on the page:
      Season : All -> Kharif + Rabi, or only Kharif / only Rabi
      Year   : All Years -> every year added together, or that one year only
      Crop   : All Crops -> every crop (+ season totals), or that one crop only
    Returns {'seasons': {season: {crop: ha}}, 'years': {season: {year: ha}}}."""
    grid = _map_entity_grid_v3(division, district, tehsil, circle)
    shown = _map_selected_seasons(season_sel, crop_sel)
    out = {"seasons": {}, "years": {}}
    for s, crops in (("Kharif", KHARIF_CROPS), ("Rabi", RABI_CROPS)):
        if s not in shown:
            out["seasons"][s] = {}
            out["years"][s] = {}
            continue
        if year_sel == ALL_YEARS:
            yrs = [str(y) for y in years_for_season(s)]
        else:
            yrs = [_map_year_key(year_sel)]
        yrs = [y for y in yrs if y in grid[s]]
        want = list(crops) if crop_sel == ALL_CROPS else [crop_sel]
        crop_sums = {}
        for c in want:
            vals = [grid[s][y][c] for y in yrs if grid[s][y].get(c) is not None]
            crop_sums[c] = round(sum(vals), 2) if vals else None
        if crop_sel == ALL_CROPS:
            total_crop = "Total Kharif Crops" if s == "Kharif" else "Total Rabi Crops"
        else:
            total_crop = crop_sel
        year_totals = {}
        for y in yrs:
            v = grid[s][y].get(total_crop)
            if v is not None:
                year_totals[y] = round(v, 2)
        out["seasons"][s] = crop_sums
        out["years"][s] = year_totals
    return out


# ADDED: hover cards of the map (district + tehsil): highest / lowest crop,
# 5-year average and the 6th / 7th year compared with it.
CARD_SKIP_CROPS = ("Other Kharif Crops", "Other Rabi Crops")  # mixed groups, not one crop


def _map_crop_card(summaries):
    """Highest and lowest crop of one District / Tehsil, separately for Kharif
    and Rabi, ranked by the average area of the first 5 years. `summaries[(season, year)]` is the result of
    db.get_location_crops_summary() (also used by the record book). None = the database has no crop area for this place."""
    base_years, later_years = YEARS[:5], YEARS[5:7]
    out = {}
    for season, crops in (("Kharif", KHARIF_CROPS), ("Rabi", RABI_CROPS)):
        rows = []
        for crop in crops:
            if crop.startswith("Total") or crop in CARD_SKIP_CROPS:
                continue
            area = {}
            for y in base_years + later_years:
                v = (summaries.get((season, y)) or {}).get(crop)
                area[y] = float(v) if v is not None else None
            base = [area[y] for y in base_years if area[y] is not None]
            if not base:
                continue
            avg = sum(base) / len(base)
            if round(avg) < 1:          # crop is not grown here
                continue
            later = []
            for y in later_years:
                v = area[y]
                later.append({
                    "year": y,
                    "area": None if v is None else _inr(v),
                    "pct": None if v is None else round((v - avg) / avg * 100, 1),
                })
            rows.append({"crop": CROP_SHORT_NAMES.get(crop, crop),
                         "avg_raw": avg, "avg": _inr(avg), "n": len(base), "later": later})
        if rows:
            rows.sort(key=lambda r: r["avg_raw"], reverse=True)
            out[season] = {"high": rows[0], "low": rows[-1] if len(rows) > 1 else None}
    return out or None


def _map_district_cards(tree) -> dict:
    """District cards, keyed 'division|district|'. They reuse the district grids
    that the map has already read, so they cost no extra database query."""
    cards = {}
    for dv, dists in tree.items():
        for ds in dists:
            grid = _map_entity_grid_v3(dv, ds, None, None)
            cards[f"{dv}|{ds}|"] = _map_crop_card(
                {(s, y): grid[s][y] for s in grid for y in grid[s]})
    return cards


@st.cache_data(show_spinner=False)
def _map_tehsil_cards(division, district, tehsils) -> dict:
    """Tehsil cards of ONE district, read only when that district is viewed."""
    cards = {}
    for th in tehsils:
        summaries = {(s, y): db.get_location_crops_summary(division, district, th, None, y, s)
                     for s in ("Kharif", "Rabi") for y in YEARS[:7]}
        cards[f"{division}|{district}|{th}"] = _map_crop_card(summaries)
    return cards


# The map sits in a very small Streamlit component. It lets the map ask for the
# tehsil cards of a district without reloading the map or the page.
_MAP_BRIDGE_HTML = """<!DOCTYPE html>
<html><body style="margin:0"><iframe id="m" style="border:0;width:100%;display:block"></iframe>
<script>
(function () {
  var f = document.getElementById('m'), last = null, cards = null;
  function send(type, data) { window.parent.postMessage(Object.assign({ isStreamlitMessage: true, type: type }, data), '*'); }
  function push() { if (cards && f.contentWindow) { f.contentWindow.postMessage({ yt: 'cards', cards: cards }, '*'); } }
  window.addEventListener('message', function (ev) {
    var d = ev.data || {};
    if (ev.source === f.contentWindow) {
      if (d.yt === 'need') { send('streamlit:setComponentValue', { value: d.key, dataType: 'json' }); }
      if (d.yt === 'ready') { push(); }
      return;
    }
    if (d.type !== 'streamlit:render') { return; }
    cards = d.args.cards;
    f.style.height = d.args.height + 'px';
    if (d.args.html !== last) { last = d.args.html; f.srcdoc = last; } else { push(); }
    send('streamlit:setFrameHeight', { height: d.args.height });
  });
  send('streamlit:componentReady', { apiVersion: 1 });
})();
</script></body></html>"""


@st.cache_resource(show_spinner=False)
def _map_component():
    folder = Path(tempfile.mkdtemp(prefix="yt_map_"))
    (folder / "index.html").write_text(_MAP_BRIDGE_HTML, encoding="utf-8")
    return components.declare_component("yt_crop_map", path=str(folder))


@st.fragment      # a tehsil request re-runs only the map, not the whole page
def show_crop_map(map_html, tree, district_cards):
    wanted = st.session_state.setdefault("map_card_districts", [])
    asked = st.session_state.get("yt_crop_map")
    if asked and asked not in wanted:
        wanted.append(asked)
    cards = dict(district_cards["cards"])
    for item in wanted:
        dv, ds = item.split("|", 1)
        if ds in tree.get(dv, {}):
            cards.update(_map_tehsil_cards(dv, ds, tuple(tree[dv][ds])))
    _map_component()(
        html=map_html, height=MAP_HEIGHT_PX, key="yt_crop_map", default=None,
        cards={"cards": cards, "base_label": district_cards["base_label"],
               "years": district_cards["years"]},
    )


def build_map_search_index(location_tree) -> list:
    """Flat list of every searchable place (division / district / tehsil /
    circle) with a readable label, for the 'Search location' box."""
    items = []
    for div, dists in location_tree.items():
        items.append({"level": "Division", "name": div, "division": div,
                      "district": "", "tehsil": "", "circle": "",
                      "label": f"{div} — Division"})
    for div, dists in location_tree.items():
        for dist in dists:
            items.append({"level": "District", "name": dist, "division": div,
                          "district": dist, "tehsil": "", "circle": "",
                          "label": f"{dist} — District ({div} Division)"})
    for div, dists in location_tree.items():
        for dist, tehs in dists.items():
            for teh in tehs:
                items.append({"level": "Tehsil", "name": teh, "division": div,
                              "district": dist, "tehsil": teh, "circle": "",
                              "label": f"{teh} — Tehsil ({dist}, {div})"})
    for div, dists in location_tree.items():
        for dist, tehs in dists.items():
            for teh, circs in tehs.items():
                for circ in circs:
                    items.append({"level": "Circle", "name": circ, "division": div,
                                  "district": dist, "tehsil": teh, "circle": circ,
                                  "label": f"{circ} — Circle ({teh}, {dist})"})
    return items


def _merge_map_summaries(items) -> dict:
    """Add several entity summaries together (used for the whole-Maharashtra
    sum = every division's all-crop / all-year / both-season totals)."""
    out = {"seasons": {}, "years": {}}
    for s in ("Kharif", "Rabi"):
        crops, yrs = {}, {}
        for it in items:
            for c, v in (it["seasons"].get(s) or {}).items():
                if v is not None:
                    crops[c] = crops.get(c, 0.0) + v
                else:
                    crops.setdefault(c, None)
            for y, v in (it["years"].get(s) or {}).items():
                yrs[y] = yrs.get(y, 0.0) + v
        out["seasons"][s] = {c: (round(v, 2) if v is not None else None) for c, v in crops.items()}
        out["years"][s] = {y: round(v, 2) for y, v in yrs.items()}
    return out


def _map_total_keys(crop_sel):
    """Row of each season that the map treats as 'the total' of the selection."""
    tk = {"Kharif": "Total Kharif Crops", "Rabi": "Total Rabi Crops"}
    if crop_sel != ALL_CROPS:
        if crop_sel in KHARIF_CROPS:
            tk["Kharif"] = crop_sel
        if crop_sel in RABI_CROPS:
            tk["Rabi"] = crop_sel
    return tk


def build_map_crop_data(location_tree, division, district, tehsil, circle,
                        search_target=None, search_index=None,
                        season_sel=ALL_SEASONS, year_sel=ALL_YEARS, crop_sel=ALL_CROPS) -> dict:
    """Everything the map needs from the database for the current selection.
    `summaries` holds the sums for the Season / Year / Crop chosen on the page
    (All / All Years / All Crops = every crop, every year, both seasons),
    keyed 'division|district|tehsil|circle', for: every division, every district,
    the tehsils of the selected district, the selected tehsil/circle and
    the searched place."""
    summaries = {}

    def put(dv, ds=None, th=None, ci=None):
        k = "|".join([dv or "", ds or "", th or "", ci or ""])
        if k not in summaries:
            summaries[k] = _map_entity_summary_v2(dv, ds, th, ci, season_sel, year_sel, crop_sel)

    for dv, dists in location_tree.items():
        put(dv)
        for ds in dists:
            put(dv, ds)
    if division and district and division in location_tree:
        for th in location_tree[division].get(district, {}):
            put(division, district, th)
    if division and district and tehsil:
        put(division, district, tehsil, circle)
    if search_target:
        put(search_target["division"], search_target["district"] or None,
            search_target["tehsil"] or None, search_target["circle"] or None)

    order = list(location_tree[division].keys()) if division in location_tree else []
    index = [[e["level"], e["name"], e["division"], e["district"], e["tehsil"], e["circle"]]
             for e in (search_index or [])]
    return {
        "division": division or "", "district": district or "",
        "tehsil": tehsil or "", "circle": circle or "",
        "order": order, "summaries": summaries, "index": index,
        "division_names": list(location_tree.keys()),
        "state_summary": _merge_map_summaries(
            [summaries[dv + "|||"] for dv in location_tree.keys()]
        ),
        "search": ({k: search_target[k] for k in
                    ("level", "name", "division", "district", "tehsil", "circle")}
                   if search_target else None),
        "acre": MAP_HECTARE_TO_ACRE,
        "total_keys": _map_total_keys(crop_sel),
        "sel": {"season": season_sel, "year": year_sel, "crop": crop_sel,
                "seasons": _map_selected_seasons(season_sel, crop_sel),
                "year_range": f"{YEARS[0]} to {YEARS[-1]}"},
    }


# ============================================================
# PAGE 3 — KHARIF CROP TIFF  ->  THEMATIC LAYER ON THE MAP (added)
# ------------------------------------------------------------
# A division-wise Kharif crop TIFF (GeoTIFF, one class value per
# crop) can be uploaded above the map. The picture is placed on the
# map at the file's own location (zooms there automatically); every
# colour = one crop. Crop name / colour of every class value comes
# from the file's ATTRIBUTE TABLE:
#   1) a raster attribute table found inside the TIFF itself
#      (PAM / GDAL_METADATA XML, colour-map palette), or
#   2) the side files that ArcGIS / QGIS / GDAL write next to the TIFF
#      (.tif.aux.xml, .tif.vat.dbf, .dbf or .csv) - they can be selected
#      together with the TIFF in the same upload box.
# A legend (colour -> crop, class value, area, share) is drawn on the map.
# Needs: tifffile (+ imagecodecs). It is installed automatically once,
# the same way reportlab is.
# ============================================================

TIFF_MAX_PIXELS = 3000      # longest side of the picture drawn on the map
TIFF_MAX_CLASSES = 400      # more distinct values than this = not a crop-class raster
TIFF_LEGEND_ROWS = 60
_TIFF_NODATA_NAME = re.compile(
    r"^\s*(no\s*-?\s*data|nodata|null|none|background|unclassified|unknown|n/?a|outside|mask)\s*$",
    re.I,
)
# Standard Kharif crop classes of the YES-TECH crop-wise TIFFs: pixel value -> (crop name, crop code,
# colour). Used ONLY when no attribute table can be read from / with the TIFF, and only when BOTH the
# class value and the colour stored in the TIFF match.
_TIFF_KNOWN_KHARIF = {
    1: ("Paddy", "KH01", (121, 255, 0)),
    2: ("Cotton+Tur", "KH18", (255, 255, 0)),
    3: ("Soybean+Tur", "KH19", (159, 31, 235)),
    4: ("Soybean+Short Duration", "KH20", (255, 159, 0)),
    5: ("Maize+Bajara+Jowar", "KH21", (255, 192, 197)),
    6: ("Other Kharif Crops", "KH22", (0, 0, 255)),
}
_TIFF_CLASS_COLORS = [
    "#2e7d32", "#f9a825", "#d84315", "#1565c0", "#6a1b9a", "#00838f", "#ad1457", "#9e9d24",
    "#4e342e", "#ef6c00", "#558b2f", "#0277bd", "#c62828", "#7b1fa2", "#00695c", "#f57f17",
    "#283593", "#8d6e63", "#43a047", "#e91e63", "#26c6da", "#ab47bc", "#ffb300", "#5c6bc0",
]


def _tiff_auto_color(i: int) -> str:
    if i < len(_TIFF_CLASS_COLORS):
        return _TIFF_CLASS_COLORS[i]
    import colorsys
    h = (i * 0.61803398875) % 1.0
    r, g, b = colorsys.hsv_to_rgb(h, 0.65, 0.85)
    return "#%02x%02x%02x" % (int(r * 255), int(g * 255), int(b * 255))


def _tiff_hex(rgb) -> str:
    return "#%02x%02x%02x" % tuple(int(max(0, min(255, round(float(c))))) for c in rgb[:3])


def _tiff_rgb(hexcol: str):
    h = hexcol.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _ensure_tiff_libs() -> bool:
    """True when 'tifffile' can be imported. If it is missing, one automatic
    install (tifffile + imagecodecs) is tried into the SAME Python that is
    running this app, then the import is tried again."""
    import importlib
    import subprocess

    try:
        import tifffile  # type: ignore  # noqa: F401
        return True
    except ImportError:
        pass
    if st.session_state.get("_tifffile_install_tried", False):
        return False
    st.session_state["_tifffile_install_tried"] = True
    for pkgs in (["tifffile", "imagecodecs"], ["tifffile"]):
        try:
            subprocess.run(
                [sys.executable, "-m", "pip", "install", *pkgs],
                check=True, capture_output=True, timeout=300,
            )
            importlib.invalidate_caches()
            import tifffile  # type: ignore  # noqa: F401
            return True
        except Exception:
            continue
    return False


# ---------------- map projections (no extra package needed) ----------------

def _tm_pair(lon0, k0, e0, n0, a=6378137.0, f=1 / 298.257223563):
    """Transverse Mercator (Kruger n-series, sub-metre). Returns (forward, inverse):
    forward(lon, lat degrees) -> (x, y metres);  inverse(x, y) -> (lon, lat)."""
    import numpy as np
    n = f / (2 - f)
    A = a / (1 + n) * (1 + n ** 2 / 4 + n ** 4 / 64)
    al = [n / 2 - 2 * n ** 2 / 3 + 5 * n ** 3 / 16 + 41 * n ** 4 / 180,
          13 * n ** 2 / 48 - 3 * n ** 3 / 5 + 557 * n ** 4 / 1440,
          61 * n ** 3 / 240 - 103 * n ** 4 / 140,
          49561 * n ** 4 / 161280]
    be = [n / 2 - 2 * n ** 2 / 3 + 37 * n ** 3 / 96 - n ** 4 / 360,
          n ** 2 / 48 + n ** 3 / 15 - 437 * n ** 4 / 1440,
          17 * n ** 3 / 480 - 37 * n ** 4 / 840,
          4397 * n ** 4 / 161280]
    de = [2 * n - 2 * n ** 2 / 3 - 2 * n ** 3 + 116 * n ** 4 / 45,
          7 * n ** 2 / 3 - 8 * n ** 3 / 5 - 227 * n ** 4 / 45,
          56 * n ** 3 / 15 - 136 * n ** 4 / 35,
          4279 * n ** 4 / 630]
    e = math.sqrt(f * (2 - f))

    def fwd(lon, lat):
        phi = np.radians(lat)
        lam = np.radians(np.asarray(lon, dtype=float) - lon0)
        s = np.sin(phi)
        t = np.sinh(np.arctanh(s) - e * np.arctanh(e * s))
        xi0 = np.arctan2(t, np.cos(lam))
        eta0 = np.arctanh(np.sin(lam) / np.sqrt(1 + t * t))
        xi, eta = xi0.copy(), eta0.copy()
        for j, c in enumerate(al, start=1):
            xi = xi + c * np.sin(2 * j * xi0) * np.cosh(2 * j * eta0)
            eta = eta + c * np.cos(2 * j * xi0) * np.sinh(2 * j * eta0)
        return e0 + k0 * A * eta, n0 + k0 * A * xi

    def inv(x, y):
        xi0 = (np.asarray(y, dtype=float) - n0) / (k0 * A)
        eta0 = (np.asarray(x, dtype=float) - e0) / (k0 * A)
        xi, eta = xi0.copy(), eta0.copy()
        for j, c in enumerate(be, start=1):
            xi = xi - c * np.sin(2 * j * xi0) * np.cosh(2 * j * eta0)
            eta = eta - c * np.cos(2 * j * xi0) * np.sinh(2 * j * eta0)
        chi = np.arcsin(np.sin(xi) / np.cosh(eta))
        phi = chi.copy()
        for j, c in enumerate(de, start=1):
            phi = phi + c * np.sin(2 * j * chi)
        lam = np.arctan2(np.sinh(eta), np.cos(xi))
        return lon0 + np.degrees(lam), np.degrees(phi)

    return fwd, inv


def _utm_pair(zone: int, south: bool = False):
    return _tm_pair((zone - 1) * 6 - 180 + 3, 0.9996, 500000.0, 10000000.0 if south else 0.0)


def _webmerc_pair():
    import numpy as np
    R = 6378137.0

    def fwd(lon, lat):
        x = R * np.radians(lon)
        y = R * np.log(np.tan(np.pi / 4 + np.radians(lat) / 2))
        return x, y

    def inv(x, y):
        lon = np.degrees(np.asarray(x, dtype=float) / R)
        lat = np.degrees(2 * np.arctan(np.exp(np.asarray(y, dtype=float) / R)) - np.pi / 2)
        return lon, lat

    return fwd, inv


_TIFF_INDIAN_UTM = {24343: 43, 24344: 44, 24345: 45, 24346: 46, 24347: 47, 24348: 48,
                    24047: 47, 24048: 48}


def _tiff_pyproj_pair(src):
    """Any other coordinate system: use pyproj when it is available
    (one automatic install attempt, like reportlab)."""
    import importlib
    import subprocess
    try:
        import pyproj  # type: ignore  # noqa: F401
    except ImportError:
        if st.session_state.get("_pyproj_install_tried", False):
            return None
        st.session_state["_pyproj_install_tried"] = True
        try:
            subprocess.run([sys.executable, "-m", "pip", "install", "pyproj"],
                           check=True, capture_output=True, timeout=300)
            importlib.invalidate_caches()
            import pyproj  # type: ignore  # noqa: F401
        except Exception:
            return None
    try:
        crs = pyproj.CRS.from_user_input(src)
        to_ll = pyproj.Transformer.from_crs(crs, 4326, always_xy=True)
        from_ll = pyproj.Transformer.from_crs(4326, crs, always_xy=True)
        return (lambda lon, lat: from_ll.transform(lon, lat)), (lambda x, y: to_ll.transform(x, y))
    except Exception:
        return None


def _tiff_geokeys(tags) -> dict:
    out = {}
    t = tags.get(34735)
    if t is None:
        return out
    kd = [int(x) for x in t.value]
    n = kd[3] if len(kd) >= 4 else 0
    dbl = tags.get(34736)
    dbl = list(dbl.value) if dbl is not None else []
    asc = tags.get(34737)
    asc = asc.value if asc is not None else ""
    for i in range(n):
        base = 4 + 4 * i
        if base + 3 >= len(kd):
            break
        key, loc, cnt, off = kd[base:base + 4]
        if loc == 0:
            out[key] = off
        elif loc == 34736:
            out[key] = dbl[off] if off < len(dbl) else None
        elif loc == 34737:
            out[key] = str(asc)[off:off + cnt].rstrip("|") if isinstance(asc, str) else ""
        else:
            out[key] = off
    return out


def _tiff_affine(tags, keys):
    scale, tie, trans = tags.get(33550), tags.get(33922), tags.get(34264)
    if trans is not None:
        m = [float(x) for x in trans.value]
        a, b, d, e, f, h = m[0], m[1], m[3], m[4], m[5], m[7]
    elif scale is not None and tie is not None:
        sc = [float(x) for x in scale.value]
        tp = [float(x) for x in tie.value]
        if len(tp) > 6:
            raise ValueError("the TIFF uses several tie-points (GCPs) - please save it as a normal GeoTIFF")
        i, j, _k, x, y, _z = tp[:6]
        a, b, d, e, f, h = sc[0], 0.0, x - i * sc[0], 0.0, -sc[1], y + j * sc[1]
    else:
        raise ValueError("this TIFF has no geo-referencing (it is not a GeoTIFF), so its location on the map cannot be found")
    if keys.get(1025) == 2:      # PixelIsPoint -> corner of the pixel
        d -= 0.5 * (a + b)
        h -= 0.5 * (e + f)
    return a, b, d, e, f, h


def _tiff_crs(keys, affine):
    """-> (forward, inverse, is_geographic, label)"""
    a, b, d, e, f, h = affine
    model, proj, geog = keys.get(1024), keys.get(3072), keys.get(2048)
    ident = (lambda x, y: (x, y))
    if model == 2 or (not proj and geog):
        return ident, ident, True, f"geographic EPSG:{geog or 4326}"
    cit = " ".join(str(keys.get(k) or "") for k in (1026, 3073, 2049))
    if proj and proj != 32767:
        if 32601 <= proj <= 32660:
            fw, iv = _utm_pair(proj - 32600)
            return fw, iv, False, f"EPSG:{proj} (UTM {proj - 32600}N)"
        if 32701 <= proj <= 32760:
            fw, iv = _utm_pair(proj - 32700, True)
            return fw, iv, False, f"EPSG:{proj} (UTM {proj - 32700}S)"
        if proj in _TIFF_INDIAN_UTM:
            fw, iv = _utm_pair(_TIFF_INDIAN_UTM[proj])
            return fw, iv, False, f"EPSG:{proj} (UTM {_TIFF_INDIAN_UTM[proj]}N)"
        if proj in (3857, 900913, 3785, 102100, 102113):
            fw, iv = _webmerc_pair()
            return fw, iv, False, "Web Mercator"
        pair = _tiff_pyproj_pair(f"EPSG:{proj}")
        if pair:
            return pair[0], pair[1], False, f"EPSG:{proj}"
        raise ValueError(
            f"coordinate system EPSG:{proj} is not supported here - save the TIFF in WGS84 (EPSG:4326) "
            "or UTM 43N / 44N (EPSG:32643 / 32644), or run  pip install pyproj"
        )
    m = re.search(r"UTM\s*(?:zone)?\s*(\d{1,2})\s*([NS])?", cit, re.I)
    if m:
        south = (m.group(2) or "N").upper() == "S"
        fw, iv = _utm_pair(int(m.group(1)), south)
        return fw, iv, False, f"UTM {m.group(1)}{'S' if south else 'N'}"
    # no usable key at all: plain longitude / latitude if the numbers fit
    if abs(d) <= 180 and abs(h) <= 90:
        return ident, ident, True, "assumed geographic (lon/lat)"
    raise ValueError("the coordinate system of this TIFF could not be identified")


# ---------------- attribute tables (RAT / DBF / CSV) ----------------

def _read_dbf(data: bytes):
    """Small dBase III/IV reader (ArcGIS .vat.dbf)."""
    import struct
    import pandas as pd
    nrec, hlen, rlen = struct.unpack("<IHH", data[4:12])
    fields, pos = [], 32
    while pos + 32 <= len(data) and data[pos] != 0x0D:
        name = data[pos:pos + 11].split(b"\x00")[0].decode("latin-1").strip()
        ftype = chr(data[pos + 11])
        flen = data[pos + 16]
        fields.append((name, ftype, flen))
        pos += 32
    rows = []
    for i in range(nrec):
        rec = data[hlen + i * rlen: hlen + (i + 1) * rlen]
        if len(rec) < rlen or rec[:1] == b"*":
            continue
        off, row = 1, []
        for name, ftype, flen in fields:
            raw = rec[off:off + flen]
            off += flen
            try:
                txt = raw.decode("utf-8")
            except UnicodeDecodeError:
                txt = raw.decode("cp1252", errors="replace")
            txt = txt.replace("\x00", "").strip()
            if ftype in ("N", "F"):
                try:
                    row.append(float(txt) if ("." in txt or "e" in txt.lower()) else int(txt))
                except ValueError:
                    row.append(None)
            else:
                row.append(txt)
        rows.append(row)
    return pd.DataFrame(rows, columns=[f[0] for f in fields])


def _rat_from_xml(text: str) -> list:
    """GDAL PAM (.aux.xml) -> list of (label, DataFrame): raster attribute tables,
    category names and colour tables."""
    import pandas as pd
    import xml.etree.ElementTree as ET
    out = []
    for m in re.finditer(r"<GDALRasterAttributeTable.*?</GDALRasterAttributeTable>", text, re.S):
        try:
            root = ET.fromstring(m.group(0))
        except ET.ParseError:
            continue
        names, usages = [], []
        for fd in root.findall("FieldDefn"):
            names.append((fd.findtext("Name") or f"col{len(names)}").strip())
            try:
                usages.append(int(fd.findtext("Usage") or 0))
            except ValueError:
                usages.append(0)
        rows = [[(fv.text or "").strip() for fv in row.findall("F")] for row in root.findall("Row")]
        if not names or not rows:
            continue
        df = pd.DataFrame([r[:len(names)] + [""] * (len(names) - len(r)) for r in rows], columns=names)
        for c in df.columns:
            conv = pd.to_numeric(df[c], errors="coerce")
            if conv.notna().sum() == len(df):
                df[c] = conv
        has_value = any(n.lower() == "value" for n in names) or any(u in (3, 4, 5) for u in usages)
        if not has_value:
            df.insert(0, "Value", list(range(len(df))))
        for n, u in zip(names, usages):
            if u == 2 and n.lower() not in ("name", "class_name"):
                df = df.rename(columns={n: "Name"}) if "Name" not in df.columns else df
            if u in (6, 7, 8) and n.lower() not in ("red", "green", "blue"):
                df = df.rename(columns={n: {6: "Red", 7: "Green", 8: "Blue"}[u]})
        out.append(("raster attribute table", df))
    cats = re.search(r"<CategoryNames>(.*?)</CategoryNames>", text, re.S)
    if cats:
        items = [re.sub(r"<[^>]+>", "", c).strip() for c in re.findall(r"<Category[^>]*>.*?</Category>", cats.group(1), re.S)]
        if items:
            out.append(("category names", pd.DataFrame({"Value": list(range(len(items))), "Name": items})))
    ct = re.search(r"<ColorTable>(.*?)</ColorTable>", text, re.S)
    if ct:
        ents = re.findall(r'<Entry\s+c1="(\d+)"\s+c2="(\d+)"\s+c3="(\d+)"', ct.group(1))
        if ents:
            out.append(("colour table", pd.DataFrame({
                "Value": list(range(len(ents))),
                "Red": [int(x[0]) for x in ents], "Green": [int(x[1]) for x in ents], "Blue": [int(x[2]) for x in ents],
            })))
    return out



_TIFF_VALUE_KEYS = ("value", "val", "id", "code", "class", "classid", "class_id", "gridcode", "grid_code",
                    "pixel", "dn", "index", "quantity", "number")
_TIFF_NAME_KEYS = ("class_names", "classnames", "label", "name", "crop", "cropname", "crop_name", "class_name", "classname", "description",
                   "desc", "category", "text", "legend")
_TIFF_COLOR_KEYS = ("color", "colour", "hex", "rgb")


def _tiff_tables_from_text(label: str, text: str) -> list:
    """Find 'pixel value -> crop name' pairs in any text stored in / next to a TIFF:
    GDAL / QGIS / SLD xml, json, 'csv-like' or 'value = name' lines."""
    import pandas as pd
    import json as _json
    out = []
    t = (text or "").strip()
    if not t:
        return out

    def add(rows, how):
        seen, clean = set(), []
        for v, nm, col in rows:
            if v in seen or not str(nm).strip():
                continue
            seen.add(v)
            clean.append((v, str(nm).strip(), col))
        if clean:
            df = pd.DataFrame({"Value": [c[0] for c in clean], "Name": [c[1] for c in clean]})
            if any(c[2] for c in clean):
                df["Color"] = [c[2] or "" for c in clean]
            out.append((f"{label} - {how}", df))

    if "<" in t:
        for lab, df in _rat_from_xml(t):
            out.append((f"{label} - {lab}", df))
        rows = []
        for tag in re.findall(r"<[A-Za-z_][^<>]*>", t):
            at = {k.lower(): v for k, v in re.findall(r'([\w:.-]+)\s*=\s*"([^"]*)"', tag)}
            vk = next((k for k in _TIFF_VALUE_KEYS if k in at and re.fullmatch(r"-?\d+(\.0+)?", at[k].strip())), None)
            nk = next((k for k in _TIFF_NAME_KEYS if k in at and re.search(r"[^\W\d_]", at[k])), None)
            if vk and nk:
                ck = next((k for k in _TIFF_COLOR_KEYS if k in at and re.fullmatch(r"#[0-9a-fA-F]{6}", at[k].strip())), None)
                rows.append((int(float(at[vk])), at[nk], at[ck].strip() if ck else ""))
        add(rows, "style / legend entries")
        rows = []
        for nm, body in re.findall(r'<Item\b[^>]*?\bname="([^"]*)"[^>]*>(.*?)</Item>', t, re.S):
            body = re.sub(r"<[^>]+>", "", body).strip()
            m = re.search(r"(-?\d+)\s*$", nm)
            if m and re.search(r"[^\W\d_]", body) and not re.fullmatch(r"-?\d+", nm.strip()):
                rows.append((int(m.group(1)), body, ""))
            elif re.fullmatch(r"-?\d+", body) and re.search(r"[^\W\d_]", nm):
                rows.append((int(body), nm, ""))
        add(rows, "metadata items")
    if t[0] in "{[":
        try:
            obj = _json.loads(t)
            rows = []
            if isinstance(obj, dict):
                for k, v in obj.items():
                    if re.fullmatch(r"-?\d+", str(k)) and isinstance(v, str):
                        rows.append((int(k), v, ""))
                    elif isinstance(v, (int, float)) and isinstance(k, str) and re.search(r"[^\W\d_]", k):
                        rows.append((int(v), k, ""))
            elif isinstance(obj, list):
                for it in obj:
                    if isinstance(it, dict):
                        low = {str(k).lower(): v for k, v in it.items()}
                        vk = next((k for k in _TIFF_VALUE_KEYS if k in low and isinstance(low[k], (int, float))), None)
                        nk = next((k for k in _TIFF_NAME_KEYS if k in low and isinstance(low[k], str)), None)
                        if vk and nk:
                            rows.append((int(low[vk]), low[nk], ""))
            add(rows, "json")
        except Exception:
            pass
    rows = []
    for ln in re.split(r"[\r\n;|]+", t):
        m = re.match(r"^\s*(-?\d+)\s*(?:[:=\t,\-]|\s{1})\s*([^\W\d_][^<>\"]{1,60}?)\s*$", ln)
        m2 = re.match(r"^\s*(-?\d+)\s+(\d+)\s+(\d+)\s+(\d+)(?:\s+\d+)?\s+([^\W\d_].{0,60}?)\s*$", ln)
        if m2:
            rows.append((int(m2.group(1)), m2.group(5), _tiff_hex((int(m2.group(2)), int(m2.group(3)), int(m2.group(4))))))
        elif m:
            rows.append((int(m.group(1)), m.group(2), ""))
    if len(rows) >= 1:
        add(rows, "text lines")
    out.extend(_csv_like_tables(label, t))
    return out



def _csv_like_tables(label: str, text: str) -> list:
    """A table pasted as text (comma / tab / ; separated) whose header has a Class_Names-like column."""
    import pandas as pd
    out = []
    lines = (text or "").replace("\r", "\n").split("\n")
    for i, ln in enumerate(lines):
        if re.search(r"class_?names?|crop_?name", ln, re.I) and re.search(r"value|count|id", ln, re.I):
            for sep in (",", "\t", ";", "|"):
                head = [h.strip() for h in ln.split(sep)]
                if len(head) < 2:
                    continue
                rows = []
                for nxt in lines[i + 1:i + 600]:
                    parts = [x.strip() for x in nxt.split(sep)]
                    if len(parts) != len(head):
                        break
                    rows.append(parts)
                if rows:
                    df = pd.DataFrame(rows, columns=head)
                    for c in df.columns:
                        conv = pd.to_numeric(df[c], errors="coerce")
                        if conv.notna().sum() == len(df):
                            df[c] = conv
                    out.append((f"{label} - table", df))
                    return out
    return out


def _find_embedded_dbf(data: bytes, pos: int):
    """The field-name 'Class_Names' sits at byte `pos`; if it is a field of a dBase table stored
    inside the file, find where that table starts and read it."""
    import struct
    for k in range(0, 60):
        start = pos - 32 - 32 * k
        if start < 0:
            break
        if data[start] not in (0x03, 0x83, 0x8B, 0xF5, 0x30, 0x04):
            continue
        try:
            nrec, hlen, rlen = struct.unpack("<IHH", data[start + 4:start + 12])
        except struct.error:
            continue
        if hlen < 65 or (hlen - 33) % 32 or rlen < 2 or nrec > 5_000_000:
            continue
        if not (start + 32 <= pos < start + hlen) or data[start + hlen - 1] != 0x0D:
            continue
        return _read_dbf(data[start:start + hlen + nrec * rlen + 1])
    return None


def _scan_raw_for_class_names(data: bytes) -> list:
    """Last resort: the attribute table exists somewhere inside the TIFF bytes (embedded dBase table,
    xml or text). Look for the column name 'Class_Names' and read the table around it."""
    out = []
    pats = [(re.compile(rb"(?i)class_names"), "ascii"),
            (re.compile(rb"(?i)c\x00l\x00a\x00s\x00s\x00_\x00n\x00a\x00m\x00e\x00s\x00"), "utf-16le")]
    seen = 0
    for pat, enc in pats:
        for m in pat.finditer(data):
            seen += 1
            if seen > 8:
                return out
            i = m.start()
            if enc == "ascii":
                try:
                    df = _find_embedded_dbf(data, i)
                except Exception:
                    df = None
                if df is not None and len(df):
                    out.append(("inside the TIFF - embedded table", df))
                    continue
            lo = max(0, i - 300000)
            if enc == "utf-16le" and (i - lo) % 2:
                lo += 1
            win = data[lo:i + 300000].decode(enc, errors="ignore")
            for lab, df in _tiff_tables_from_text("inside the TIFF", win):
                out.append((lab, df))
            out.extend(_csv_like_tables("inside the TIFF", win))
    return out


def _gdal_meta_table(xml_text: str):
    """GDAL_METADATA tag: items whose name is a pixel value -> Value / Name table."""
    import pandas as pd
    vals, names = [], []
    for m in re.finditer(r'<Item\s+name="(-?\d+)"[^>]*>(.*?)</Item>', xml_text or "", re.S):
        vals.append(int(m.group(1)))
        names.append(re.sub(r"<[^>]+>", "", m.group(2)).strip())
    if vals:
        return ("TIFF metadata", pd.DataFrame({"Value": vals, "Name": names}))
    return None


@st.cache_data(show_spinner=False, max_entries=4)
def _tiff_attr_tables(file_key, _tiff_bytes, side_key, _side_files, _texts):
    """Every attribute table that can be found for this upload:
    side files first (.dbf / .csv / .xlsx / .aux.xml / .qml / .txt / .json),
    then every text stored inside the TIFF itself."""
    import pandas as pd
    tables = []
    for name, data in _side_files:
        low = name.lower()
        try:
            if low.endswith(".dbf"):
                tables.append((name, _read_dbf(data)))
            elif low.endswith(".csv"):
                try:
                    tables.append((name, pd.read_csv(io.BytesIO(data))))
                except UnicodeDecodeError:
                    tables.append((name, pd.read_csv(io.BytesIO(data), encoding="cp1252")))
            elif low.endswith((".xlsx", ".xls")):
                tables.append((name, pd.read_excel(io.BytesIO(data))))
            else:   # .xml .aux.xml .qml .sld .txt .clr .json ...
                txt = data.decode("utf-8", errors="ignore")
                for lab, df in _tiff_tables_from_text(name, txt):
                    tables.append((lab, df))
        except Exception:
            continue
    # inside the TIFF: embedded PAM xml
    for marker, closer in ((b"<PAMDataset", b"</PAMDataset>"), (b"<GDALRasterAttributeTable", b"</GDALRasterAttributeTable>")):
        i = _tiff_bytes.find(marker)
        if i >= 0:
            j = _tiff_bytes.find(closer, i)
            if j > i:
                try:
                    txt = _tiff_bytes[i:j + len(closer)].decode("utf-8", errors="ignore")
                    for lab, df in _rat_from_xml(txt):
                        tables.append((f"inside the TIFF - {lab}", df))
                except Exception:
                    pass
            if any(t[0].startswith("inside the TIFF") for t in tables):
                break
    if not any(t[0].startswith("inside the TIFF") for t in tables):
        tables.extend(_scan_raw_for_class_names(_tiff_bytes))
    # inside the TIFF: every text tag (description, metadata, xmp, private tags ...)
    for tname, txt in _texts:
        for lab, df in _tiff_tables_from_text(f"inside the TIFF ({tname})", txt):
            tables.append((lab, df))
    return tables


def _tiff_pick_cols(df, present):
    """Best guess for the pixel-value column, crop-name column, colour columns."""
    import pandas as pd
    cols = [str(c) for c in df.columns]
    low = {c.lower().replace(" ", "_"): c for c in cols}
    vcol = None
    for k in ("value", "val", "pixel_value", "pixelvalue", "class_value", "classvalue", "gridcode",
              "grid_code", "raster_value", "dn", "class_id", "classid", "id", "code"):
        if k in low:
            vcol = low[k]
            break
    if vcol is None:
        best, bestn = None, -1
        for c in cols:
            num = pd.to_numeric(df[c], errors="coerce")
            n = int(num.isin(list(present)).sum()) if len(present) else 0
            if n > bestn:
                best, bestn = c, n
        vcol = best or cols[0]
    skip = {vcol}
    for k in ("count", "red", "green", "blue", "alpha", "r", "g", "b", "a", "histogram", "opacity", "area", "pixel_count"):
        if k in low:
            skip.add(low[k])
    ncol = None
    for k in ("class_names", "classnames", "crop", "crop_name", "cropname", "crop_type", "croptype", "class_name", "classname", "class_nm",
              "name", "label", "legend", "description", "desc", "category", "lulc", "landuse", "land_use", "class"):
        if k in low and low[k] not in skip:
            ncol = low[k]
            break
    if ncol is None:
        for c in cols:
            if c in skip:
                continue
            if df[c].dtype == object or str(df[c].dtype).startswith("str"):
                ncol = c
                break
    return vcol, ncol


def _tiff_table_colors(df, vcol) -> dict:
    """value -> (r, g, b) from Red/Green/Blue or a Hex/Color column, when the table has one."""
    import pandas as pd
    low = {str(c).lower(): c for c in df.columns}
    out = {}
    if all(k in low for k in ("red", "green", "blue")):
        r = pd.to_numeric(df[low["red"]], errors="coerce")
        g = pd.to_numeric(df[low["green"]], errors="coerce")
        b = pd.to_numeric(df[low["blue"]], errors="coerce")
        top = max(float(r.fillna(0).max()), float(g.fillna(0).max()), float(b.fillna(0).max()))
        mul = 255.0 if top <= 1.0 else 1.0
        for v, rr, gg, bb in zip(pd.to_numeric(df[vcol], errors="coerce"), r, g, b):
            if pd.notna(v) and pd.notna(rr) and pd.notna(gg) and pd.notna(bb):
                out[int(v)] = (int(rr * mul), int(gg * mul), int(bb * mul))
        return out
    for k in ("hex", "color", "colour", "hexcolor", "color_hex", "hex_color"):
        if k in low:
            for v, hx in zip(pd.to_numeric(df[vcol], errors="coerce"), df[low[k]]):
                s = str(hx).strip()
                if pd.notna(v) and re.fullmatch(r"#?[0-9a-fA-F]{6}", s):
                    out[int(v)] = _tiff_rgb(s if s.startswith("#") else "#" + s)
            break
    return out


# ---------------- reading + re-projecting the raster ----------------

def _tiff_value_counts(arr, nodata) -> dict:
    """{value: pixel count} over the WHOLE raster (fast bincount when possible)."""
    import numpy as np
    counts = {}
    H = arr.shape[0]
    step = max(1, int(8_000_000 // max(1, arr.shape[1])))
    fast = arr.dtype.kind in "ui" and arr.dtype.itemsize <= 2
    if not fast and arr.dtype.kind in "ui":
        mn, mx = int(arr.min()), int(arr.max())
        fast = mn >= 0 and mx <= 65535
    if fast:
        acc = None
        for r0 in range(0, H, step):
            bc = np.bincount(arr[r0:r0 + step].ravel().astype(np.int64))
            if acc is None:
                acc = bc
            else:
                if len(bc) > len(acc):
                    acc = np.pad(acc, (0, len(bc) - len(acc)))
                acc[:len(bc)] += bc
        for v in np.nonzero(acc)[0]:
            counts[int(v)] = int(acc[v])
    else:
        sub = arr[:: max(1, int(math.sqrt(arr.size / 4_000_000)) or 1), :: max(1, int(math.sqrt(arr.size / 4_000_000)) or 1)]
        if sub.dtype.kind == "f":
            keep = np.isfinite(sub)
            if nodata is not None:
                keep &= (sub != nodata)
            sub = np.rint(sub[keep])
        vals, cnt = np.unique(sub, return_counts=True)
        for v, c in zip(vals, cnt):
            counts[int(v)] = int(c)
    if nodata is not None and arr.dtype.kind in "ui" and abs(nodata) < 2 ** 62:
        counts.pop(int(nodata), None)
    return counts


def _tiff_load(data: bytes, max_px: int) -> dict:
    """GeoTIFF bytes -> class grid re-projected to the web-map (Mercator) grid."""
    import numpy as np
    import tifffile  # type: ignore  # noqa: F401

    try:
        tif_ctx = tifffile.TiffFile(io.BytesIO(data))
    except Exception as ex:
        raise ValueError(f"this is not a readable TIFF ({ex})")
    with tif_ctx as tif:
        page = tif.pages[0]
        tags = page.tags
        keys = _tiff_geokeys(tags)
        affine = _tiff_affine(tags, keys)
        fwd, inv, is_geo, crs_label = _tiff_crs(keys, affine)
        texts, tag_summary = [], []
        for pg in list(tif.pages)[:3]:
            try:
                tag_iter = list(pg.tags.values())
            except Exception:
                tag_iter = []
            for tg in tag_iter:
                try:
                    v = tg.value
                    tname = str(tg.name)
                except Exception:
                    continue
                txt = None
                if isinstance(v, str):
                    txt = v
                elif isinstance(v, (bytes, bytearray)):
                    txt = bytes(v).decode("utf-8", errors="ignore")
                elif isinstance(v, (tuple, list)) and len(v) >= 8 and all(isinstance(x, int) and 0 <= x < 256 for x in v[:64]):
                    try:
                        txt = bytes(v).decode("utf-8", errors="ignore")
                    except Exception:
                        txt = None
                if txt:
                    txt = txt.replace("\x00", " ")
                    head = txt[:2000]
                    if len(txt.strip()) >= 3 and sum(1 for ch in head if ch.isprintable() or ch in "\r\n\t") / max(1, len(head)) > 0.9:
                        texts.append((tname, txt))
                        short = txt.strip().replace("\n", " ")
                        tag_summary.append(f"{tname}: {short[:110]}{'…' if len(short) > 110 else ''}")
                        continue
                if pg is page and tname not in ("StripOffsets", "StripByteCounts", "TileOffsets", "TileByteCounts"):
                    sv = str(v)
                    tag_summary.append(f"{tname}: {sv[:60]}{'…' if len(sv) > 60 else ''}")
        series = tif.series[0]
        try:
            arr = series.asarray()
        except ValueError as ex:
            if "imagecodecs" in str(ex).lower() and not st.session_state.get("_imagecodecs_tried", False):
                st.session_state["_imagecodecs_tried"] = True
                import importlib
                import subprocess
                subprocess.run([sys.executable, "-m", "pip", "install", "imagecodecs"],
                               check=True, capture_output=True, timeout=300)
                importlib.invalidate_caches()
                arr = series.asarray()
            else:
                raise ValueError(f"the TIFF compression needs the 'imagecodecs' package ({ex})")
        axes = getattr(series, "axes", "")
        palette = {}
        try:
            cm = getattr(page, "colormap", None)
            if cm is not None:
                cm = np.asarray(cm)
                scale = 257.0 if cm.max() > 255 else 1.0
                for v in range(cm.shape[1]):
                    palette[v] = (int(cm[0][v] / scale), int(cm[1][v] / scale), int(cm[2][v] / scale))
        except Exception:
            palette = {}
        nodata = None
        t = tags.get(42113)
        if t is not None:
            try:
                nodata = float(str(t.value).strip("\x00 \n"))
                if not math.isfinite(nodata):
                    nodata = None
            except ValueError:
                nodata = None
        meta_xml = ""
        t = tags.get(42112)
        if t is not None:
            meta_xml = str(t.value)
        is_rgb = False
        if "S" in axes:
            arr = np.moveaxis(arr, axes.index("S"), -1)
        if arr.ndim >= 4:
            arr = arr[0]
        if arr.ndim == 3:
            if arr.shape[-1] in (3, 4) and "RGB" in str(page.photometric).upper():
                is_rgb = True
            elif "S" in axes:
                arr = arr[..., 0]
            else:
                arr = arr[0]
        if is_rgb:
            rgb = arr[..., :3].astype(np.int32)
            packed = (rgb[..., 0] << 16) | (rgb[..., 1] << 8) | rgb[..., 2]
            if arr.shape[-1] == 4:
                packed = np.where(arr[..., 3] == 0, -1, packed)
            arr = packed
            nodata = -1
            del rgb
    if nodata is not None and arr.dtype.kind in "ui":
        if not (np.iinfo(arr.dtype).min <= nodata <= np.iinfo(arr.dtype).max):
            nodata = None

    H, W = arr.shape
    counts = _tiff_value_counts(arr, nodata)
    if len(counts) > TIFF_MAX_CLASSES:
        raise ValueError(
            f"this raster has {len(counts)} different values - it does not look like a crop-class raster "
            "(one value per crop). Please upload the classified Kharif crop TIFF."
        )

    # ---- footprint in lon / lat, then the output grid (Mercator, like the web map) ----
    a, b, d, e, f, h = affine
    tt = np.linspace(0, 1, 101)
    cs = np.concatenate([tt * W, tt * W, np.zeros_like(tt), np.full_like(tt, W)])
    rs = np.concatenate([np.zeros_like(tt), np.full_like(tt, H), tt * H, tt * H])
    px, py = a * cs + b * rs + d, e * cs + f * rs + h
    lon, lat = inv(px, py)
    lon, lat = np.asarray(lon, dtype=float), np.asarray(lat, dtype=float)
    if not (np.all(np.isfinite(lon)) and np.all(np.isfinite(lat))) or lat.max() > 85 or lat.min() < -85:
        raise ValueError("the location stored in this TIFF is not valid")
    lon0, lon1, lat0, lat1 = float(lon.min()), float(lon.max()), float(lat.min()), float(lat.max())
    R = 6378137.0
    x_min, x_max = R * math.radians(lon0), R * math.radians(lon1)
    y_min = R * math.log(math.tan(math.pi / 4 + math.radians(lat0) / 2))
    y_max = R * math.log(math.tan(math.pi / 4 + math.radians(lat1) / 2))
    wm, hm = max(x_max - x_min, 1.0), max(y_max - y_min, 1.0)
    latc = (lat0 + lat1) / 2
    psize = math.sqrt(abs(a * f - b * e))
    if is_geo:
        px_m = psize * 111320.0 * math.cos(math.radians(latc))
    else:
        px_m = psize
    px_area_m2 = px_m * px_m
    src_merc = px_m / max(math.cos(math.radians(latc)), 0.1)
    scale = max(src_merc, max(wm, hm) / float(max_px), 1e-6)
    W2, H2 = max(1, int(math.ceil(wm / scale))), max(1, int(math.ceil(hm / scale)))

    SENT = int(np.iinfo(np.int32).min)
    out = np.full((H2, W2), SENT, dtype=np.int32)
    det = a * f - b * e
    xm = x_min + (np.arange(W2) + 0.5) * scale
    lon_row = np.degrees(xm / R)
    is_float = arr.dtype.kind == "f"
    with np.errstate(all="ignore"):
        for r0 in range(0, H2, 256):
            r1 = min(H2, r0 + 256)
            ym = y_max - (np.arange(r0, r1) + 0.5) * scale
            lat_col = np.degrees(2 * np.arctan(np.exp(ym / R)) - np.pi / 2)
            LON, LAT = np.meshgrid(lon_row, lat_col)
            X, Y = fwd(LON, LAT)
            X, Y = np.asarray(X, dtype=float), np.asarray(Y, dtype=float)
            colf = (f * (X - d) - b * (Y - h)) / det
            rowf = (-e * (X - d) + a * (Y - h)) / det
            ok = np.isfinite(colf) & np.isfinite(rowf)
            colf = np.where(ok, np.floor(colf), -1).astype(np.int64)
            rowf = np.where(ok, np.floor(rowf), -1).astype(np.int64)
            ok &= (colf >= 0) & (colf < W) & (rowf >= 0) & (rowf < H)
            vals = arr[rowf[ok], colf[ok]]
            if is_float:
                bad = ~np.isfinite(vals)
                if nodata is not None:
                    bad |= (vals == nodata)
                vals = np.where(bad, SENT, np.rint(np.where(bad, 0, vals))).astype(np.int64)
            else:
                vals = vals.astype(np.int64)
                if nodata is not None:
                    vals = np.where(vals == int(nodata), SENT, vals)
            chunk = np.full(ok.shape, SENT, dtype=np.int32)
            chunk[ok] = vals.astype(np.int32)
            out[r0:r1] = chunk

    return {
        "grid": out, "sent": SENT, "counts": counts, "palette": palette, "nodata": nodata,
        "bounds": [lat0, lon0, lat1, lon1], "px_area_m2": px_area_m2, "rgb": is_rgb,
        "meta_table": _gdal_meta_table(meta_xml), "crs": crs_label, "src_size": [int(H), int(W)],
        "texts": texts, "tag_summary": tag_summary[:60],
    }


@st.cache_data(show_spinner=False, max_entries=3)
def _tiff_load_cached(file_key, _data, max_px):
    return _tiff_load(_data, max_px)


@st.cache_data(show_spinner=False, max_entries=6)
def _tiff_png_cached(file_key, _grid, sent, mapping):
    """Class grid -> transparent PNG (data URL). mapping = ((value, (r, g, b)), ...)"""
    import numpy as np
    from PIL import Image
    vals = np.array([m[0] for m in mapping], dtype=np.int64)
    cols = np.array([list(m[1]) + [255] for m in mapping], dtype=np.uint8)
    order = np.argsort(vals)
    vals, cols = vals[order], cols[order]
    g = _grid.astype(np.int64)
    pos = np.clip(np.searchsorted(vals, g), 0, len(vals) - 1)
    hit = (vals[pos] == g) & (g != int(sent))
    rgba = cols[pos]
    rgba[~hit] = 0
    buf = io.BytesIO()
    Image.fromarray(rgba, "RGBA").save(buf, format="PNG", compress_level=6)
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def _tiff_build_legend(info, df, vcol, ncol, override=None):
    """Legend rows (colour, crop name, class value, area, share) + colour mapping."""
    import pandas as pd
    counts = info["counts"]
    names, tcolors = {}, {}
    if df is not None and vcol in df.columns:
        nums = pd.to_numeric(df[vcol], errors="coerce")
        if ncol and ncol in df.columns:
            for v, nm in zip(nums, df[ncol]):
                if pd.notna(v) and str(nm).strip() not in ("", "nan", "None"):
                    names[int(v)] = str(nm).strip()
        tcolors = _tiff_table_colors(df, vcol)
    codes = {}
    if df is not None and vcol in df.columns:
        ccol = next((c for c in df.columns if str(c).lower() in ("crop_code", "cropcode", "class_code", "classcode", "code")
                     and c != vcol), None)
        if ccol is not None:
            for v, cd in zip(pd.to_numeric(df[vcol], errors="coerce"), df[ccol]):
                if pd.notna(v) and str(cd).strip() not in ("", "nan", "None"):
                    codes[int(v)] = str(cd).strip()
    palette = info["palette"] or {}
    how = "table" if names else ""
    if not names:
        hit = {}
        for v in counts:
            k, pal = _TIFF_KNOWN_KHARIF.get(v), palette.get(v)
            if k and pal and all(abs(int(pal[i]) - k[2][i]) <= 8 for i in range(3)):
                hit[v] = k
        if len(hit) >= 2:
            for v, k in hit.items():
                names[v], codes[v] = k[0], k[1]
            how = "builtin"
    for v, nm in (override or {}).items():
        if str(nm).strip():
            names[int(v)] = str(nm).strip()
    rows, mapping = [], []
    ranked = sorted(counts.items(), key=lambda kv: -kv[1])
    visible = []
    for v, cnt in ranked:
        nm = names.get(v)
        transparent = (info["nodata"] is not None and abs(info["nodata"]) < 2 ** 62 and v == int(info["nodata"])) \
            or (nm is not None and _TIFF_NODATA_NAME.match(nm)) \
            or (v == 0 and nm is None)
        if transparent:
            continue
        visible.append((v, cnt, nm))
    total = float(sum(c for _, c, _ in visible)) or 1.0
    for i, (v, cnt, nm) in enumerate(visible):
        if info["rgb"]:
            rgb = ((v >> 16) & 255, (v >> 8) & 255, v & 255)
        elif v in tcolors:
            rgb = tcolors[v]
        elif v in palette and len(set(palette.values())) > 1:
            rgb = palette[v]
        else:
            rgb = _tiff_rgb(_tiff_auto_color(i))
        hexc = _tiff_hex(rgb)
        label = nm or (f"Colour {hexc}" if info["rgb"] else f"Class {v}")
        mapping.append((int(v), tuple(int(c) for c in rgb)))
        rows.append({
            "color": hexc, "value": int(v), "name": label, "code": codes.get(int(v), ""),
            "area_ha": round(cnt * info["px_area_m2"] / 10000.0, 1),
            "pct": round(cnt * 100.0 / total, 2),
        })
    return rows, tuple(mapping), bool(names), how


def kharif_tiff_map_layer():
    """Upload box + processing for the Kharif crop TIFF. Returns the payload the
    map draws (picture, bounds, legend) or None when nothing is uploaded."""
    import hashlib
    import pandas as pd

    st.markdown(
        '<div class="muted" style="margin:2px 0 6px">'
        '<b>Kharif crop thematic layer</b> — upload the division-wise Kharif crop TIFF. '
        'It is drawn on the map at its own location, each colour = one crop, with a legend '
        'made from the file\'s attribute table.</div>',
        unsafe_allow_html=True,
    )
    files = st.file_uploader(
        "Upload Kharif crop TIFF",
        type=["tif", "tiff", "xml", "dbf", "csv", "qml", "sld", "txt", "clr", "json", "xlsx", "xls"],
        accept_multiple_files=True,
        key="kharif_tiff_upload",
        help="Select the .tif / .tiff file. If the crop names are stored in a side file "
             "(.tif.aux.xml, .tif.vat.dbf, .dbf, .csv, .qml, .xlsx), select it together with the TIFF.",
    )
    if not files:
        return None
    tifs = [f for f in files if f.name.lower().endswith((".tif", ".tiff"))]
    if not tifs:
        st.warning("Please select a .tif / .tiff file (attribute-table side files go along with it).")
        return None
    if len(tifs) > 1:
        st.info(f"More than one TIFF selected - showing the first one: {tifs[0].name}")
    tf = tifs[0]
    side = tuple((f.name, f.getvalue()) for f in files
                 if not f.name.lower().endswith((".tif", ".tiff")))
    data = tf.getvalue()
    head = hashlib.md5(data[:1 << 20] + data[-(1 << 20):]).hexdigest()
    file_key = f"v6|{tf.name}|{len(data)}|{head}"   # v6 = cache version (bump when the reader changes)
    kh = hashlib.md5(file_key.encode()).hexdigest()[:8]

    if not _ensure_tiff_libs():
        st.error("The 'tifffile' package is needed to read the TIFF. Please run:  pip install tifffile imagecodecs")
        return None
    try:
        with st.spinner("Reading the TIFF and preparing the thematic layer..."):
            info = _tiff_load_cached(file_key, data, TIFF_MAX_PIXELS)
    except MemoryError:
        st.error("This TIFF is too large to read in memory. Please upload a smaller / compressed version.")
        return None
    except Exception as ex:
        st.error(f"Could not use this TIFF: {ex}")
        return None

    side_key = "|".join(f"{n}:{len(b)}" for n, b in side)
    tables = list(_tiff_attr_tables(file_key, data, side_key, side, info.get("texts", [])))
    if info.get("meta_table") is not None:
        tables.append(info["meta_table"])

    present = list(info["counts"].keys())
    df = vcol = ncol = None
    src_label = ""
    if tables:
        scored = []
        for lab, tdf in tables:
            vc, nc = _tiff_pick_cols(tdf, present)
            num = pd.to_numeric(tdf[vc], errors="coerce")
            scored.append((int(num.isin(present).sum()) + (1 if nc else 0) * 0.5, lab, tdf))
        scored.sort(key=lambda s: -s[0])
        labels = [s[1] for s in scored]
        with st.expander("Attribute table settings (crop name ↔ colour)", expanded=False):
            if len(scored) > 1:
                src_label = st.selectbox("Attribute table", labels, key=f"tiff_tbl_{kh}")
            else:
                src_label = labels[0]
                st.caption(f"Attribute table found: {src_label}")
            df = next(s[2] for s in scored if s[1] == src_label)
            cols = [str(c) for c in df.columns]
            av, an = _tiff_pick_cols(df, present)
            vcol = st.selectbox("Pixel-value column", cols, index=cols.index(av), key=f"tiff_v_{kh}_{src_label}")
            nopts = ["(none)"] + cols
            ncol = st.selectbox("Crop-name column", nopts, index=(nopts.index(an) if an in nopts else 0),
                                key=f"tiff_n_{kh}_{src_label}")
            ncol = None if ncol == "(none)" else ncol
            st.dataframe(df.head(200), width="stretch", height=220)

    rows, mapping, has_names, how = _tiff_build_legend(info, df, vcol, ncol)
    if not rows:
        st.warning("No crop pixels were found in this TIFF (everything is NoData).")
        return None

    png = _tiff_png_cached(file_key, info["grid"], info["sent"], mapping)

    note = ""
    if not has_names:
        note = ("Crop names were not found in the file - showing class values. Select the TIFF's attribute "
                "table (.tif.vat.dbf / .tif.aux.xml) together with the TIFF to see crop names.")
        st.info(note)
    b = info["bounds"]
    return {
        "title": "Kharif crop thematic layer", "name": tf.name, "image": png, "bounds": b,
        "classes": rows[:TIFF_LEGEND_ROWS], "more": max(0, len(rows) - TIFF_LEGEND_ROWS), "note": note,
    }


MAHARASHTRA_MAP_TEMPLATE = r"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.css">
<script src="https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.js"></script>
<style>
  :root { --navy:#0B1930; --navy2:#132847; --gold:#DDA83A; --gold2:#B98220; --line:#DED7C8; --ink:#17202D; --muted:#667180; }
  * { box-sizing:border-box; }
  html, body { margin:0; height:100%; font-family:'Segoe UI', Inter, Arial, sans-serif; color:var(--ink); }
  #wrap { position:relative; height:100%; border-radius:22px; overflow:hidden; border:1px solid var(--line);
          box-shadow:0 14px 38px rgba(11,25,48,.20); background:#dfe7ee; }
  #map { position:absolute; inset:0; }
  #bar { position:absolute; z-index:1000; top:12px; left:12px; right:200px; display:flex; gap:8px; pointer-events:none; }
  #bar > * { pointer-events:auto; }
  #bar { right:auto; width:max-content; max-width:calc(100% - 24px); }
  #grip { flex:none; width:26px; border-radius:12px; background:rgba(255,255,255,.97); color:#667180; text-align:center; font-size:16px;
          line-height:40px; cursor:grab; box-shadow:0 6px 18px rgba(11,25,48,.28); user-select:none; touch-action:none; }
  #clr, #reset, #go { touch-action:none; }
  #panel .ph, .tleg .th { cursor:grab; touch-action:none; user-select:none; }
  #panel { resize:both; min-width:240px; min-height:150px; }
  .mving { cursor:grabbing !important; filter:brightness(1.03); }
  #q { flex:1 1 200px; max-width:380px; padding:11px 16px; border-radius:14px; border:0; font-size:14px;
       box-shadow:0 6px 18px rgba(11,25,48,.28); outline:none; background:rgba(255,255,255,.97); }
  #q:focus { box-shadow:0 6px 18px rgba(11,25,48,.28), 0 0 0 3px rgba(221,168,58,.55); }
  .btn { padding:10px 16px; border:0; border-radius:14px; cursor:pointer; font-weight:700; font-size:13px;
         background:linear-gradient(135deg,var(--navy),var(--navy2)); color:var(--gold); box-shadow:0 6px 18px rgba(11,25,48,.28);
         transition:transform .15s; }
  .btn:hover { transform:translateY(-1px); }
  .btn.light { background:rgba(255,255,255,.97); color:var(--navy); }
  #panel { position:absolute; z-index:1000; left:12px; top:62px; bottom:12px; width:360px; max-width:calc(100% - 24px);
           background:rgba(255,255,255,.96); border-radius:20px;
           box-shadow:0 14px 34px rgba(11,25,48,.34); display:flex; flex-direction:column; overflow:hidden;
           transition:transform .35s ease, opacity .35s ease; }
  #panel.hide { transform:translateX(-120%); opacity:0; pointer-events:none; }
  #tog { position:absolute; z-index:1001; left:12px; top:62px; width:40px; height:40px; border-radius:13px; border:0; cursor:pointer;
         background:var(--navy); color:var(--gold); font-size:17px; box-shadow:0 6px 18px rgba(11,25,48,.35); display:none; }
  #tog.show { display:block; }
  .ph { padding:15px 18px 13px; background:linear-gradient(135deg,var(--navy) 0%,var(--navy2) 60%,#1c3a66 100%); color:#fff; position:relative; }
  .ph:after { content:''; position:absolute; left:0; right:0; bottom:0; height:3px; background:linear-gradient(90deg,var(--gold),#f3d48b,var(--gold2)); }
  .ph .lv { display:inline-block; font-size:10px; letter-spacing:.14em; font-weight:800; color:var(--navy); background:var(--gold); padding:3px 10px; border-radius:99px; }
  .ph .nm { font-size:22px; font-weight:800; margin-top:7px; line-height:1.15; padding-right:30px; }
  .ph .cr { font-size:11.5px; color:#b9c6da; margin-top:3px; }
  .ph .xx { position:absolute; right:12px; top:12px; border:0; background:rgba(255,255,255,.28); color:#fff; font-weight:800; width:30px; height:30px; border-radius:9px; cursor:pointer; }
  .ph .xx:hover { background:var(--gold); color:var(--navy); }
  .ph .back { margin-top:9px; border:0; background:rgba(255,255,255,.14); color:var(--gold); padding:5px 12px; border-radius:99px; font-size:12px; font-weight:700; cursor:pointer; }
  .pb { overflow-y:auto; padding:13px 15px 18px; flex:1; animation:rise .45s ease; }
  @keyframes rise { from { opacity:0; transform:translateY(10px); } to { opacity:1; transform:none; } }
  .big { background:linear-gradient(135deg,#fff8e6,#fdeec4); border:1px solid #f0d99a; border-radius:16px; padding:13px 15px; }
  .big .l { font-size:10px; letter-spacing:.12em; color:var(--gold2); font-weight:800; }
  .big .v { font-size:28px; font-weight:800; color:var(--navy); line-height:1.15; }
  .big .a { font-size:12px; color:var(--muted); }
  .chips { display:flex; gap:8px; margin-top:9px; }
  .chip { flex:1; border-radius:14px; padding:9px 11px; color:#fff; }
  .chip.k { background:linear-gradient(135deg,#3f9a5c,#256b3f); } .chip.r { background:linear-gradient(135deg,#d99a2b,#a9701a); }
  .chip .l { font-size:10px; letter-spacing:.08em; opacity:.92; font-weight:700; } .chip .v { font-size:15px; font-weight:800; white-space:nowrap; }
  .note { font-size:11px; color:var(--muted); margin:10px 2px 4px; line-height:1.4; }
  h4 { margin:15px 2px 7px; font-size:11px; letter-spacing:.14em; color:var(--navy); font-weight:800; display:flex; align-items:center; gap:7px; }
  h4:before { content:''; width:9px; height:9px; border-radius:3px; background:var(--gold); }
  h4.k:before { background:#3f9a5c; } h4.r:before { background:#d99a2b; }
  .row { display:grid; grid-template-columns:1fr auto; gap:2px 8px; padding:6px 5px; border-bottom:1px dashed var(--line); font-size:12.5px; }
  .row .n { font-weight:600; } .row .n small { display:block; color:var(--muted); font-weight:500; font-size:10.5px; }
  .row .v { font-weight:800; color:var(--navy); text-align:right; }
  .row .bar { grid-column:1 / 3; height:6px; border-radius:9px; background:#edf0f3; overflow:hidden; }
  .row .bar i { display:block; height:100%; border-radius:9px; animation:grow .8s ease; transform-origin:left; }
  @keyframes grow { from { transform:scaleX(0); } to { transform:scaleX(1); } }
  .row.tot { background:rgba(221,168,58,.14); border-radius:9px; border-bottom:0; margin-top:3px; }
  .row.tot .n { color:var(--navy); font-weight:800; }
  .dl { cursor:pointer; border-radius:10px; transition:background .15s; } .dl:hover { background:#fff3d4; }
  .dl .dot { display:inline-block; width:10px; height:10px; border-radius:3px; margin-right:7px; vertical-align:-1px; border:1px solid rgba(0,0,0,.15); }
  .yrs { display:flex; align-items:flex-end; gap:5px; height:92px; padding:4px 2px 0; }
  .yv { font-size:7px; font-weight:800; color:var(--navy); margin-bottom:2px; white-space:nowrap; letter-spacing:-.2px; }
  .yrs div { flex:1; text-align:center; font-size:9px; color:var(--muted); display:flex; flex-direction:column; justify-content:flex-end; height:100%; }
  .yrs div i { display:block; width:100%; border-radius:6px 6px 0 0; min-height:2px; animation:grow2 .8s ease; transform-origin:bottom; }
  @keyframes grow2 { from { transform:scaleY(0); } to { transform:scaleY(1); } }
  .mix { display:flex; gap:10px; }
  .mixb { flex:1; background:#f8f9fb; border-radius:14px; padding:8px 6px 6px; text-align:center; }
  .mixb b { display:block; font-size:10px; letter-spacing:.1em; color:var(--navy); }
  .dn { width:86px; height:86px; transform:rotate(-90deg); margin:4px auto 2px; display:block; }
  .dn circle { transition:stroke-width .2s; } .dn circle:hover { stroke-width:7; }
  .lg { text-align:left; font-size:9.5px; line-height:1.5; color:var(--ink); padding:0 4px; }
  .lg i { display:inline-block; width:8px; height:8px; border-radius:2px; margin-right:4px; }
  .empty { padding:24px 10px; text-align:center; color:var(--muted); font-size:13px; line-height:1.55; }
  #status { position:absolute; z-index:1000; right:12px; bottom:100px; max-width:310px; background:rgba(11,25,48,.93); color:#fff; padding:9px 15px;
            border-radius:14px; font-size:12.5px; box-shadow:0 6px 18px rgba(11,25,48,.35); }
  #status b { color:var(--gold); }
  .legend { background:rgba(255,255,255,.96); padding:10px 13px; border-radius:14px; box-shadow:0 6px 18px rgba(11,25,48,.28); font-size:11px; min-width:215px; }
  .legend .g { height:10px; border-radius:6px; margin:6px 0 3px; }
  .legend .t { display:flex; justify-content:space-between; color:var(--muted); font-size:10px; }
  .dlabel { background:transparent !important; border:0 !important; box-shadow:none !important; color:#0B1930; font-weight:800; font-size:11px;
            text-align:center; text-shadow:0 0 3px #fff,0 0 3px #fff,0 0 4px #fff,0 0 5px #fff; line-height:1.2; }
  .dlabel:before { display:none !important; }
  .dlabel small { font-weight:700; font-size:10px; color:#8a5d0c; }
  /* rank badge + name label of every district (own markers, they stay glued to the district at every zoom) */
  .dmwrap { overflow:visible !important; background:transparent !important; border:0 !important; }
  .dmk { position:relative; width:0; height:0; }
  .rbadge { position:absolute; min-width:24px; height:24px; padding:0 5px; border-radius:12px; border:2.5px solid #fff; color:#fff;
            font:800 12px/19px 'Segoe UI',Arial,sans-serif; text-align:center; box-shadow:0 3px 9px rgba(11,25,48,.5);
            text-shadow:0 1px 2px rgba(0,0,0,.55); z-index:2; transition:transform .2s, opacity .2s; }
  .dnm { position:absolute; left:0; transform:translateX(-50%); white-space:nowrap; text-align:center; font-size:11px; font-weight:800;
         color:#0B1930; line-height:1.15; text-shadow:0 0 3px #fff,0 0 3px #fff,0 0 5px #fff,0 0 6px #fff; transition:opacity .2s; }
  .dnm small { display:block; font-weight:700; font-size:10px; color:#8a5d0c; }
  .zs .dnm { display:none; }
  .zs .rbadge { min-width:18px; height:18px; font-size:10px; line-height:13px; border-width:2px; }
  .zs .pie { transform:scale(.62); } .zs .pie:hover { transform:scale(.75); }
  .zm .dnm small { display:none; }
  .zl .rbadge { min-width:28px; height:28px; border-radius:14px; font-size:14px; line-height:23px; }
  .zl .dnm { font-size:13px; } .zl .dnm small { font-size:11.5px; }
  .hasact .dmk:not(.act) .rbadge { opacity:.55; } .hasact .dmk:not(.act) .dnm { opacity:.6; }
  .dmk.act .rbadge { transform:scale(1.18); }
  .rkb { display:inline-block; min-width:20px; height:20px; padding:0 5px; margin-right:7px; border-radius:10px; border:1.5px solid #fff; color:#fff;
         font-size:11px; font-weight:800; line-height:17px; text-align:center; vertical-align:-3px; text-shadow:0 1px 2px rgba(0,0,0,.5);
         box-shadow:0 1px 4px rgba(11,25,48,.35); }
  .legend .t { align-items:flex-start; line-height:1.3; }
  path.leaflet-interactive { transition:fill-opacity .25s, stroke-width .2s; }
  .spin { display:inline-block; width:11px; height:11px; border:2px solid rgba(255,255,255,.35); border-top-color:var(--gold); border-radius:50%;
          animation:spin .8s linear infinite; margin-right:7px; vertical-align:-2px; }
  @keyframes spin { to { transform:rotate(360deg); } }
  .flow { animation:flow 1.2s linear 10; }
  @keyframes flow { to { stroke-dashoffset:-24; } }
  .pie { border-radius:50%; border:3px solid #fff; box-shadow:0 4px 12px rgba(11,25,48,.45); position:relative; cursor:pointer;
         transition:transform .2s; }
  .pie:hover { transform:scale(1.18); }
  .pie:after { content:''; position:absolute; inset:28%; border-radius:50%; background:#fff; }
  #wheelhint { position:absolute; left:50%; bottom:18px; transform:translateX(-50%); z-index:1200; background:rgba(11,25,48,.88); color:#fff;
               font:600 12px 'Segoe UI',Arial,sans-serif; padding:7px 14px; border-radius:999px; opacity:0; pointer-events:none; transition:opacity .25s; white-space:nowrap; }
  #wheelhint.on { opacity:1; }
  .pulse { width:22px; height:22px; border-radius:50%; background:var(--gold); border:3px solid #fff; box-shadow:0 0 0 0 rgba(221,168,58,.8); animation:pulse 1.6s 6; }
  @keyframes pulse { 0% { box-shadow:0 0 0 0 rgba(221,168,58,.8); } 100% { box-shadow:0 0 0 22px rgba(221,168,58,0); } }
  .leaflet-control-layers { border-radius:14px !important; box-shadow:0 6px 18px rgba(11,25,48,.28) !important; border:0 !important; }
  .leaflet-top.leaflet-right { top:0; }
  /* ADDED: blinking tehsil points + crop hover card */
  .tpt { width:14px; height:14px; border-radius:50%; background:#ffd23f; border:2px solid #fff; cursor:pointer;
         animation:tblink 1.1s ease-in-out infinite; }
  @keyframes tblink { 0%,100% { opacity:1; box-shadow:0 0 0 0 rgba(255,210,63,.9); } 50% { opacity:.35; box-shadow:0 0 0 9px rgba(255,210,63,0); } }
  .tpt.teh { background:#ff2d95; width:16px; height:16px; animation-name:tblink2; }
  @keyframes tblink2 { 0%,100% { opacity:1; box-shadow:0 0 0 0 rgba(255,45,149,.9); } 50% { opacity:.75; box-shadow:0 0 0 10px rgba(255,45,149,0); } }
  @media (prefers-reduced-motion:reduce) { .tpt { animation:none; } }
  #ccard td.na { color:var(--muted); font-weight:600; font-style:italic; }
  #ccard { position:absolute; z-index:1500; display:none; pointer-events:none; width:590px; max-width:calc(100% - 16px);
           flex-wrap:wrap; gap:10px; align-items:flex-start; font-size:12px; }
  #ccard .sc { flex:1 1 260px; background:#fff; border-radius:14px; overflow:hidden; box-shadow:0 14px 34px rgba(11,25,48,.45); }
  #ccard .hd { background:linear-gradient(135deg,var(--navy),var(--navy2)); color:#fff; padding:9px 13px; font-size:15px; font-weight:800; border-bottom:3px solid var(--gold); }
  #ccard .kharif .hd { background:linear-gradient(135deg,#256b3f,#3f9a5c); } #ccard .rabi .hd { background:linear-gradient(135deg,#8a5a12,#b87d1e); }
  #ccard .hd small { display:block; font-size:10.5px; font-weight:600; color:#eef2f7; }
  #ccard .bl { padding:8px 13px 9px; border-bottom:1px solid var(--line); }
  #ccard .tg { font-size:10.5px; font-weight:800; } #ccard .hi .tg { color:#1f7a3d; } #ccard .lo .tg { color:#b3261e; }
  #ccard .cn { font-size:15px; font-weight:800; color:var(--navy); margin:1px 0 4px; }
  #ccard .cn small { font-size:10.5px; color:var(--muted); font-weight:600; margin-left:6px; }
  #ccard table { width:100%; border-collapse:collapse; } #ccard td { padding:2px 0; }
  #ccard td + td { text-align:right; font-weight:800; color:var(--navy); padding-left:8px; }
  #ccard td.up { color:#1f7a3d; } #ccard td.dn2 { color:#b3261e; }
  #ccard .ft { padding:6px 13px 8px; font-size:10.5px; color:var(--muted); }
  .tiff-img { image-rendering:pixelated; image-rendering:crisp-edges; }
  .tleg { min-width:210px; max-width:min(290px,72vw); padding:0 !important; overflow:hidden; }
  .tleg .th { display:flex; justify-content:space-between; align-items:center; gap:8px; padding:9px 12px 8px;
              background:linear-gradient(135deg,var(--navy),var(--navy2)); color:var(--gold); font-size:12px; }
  .tleg .th b { letter-spacing:.02em; }
  .tleg .tx { cursor:pointer; width:22px; height:22px; line-height:20px; text-align:center; border-radius:7px;
              background:rgba(255,255,255,.16); color:#fff; font-weight:800; user-select:none; }
  .tleg .ts { padding:6px 12px 2px; font-size:10.5px; color:var(--muted); word-break:break-all; }
  .tleg .tb { padding:4px 8px 10px; }
  .tleg .tl { max-height:min(300px,38vh); overflow-y:auto; padding:2px 4px; }
  .tleg .tr { display:flex; gap:9px; align-items:flex-start; padding:5px 4px; border-bottom:1px dashed var(--line); }
  .tleg .tr i { flex:none; width:18px; height:18px; border-radius:5px; margin-top:1px; border:1px solid rgba(0,0,0,.25); }
  .tleg .tn b { display:block; font-size:12.5px; color:var(--navy); line-height:1.2; }
  .tleg .tn small { display:block; font-size:10.5px; color:var(--muted); margin-top:1px; }
  .tleg .tc { font-size:10.5px; color:var(--muted); margin:7px 4px 0; display:flex; align-items:center; gap:8px; }
  .tleg .tc input { flex:1; accent-color:#B98220; }
  .cardbar { background:rgba(11,25,48,.94); color:#fff; border-radius:12px; padding:7px 9px; display:flex; flex-wrap:wrap; gap:6px; align-items:center;
             font-size:11px; box-shadow:0 6px 18px rgba(11,25,48,.35); max-width:260px; }
  .cardbar span { opacity:.8; }
  .cardbar button { border:0; border-radius:8px; padding:5px 10px; background:var(--gold); color:var(--navy); font-weight:800; font-size:11px; cursor:pointer; }
  .cardbar button:hover { filter:brightness(1.08); }
  .xcl { float:right; cursor:pointer; margin-left:10px; font-weight:800; font-size:12px; line-height:1; opacity:.85; color:var(--gold); }
  .xcl:hover { opacity:1; }
  .legend .xcl.dk { color:#8a1f1f; }
  .tleg .txs { display:flex; gap:6px; }
  .tsel .tselb { padding:8px 12px 11px; display:flex; flex-direction:column; gap:7px; }
  .tsel label { display:flex; flex-direction:column; gap:3px; font-size:10.5px; color:var(--muted); font-weight:700; letter-spacing:.03em; text-transform:uppercase; }
  .tsel select { padding:7px 8px; border-radius:9px; border:1px solid var(--line); background:#fff; color:var(--navy); font-size:12.5px; font-weight:600; text-transform:none; letter-spacing:0; }
  .tsel select:disabled { opacity:.55; }
  .tsel .tsd { font-size:11px; color:var(--navy); }
  .tsel .tselh { font-size:10.5px; color:var(--muted); line-height:1.35; }
  .tleg .tclip { display:flex; align-items:center; justify-content:space-between; gap:8px; margin:6px 10px 0; padding:5px 8px;
                 border-radius:8px; background:#fff6df; border:1px solid #e3c577; font-size:11px; color:#7a5200; }
  .tleg .tclip b { cursor:pointer; padding:2px 8px; border-radius:6px; background:#0B1930; color:#DDA83A; font-size:10.5px; white-space:nowrap; }
  .tleg .tnote { font-size:10.5px; color:#8a5d0c; margin:6px 4px 0; line-height:1.35; }
  @media (max-width:720px) {
    #panel { top:auto; height:48%; width:calc(100% - 24px); }
    #bar { right:12px; flex-wrap:wrap; } #tog { top:auto; bottom:12px; }
    #status { bottom:auto; top:108px; right:12px; }
  }
</style>
</head>
<body>
<div id="wrap">
  <div id="map"></div>
  <div id="bar">
    <span id="grip" title="Drag to move the search bar (double-click: back to place)">&#10303;</span>
    <input id="q" type="text" list="dl" placeholder="Search district / tehsil / circle / village...">
    <button id="go" class="btn">Search</button>
    <button id="clr" class="btn light">&#10005; Clear</button>
    <button id="reset" class="btn light">Maharashtra</button>
  </div>
  <datalist id="dl"></datalist>
  <button id="tog" title="Show crop panel">&#9776;</button>
  <div id="panel"></div>
  <div id="status">Loading map...</div>
</div>
<script>
(function () {
  var D = __DATA__;
  var TK = D.total_keys;
  /* what is selected on the page (Season / Year / Crop) - every number on the map follows it */
  var SEL = D.sel || {};
  var SHOWN = SEL.seasons || ['Kharif', 'Rabi'];
  var YEAR_ALL = !SEL.year || SEL.year === 'All Years';
  var ONE_CROP = !!(SEL.crop && SEL.crop !== 'All Crops');
  function isShown(s) { return SHOWN.indexOf(s) >= 0; }
  function selLine() {
    return (ONE_CROP ? SEL.crop : 'All crops') + ' · ' + (YEAR_ALL ? 'all years' : SEL.year) + ' · ' +
           (SHOWN.length === 2 ? 'Kharif + Rabi' : SHOWN[0]);
  }
  var MH = L.latLngBounds([15.60, 72.60], [22.10, 80.90]);
  var INDIA = L.latLngBounds([6.50, 68.00], [36.00, 97.50]);   // view only
  /* rank colours: 1st (highest crop area) = green  ->  last (lowest) = dark red */
  var PALETTE = ['#1a9850', '#66bd63', '#a6d96a', '#e6e04a', '#fdae61', '#f46d43', '#d73027', '#7f0000'];
  var KCOL = ['#2f8f4e', '#6cbf6f', '#a6d96a', '#d9ef8b', '#1b5e3b', '#8fb996'];
  var RCOL = ['#c9871a', '#e8b04a', '#f4d27a', '#8a5d0c', '#b38b4d'];

  function esc(x) { return String(x == null ? '' : x).replace(/[&<>"']/g, function (c) {
    return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); }
  function num(v) { return v == null ? '—' : Math.round(v).toLocaleString('en-IN'); }

  /* ---------- drag cards / buttons anywhere on the map ---------- */
  var WRAPEL = document.getElementById('wrap');
  function makeMovable(el, handleSel) {
    if (!el || el._mv) { return; }
    el._mv = true;
    var SKIP = 'input,select,textarea,a,option,label';
    el.addEventListener('pointerdown', function (ev) {
      if (ev.button !== undefined && ev.button !== 0) { return; }
      var t = ev.target;
      if (handleSel) { var h = t.closest ? t.closest(handleSel) : null; if (!h || !el.contains(h)) { return; } }
      else if (t.closest && t.closest(SKIP)) { return; }
      var sx = ev.clientX, sy = ev.clientY, moved = false;
      var r0 = el.getBoundingClientRect(), w = WRAPEL.getBoundingClientRect();
      var base = el._mvPos || [0, 0];
      function move(e) {
        var dx = e.clientX - sx, dy = e.clientY - sy;
        if (!moved) {
          if (Math.abs(dx) + Math.abs(dy) < 5) { return; }
          moved = true; document.body.style.userSelect = 'none'; el.classList.add('mving');
        }
        dx = Math.max(w.left - r0.left, Math.min(w.right - r0.right, dx));
        dy = Math.max(w.top - r0.top, Math.min(w.bottom - r0.bottom, dy));
        el._mvPos = [base[0] + dx, base[1] + dy];
        el.style.translate = el._mvPos[0] + 'px ' + el._mvPos[1] + 'px';
        e.preventDefault();
      }
      function up() {
        window.removeEventListener('pointermove', move);
        window.removeEventListener('pointerup', up);
        window.removeEventListener('pointercancel', up);
        document.body.style.userSelect = ''; el.classList.remove('mving');
        if (moved) {   /* it was a drag, not a click: swallow the click that follows */
          var stop = function (e2) { e2.stopImmediatePropagation(); e2.preventDefault(); };
          el.addEventListener('click', stop, true);
          setTimeout(function () { el.removeEventListener('click', stop, true); }, 0);
        }
      }
      window.addEventListener('pointermove', move, { passive: false });
      window.addEventListener('pointerup', up);
      window.addEventListener('pointercancel', up);
    });
    if (handleSel) {   /* double-click the handle: back to the original place */
      el.addEventListener('dblclick', function (ev) {
        var h = ev.target.closest ? ev.target.closest(handleSel) : null;
        if (h && el.contains(h)) { el._mvPos = [0, 0]; el.style.translate = ''; }
      });
    }
  }
  /* every area on the map is shown in plain HECTARE with Indian commas, e.g. 62,550 ha */
  function nf(v) { return Math.round(v).toLocaleString('en-IN'); }
  function lk(v, unit) {
    unit = unit || 'ha';
    if (v == null) { return '—'; }
    return nf(v) + ' ' + unit;
  }
  function short(v) { return lk(v); }
  function clean(n) { return String(n || '').replace(/\s*\(.*?\)\s*/g, ' ').trim(); }
  function key(dv, ds, th, ci) { return [dv || '', ds || '', th || '', ci || ''].join('|'); }
  function sumOf(e) { return D.summaries[key(e.division, e.district, e.tehsil, e.circle)] || null; }
  function dsum(n) { return D.summaries[key(D.division, n)] || null; }
  function crumb(e) {
    var p = [];
    if (e.division && e.level !== 'Division') { p.push(e.division + ' Division'); }
    if (e.district && (e.level === 'Tehsil' || e.level === 'Circle')) { p.push(e.district + ' District'); }
    if (e.tehsil && e.level === 'Circle') { p.push(e.tehsil + ' Tehsil'); }
    return p.join(' › ');
  }

  /* ---------- entity index (for the search bar) ---------- */
  var INDEX = D.index.map(function (r) {
    return { level: r[0], name: r[1], division: r[2], district: r[3], tehsil: r[4], circle: r[5] };
  });
  var LPRI = { District: 0, Tehsil: 1, Division: 2, Circle: 3 };
  function findMatches(q) {
    var ql = q.toLowerCase(), ex = [], st = [], ct = [];
    INDEX.forEach(function (e) {
      var n = e.name.toLowerCase();
      if (n === ql) { ex.push(e); } else if (n.indexOf(ql) === 0) { st.push(e); } else if (n.indexOf(ql) > -1) { ct.push(e); }
    });
    function srt(a, b) { return LPRI[a.level] - LPRI[b.level]; }
    return ex.sort(srt).concat(st.sort(srt)).concat(ct.sort(srt));
  }
  (function () {
    var dl = document.getElementById('dl'), seen = {}, h = '';
    INDEX.forEach(function (e) {
      if (seen[e.name]) { return; } seen[e.name] = 1;
      h += '<option value="' + esc(e.name) + '">' + esc(e.level + (crumb(e) ? ' · ' + crumb(e) : '')) + '</option>';
    });
    dl.innerHTML = h;
  })();

  /* ---------- base maps (all free, no key) ---------- */
  var street = L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}',
      { maxZoom: 19, maxNativeZoom: 17, attribution: 'Tiles &copy; Esri, HERE, Garmin, OpenStreetMap contributors' });
  var osm = L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',
      { maxZoom: 19, attribution: '&copy; OpenStreetMap contributors' });
  var topo = L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Topo_Map/MapServer/tile/{z}/{y}/{x}',
      { maxZoom: 19, maxNativeZoom: 17, attribution: 'Tiles &copy; Esri' });
  var gray = L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}',
      { maxZoom: 19, maxNativeZoom: 16, attribution: 'Tiles &copy; Esri' });
  var dark = L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}',
      { maxZoom: 19, maxNativeZoom: 16, attribution: 'Tiles &copy; Esri' });
  var sat = L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',
      { maxZoom: 19, maxNativeZoom: 18, attribution: 'Tiles &copy; Esri' });
  var places = L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}',
      { maxZoom: 19, maxNativeZoom: 15 });
  var hybrid = L.layerGroup([sat, places]);
  var grayRef = L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Reference/MapServer/tile/{z}/{y}/{x}',
      { maxZoom: 19, maxNativeZoom: 16 });
  var grayLbl = L.layerGroup([gray, grayRef]);        // clean light map with names: rank colours are easiest to read here
  var baseDefault = hybrid;                           // Satellite + labels is always the starting map

  var map = L.map('map', { layers: [baseDefault], zoomControl: false, minZoom: 3.5, maxZoom: 19,
                           zoomSnap: 0.25, wheelPxPerZoomLevel: 90, maxBounds: INDIA.pad(0.6), maxBoundsViscosity: 0.7 });
  map.createPane('mask'); map.getPane('mask').style.zIndex = 350;
  /* boundary lines (state / district / tehsil) always sit ABOVE the thematic layer (pane 380):
     a white casing (bhalo) under the dark line (bound) keeps them readable on every crop colour */
  map.createPane('bhalo'); map.getPane('bhalo').style.zIndex = 440;
  map.createPane('bound'); map.getPane('bound').style.zIndex = 450;
  function addHalo(g, target, w) {
    return L.geoJSON(g, { pane: 'bhalo', interactive: false, style: { color: '#ffffff', weight: w, opacity: 0.85, fill: false } }).addTo(target);
  }
  /* The mouse wheel scrolls the PAGE over the map (it used to be swallowed by the map and the page seemed stuck).
     The wheel zooms the map after one click on it, or at any time with Ctrl held. */
  map.scrollWheelZoom.disable();
  (function () {
    var mc = map.getContainer(), hint = document.createElement('div'), ht = 0;
    hint.id = 'wheelhint'; hint.textContent = 'Click the map (or hold Ctrl) to zoom with the mouse wheel';
    mc.appendChild(hint);
    map.on('click', function () { map.scrollWheelZoom.enable(); });
    map.on('mouseout', function () { map.scrollWheelZoom.disable(); });
    mc.addEventListener('wheel', function (ev) {
      if (map.scrollWheelZoom.enabled()) { return; }
      if (ev.ctrlKey || ev.metaKey) {
        ev.preventDefault();
        map.setZoomAround(map.mouseEventToContainerPoint(ev), map.getZoom() + (ev.deltaY < 0 ? 0.5 : -0.5));
        return;
      }
      hint.classList.add('on'); clearTimeout(ht);
      ht = setTimeout(function () { hint.classList.remove('on'); }, 1300);
    }, { passive: false });
  })();
  var pies = L.layerGroup();
  var rankLayer = L.layerGroup();
  var layerCtl = L.control.layers({ 'Light gray + names (best for colours)': grayLbl, 'Map (roads, cities, villages)': street, 'OpenStreetMap': osm, 'Terrain': topo,
                     'Light gray (best for colours)': gray, 'Dark': dark,
                     'Satellite': sat, 'Satellite + labels': hybrid },
                     { 'District rank + names': rankLayer, 'Kharif / Rabi pie markers': pies }, { position: 'topright' }).addTo(map);
  pies.addTo(map);
  rankLayer.addTo(map);
  L.control.zoom({ position: 'bottomright' }).addTo(map);
  L.control.scale({ imperial: false, position: 'bottomleft' }).addTo(map);
  map.fitBounds(MH);
  setTimeout(function () { map.invalidateSize(); }, 300);
  window.addEventListener('resize', function () { map.invalidateSize(); });
  /* zoom level -> how much is written on the map (badge only / + name / + value) */
  function zoomClass() {
    var z = map.getZoom(), c = map.getContainer();
    c.classList.toggle('zs', z < 6.75);
    c.classList.toggle('zm', z >= 6.75 && z < 8.25);
    c.classList.toggle('zl', z >= 8.25);
  }
  map.on('zoomend', zoomClass); zoomClass();
  /* fit a place so it is fully visible NEXT TO the side panel (not hidden behind it) */
  function flyFit(b, dur, maxZ, instant) {
    var sz = map.getSize(), wide = sz.x > 760 && bookMode;
    var o = wide ? { paddingTopLeft: [384, 64], paddingBottomRight: [40, 40] }
                 : { paddingTopLeft: [24, 64], paddingBottomRight: [24, bookMode ? Math.round(sz.y * 0.5) : 40] };
    if (maxZ) { o.maxZoom = maxZ; }
    if (instant) { o.animate = false; map.fitBounds(b, o); } else { o.duration = dur || 1.3; map.flyToBounds(b, o); }
  }

  var bookMode = !!D.from_book, cleared = false;
  var statusEl = document.getElementById('status');
  var panel = document.getElementById('panel');
  var tog = document.getElementById('tog');
  function setStatus(h) {
    statusEl.style.display = '';
    statusEl.innerHTML = h + (TIFF_HOLD ? '<span class="xcl" title="Remove this card">&#10005;</span>' : '');
    renderCardBar();
  }
  statusEl.addEventListener('click', function (ev) {
    if (ev.target.classList && ev.target.classList.contains('xcl')) { statusEl.style.display = 'none'; renderCardBar(); }
  });

  /* ---------- Nominatim (free) with browser cache ---------- */
  var mem = {};
  var lastNet = 0;
  function nominatim(query) {
    var k = 'yt_geo_v3:' + query;
    if (mem[k]) { return Promise.resolve(mem[k]); }
    try { var c = localStorage.getItem(k); if (c) { mem[k] = JSON.parse(c); return Promise.resolve(mem[k]); } } catch (e) {}
    var wait = Math.max(0, 1150 - (Date.now() - lastNet));
    return new Promise(function (r) { setTimeout(r, wait); }).then(function () {
      lastNet = Date.now();
      var url = 'https://nominatim.openstreetmap.org/search?format=jsonv2&limit=5&polygon_geojson=1&polygon_threshold=0.004' +
                '&countrycodes=in&viewbox=72.6,22.1,80.9,15.6&bounded=1&accept-language=en&q=' + encodeURIComponent(query);
      return fetch(url, { headers: { 'Accept': 'application/json' } }).then(function (r) { return r.json(); });
    }).then(function (data) {
      var slim = (data || []).map(function (x) {
        return { lat: x.lat, lon: x.lon, boundingbox: x.boundingbox, geojson: x.geojson, cls: x.class, type: x.type, display_name: x.display_name };
      });
      mem[k] = slim;
      try { localStorage.setItem(k, JSON.stringify(slim)); } catch (e) {}
      return slim;
    });
  }
  function isPoly(r) { return r && r.geojson && (r.geojson.type === 'Polygon' || r.geojson.type === 'MultiPolygon'); }
  function pick(results) {
    if (!results || !results.length) { return null; }
    var i;
    for (i = 0; i < results.length; i++) { if (isPoly(results[i]) && results[i].cls === 'boundary') { return results[i]; } }
    for (i = 0; i < results.length; i++) { if (isPoly(results[i])) { return results[i]; } }
    return results[0];
  }
  /* first query that gives a real boundary (polygon); a bare point is only the last resort */
  function firstHit(queries, idx, fb) {
    if (idx >= queries.length) { return Promise.resolve(fb || null); }
    return nominatim(queries[idx]).then(function (d) {
      var p = pick(d);
      if (p && isPoly(p)) { return p; }
      return firstHit(queries, idx + 1, fb || p);
    }).catch(function () { return fb || null; });
  }
  /* OpenStreetMap spells / names some districts differently (Raigarh = Raigad, Chhatrapati Sambhaji Nagar = Aurangabad ...).
     The name is compared without spaces, hyphens or capitals; every spelling is tried as "<name> district" first
     (a plain name could be matched to a town of the same name), then as a plain name. */
  var DIST_NAMES = {
    'raigarh': ['Raigad'], 'raigad': ['Raigad', 'Raigarh'],
    'chhatrapatisambhajinagar': ['Chhatrapati Sambhajinagar', 'Aurangabad'], 'sambhajinagar': ['Chhatrapati Sambhajinagar', 'Aurangabad'],
    'aurangabad': ['Chhatrapati Sambhajinagar', 'Aurangabad'],
    'ahilyanagar': ['Ahilyanagar', 'Ahmednagar'], 'ahmednagar': ['Ahilyanagar', 'Ahmednagar'], 'ahmadnagar': ['Ahilyanagar', 'Ahmednagar'],
    'dharashiv': ['Dharashiv', 'Osmanabad'], 'osmanabad': ['Dharashiv', 'Osmanabad'],
    'buldhana': ['Buldhana', 'Buldana'], 'buldana': ['Buldhana', 'Buldana'],
    'gondia': ['Gondia', 'Gondiya'], 'gondiya': ['Gondia', 'Gondiya'],
    'beed': ['Beed', 'Bid'], 'bid': ['Beed', 'Bid']
  };
  function distQueries(dn) {
    var key = String(dn).toLowerCase().replace(/[^a-z]/g, ''), M = ', Maharashtra, India';
    var names = (DIST_NAMES[key] || []).slice();
    if (names.indexOf(dn) < 0) { names.push(dn); }
    return names.map(function (n) { return n + ' district' + M; }).concat(names.map(function (n) { return n + M; }));
  }
  function boundsOf(res) {
    var b = res.boundingbox;
    return L.latLngBounds([parseFloat(b[0]), parseFloat(b[2])], [parseFloat(b[1]), parseFloat(b[3])]);
  }

  /* ---------- numbers ---------- */
  function seasonTotal(sm, s) { return sm && sm.seasons[s] ? sm.seasons[s][TK[s]] : null; }
  function grand(sm) {
    var k = seasonTotal(sm, 'Kharif'), r = seasonTotal(sm, 'Rabi');
    if (k == null && r == null) { return null; }
    return (k || 0) + (r || 0);
  }
  function mix(a, b, t) {
    var pa = [1, 3, 5].map(function (i) { return parseInt(a.substr(i, 2), 16); });
    var pb = [1, 3, 5].map(function (i) { return parseInt(b.substr(i, 2), 16); });
    return 'rgb(' + pa.map(function (x, i) { return Math.round(x + (pb[i] - x) * t); }).join(',') + ')';
  }
  var gMin = 0, gMax = 0;
  (function () {
    var vals = D.order.map(function (n) { return grand(dsum(n)); }).filter(function (v) { return v != null; });
    if (vals.length) { gMin = Math.min.apply(null, vals); gMax = Math.max.apply(null, vals); }
  })();
  /* rank of every district by total crop area: 1 = highest */
  var RANK = {}, RANKN = 0;
  (function () {
    var arr = D.order.map(function (n) { return { n: n, v: grand(dsum(n)) }; }).filter(function (o) { return o.v != null; });
    arr.sort(function (a, b) { return b.v - a.v; });
    arr.forEach(function (o, i) { RANK[o.n] = i + 1; });
    RANKN = arr.length;
  })();
  function colorAt(t) {
    var x = Math.max(0, Math.min(1, t)) * (PALETTE.length - 1), i = Math.min(PALETTE.length - 2, Math.floor(x));
    return mix(PALETTE[i], PALETTE[i + 1], x - i);
  }
  function rankColor(n) { return RANK[n] ? colorAt(RANKN > 1 ? (RANK[n] - 1) / (RANKN - 1) : 0) : '#cfd5db'; }

  /* ---------- side panel pieces ---------- */
  function cropRows(sm, s, color) {
    var obj = (sm && sm.seasons[s]) || {};
    var keys = Object.keys(obj), max = 0;
    keys.forEach(function (k) { if (k.indexOf('Total') !== 0 && obj[k] != null && obj[k] > max) { max = obj[k]; } });
    var h = '';
    keys.forEach(function (k) {
      var v = obj[k], isT = k.indexOf('Total') === 0;
      h += '<div class="row' + (isT ? ' tot' : '') + '"><div class="n">' + esc(k) + '</div><div class="v">' + lk(v) + '</div>';
      if (!isT) { h += '<div class="bar"><i style="width:' + (v && max ? Math.max(2, v / max * 100) : 0) + '%;background:' + color + '"></i></div>'; }
      h += '</div>';
    });
    return h;
  }
  function yearBars(sm, s, color) {
    var y = (sm && sm.years[s]) || {};
    var ks = Object.keys(y).sort();
    if (!ks.length) { return '<div class="note">No year-wise data.</div>'; }
    var max = Math.max.apply(null, ks.map(function (k) { return y[k]; })) || 1;
    return '<div class="yrs">' + ks.map(function (k) {
      return '<div title="' + esc(k) + ': ' + lk(y[k]) + '"><span class="yv">' + nf(y[k]) + '</span><i style="height:' + Math.max(3, y[k] / max * 46) + 'px;background:' + color + '"></i>' + esc(k.length > 4 ? k.slice(2) : k) + '</div>';
    }).join('') + '</div>';
  }
  function donut(sm, s, pal) {
    var o = (sm && sm.seasons[s]) || {};
    var items = Object.keys(o).filter(function (k) { return k.indexOf('Total') !== 0 && o[k] > 0; }).map(function (k) { return [k, o[k]]; });
    var tot = items.reduce(function (a, b) { return a + b[1]; }, 0);
    if (!tot) { return '<div class="mixb"><b>' + s.toUpperCase() + '</b><div class="note">No data</div></div>'; }
    var acc = 0, svg = '<svg class="dn" viewBox="0 0 36 36">', lg = '';
    items.forEach(function (it, i) {
      var p = it[1] / tot * 100, col = pal[i % pal.length];
      svg += '<circle r="15.9155" cx="18" cy="18" fill="none" stroke="' + col + '" stroke-width="5.5" stroke-dasharray="' + p.toFixed(2) + ' ' + (100 - p).toFixed(2) +
             '" stroke-dashoffset="' + (-acc).toFixed(2) + '"><title>' + esc(it[0]) + ': ' + p.toFixed(1) + '% · ' + lk(it[1]) + '</title></circle>';
      acc += p;
      lg += '<div><i style="background:' + col + '"></i>' + esc(it[0].replace('Short Duration', 'Short Dur.')) + ' ' + p.toFixed(0) + '% <b>' + nf(it[1]) + ' ha</b></div>';
    });
    var tt = nf(tot), fsz = (tt.length <= 6 ? 5.4 : (tt.length <= 9 ? 4.1 : 3.3));
    return '<div class="mixb"><b>' + s.toUpperCase() + '</b>' + svg + '<text x="18" y="19.6" text-anchor="middle" transform="rotate(90 18 18)" style="font-size:' + fsz + 'px;font-weight:800;fill:#0B1930">' + nf(tot) + '</text></svg><div class="lg">' + lg + '</div></div>';
  }
  function yrCount(sm, s) { var n = sm && sm.years && sm.years[s] ? Object.keys(sm.years[s]).length : 0; return n > 0 ? n : 1; }
  function summaryBody(sm) {
    var g = sm ? grand(sm) : null;
    if (g == null) { return '<div class=\"empty\">No crop data found in the database for this area.</div>'; }
    var k = seasonTotal(sm, 'Kharif'), r = seasonTotal(sm, 'Rabi');
    /* All Years selected -> this top box shows the AVERAGE per year (sum / number of years);
       a single chosen year stays as it was. Everything else on the map is unchanged. */
    var tag = 'TOTAL';
    if (YEAR_ALL) {
      tag = 'AVG';
      if (k != null) { k = k / yrCount(sm, 'Kharif'); }
      if (r != null) { r = r / yrCount(sm, 'Rabi'); }
      g = (isShown('Kharif') ? (k || 0) : 0) + (isShown('Rabi') ? (r || 0) : 0);
    }
    var chips = '';
    if (isShown('Kharif')) { chips += '<div class=\"chip k\"><div class=\"l\">KHARIF ' + tag + '</div><div class=\"v\">' + short(k) + '</div></div>'; }
    if (isShown('Rabi')) { chips += '<div class=\"chip r\"><div class=\"l\">RABI ' + tag + '</div><div class=\"v\">' + short(r) + '</div></div>'; }
    var yrNote = YEAR_ALL
      ? 'Yearly <b>average</b> of all years (' + esc(SEL.year_range || '2019-20 to 2025-26') + '), from the database.'
      : 'Year <b>' + esc(SEL.year) + '</b> only, from the database.';
    var h = '<div class=\"big\"><div class=\"l\">' + esc(YEAR_ALL ? selLine().toUpperCase().replace('ALL YEARS', 'AVG OF ALL YEARS') : selLine().toUpperCase()) + '</div><div class=\"v\" data-v=\"' + g + '\">' + lk(g) + '</div>' +
            '<div class=\"a\">≈ ' + lk(g * D.acre, 'acre') + ' &nbsp;·&nbsp; 1 ha = ' + D.acre + ' acre</div></div>' +
            '<div class=\"chips\">' + chips + '</div>' +
            '<div class=\"note\">All areas in <b>hectare (ha)</b>. ' + yrNote + '</div>';
    if (!ONE_CROP) {
      h += '<h4>CROP MIX</h4><div class=\"mix\">' + (isShown('Kharif') ? donut(sm, 'Kharif', KCOL) : '') + (isShown('Rabi') ? donut(sm, 'Rabi', RCOL) : '') + '</div>';
    }
    if (isShown('Kharif')) {
      h += '<h4 class=\"k\">KHARIF CROPS</h4>' + cropRows(sm, 'Kharif', '#3f9a5c');
      if (YEAR_ALL) { h += '<h4 class=\"k\">KHARIF · YEAR-WISE TOTAL</h4>' + yearBars(sm, 'Kharif', '#3f9a5c'); }
    }
    if (isShown('Rabi')) {
      h += '<h4 class=\"r\">RABI CROPS</h4>' + cropRows(sm, 'Rabi', '#d99a2b');
      if (YEAR_ALL) { h += '<h4 class=\"r\">RABI · YEAR-WISE TOTAL</h4>' + yearBars(sm, 'Rabi', '#d99a2b'); }
    }
    return h;
  }
  function districtList() {
    if (!D.order.length) { return ''; }
    var order = D.order.slice().sort(function (a, b) { return (grand(dsum(b)) || 0) - (grand(dsum(a)) || 0); });
    var top = grand(dsum(order[0])) || 1;
    var medals = ['&#129351; ', '&#129352; ', '&#129353; '];
    return '<h4>DISTRICTS · RANKED · CLICK TO ZOOM</h4>' + order.map(function (n, ix) {
      var v = grand(dsum(n));
      return '<div class="row dl" data-d="' + esc(n) + '"><div class="n"><span class="rkb" style="background:' + rankColor(n) + '">' + (ix + 1) + '</span>' + (medals[ix] || '') + esc(n) +
             '</div><div class="v">' + lk(v) + '</div><div class="bar"><i style="width:' + (v ? Math.max(2, v / top * 100) : 0) + '%;background:' + rankColor(n) + '"></i></div></div>';
    }).join('');
  }
  var currentOthers = [];
  function otherList(others) {
    currentOthers = others || [];
    if (!currentOthers.length) { return ''; }
    return '<h4>OTHER MATCHES · CLICK TO OPEN</h4>' + currentOthers.map(function (e, i) {
      return '<div class="row dl ml" data-m="' + i + '"><div class="n">' + esc(e.name) + '<small>' + esc(crumb(e)) + '</small></div><div class="v">' + esc(e.level) + '</div></div>';
    }).join('');
  }
  function countUp() {
    var els = panel.querySelectorAll('[data-v]');
    for (var i = 0; i < els.length; i++) {
      (function (el) {
        var target = parseFloat(el.getAttribute('data-v')), t0 = null;
        function step(ts) {
          if (t0 === null) { t0 = ts; }
          var p = Math.min(1, (ts - t0) / 900), e = 1 - Math.pow(1 - p, 3);
          el.textContent = lk(target * e);
          if (p < 1) { requestAnimationFrame(step); }
        }
        requestAnimationFrame(step);
      })(els[i]);
    }
  }
  function openPanel(level, name, sub, bodyHtml, backLabel, backFn) {
    panel.innerHTML = '<div class="ph"><span class="lv">' + esc(level.toUpperCase()) + '</span><div class="nm">' + esc(name) + '</div>' +
      (sub ? '<div class="cr">' + esc(sub) + '</div>' : '') +
      '<button class="xx" id="xx" title="Remove this card (bring it back with the menu button)">&#10005;</button>' +
      (backLabel ? '<button class="back" id="bk">&larr; ' + esc(backLabel) + '</button>' : '') + '</div><div class="pb">' + bodyHtml + '</div>';
    showPanel(); renderCardBar();
    document.getElementById('xx').onclick = function () { panel.classList.add('hide'); tog.classList.add('show'); renderCardBar(); };
    if (backFn) { document.getElementById('bk').onclick = backFn; }
    var rows = panel.querySelectorAll('.dl'), i;
    for (i = 0; i < rows.length; i++) {
      if (rows[i].getAttribute('data-d') !== null) { rows[i].onclick = function () { selectDistrict(this.getAttribute('data-d')); }; }
      else if (rows[i].getAttribute('data-dv') !== null) {
        rows[i].onclick = function () {
          var dn = this.getAttribute('data-dv');
          showEntity({ level: 'Division', name: dn, division: dn, district: '', tehsil: '', circle: '' }, []);
        };
      }
      else if (rows[i].getAttribute('data-m') !== null) {
        rows[i].onclick = function () {
          var idx = parseInt(this.getAttribute('data-m'), 10), pickd = currentOthers[idx];
          showEntity(pickd, currentOthers.filter(function (_, j) { return j !== idx; }));
        };
      }
    }
    countUp();
  }
  tog.onclick = function () { panel.classList.remove('hide'); tog.classList.remove('show'); renderCardBar(); };

  function panelDivision() {
    openPanel('Division', D.division + ' Division', 'Maharashtra', summaryBody(D.summaries[key(D.division)]) + districtList(), null, null);
  }
  function divisionList() {
    var names = D.division_names || [];
    if (!names.length) { return ''; }
    var order = names.slice().sort(function (a, b) {
      return (grand(D.summaries[key(b)]) || 0) - (grand(D.summaries[key(a)]) || 0);
    });
    var top = grand(D.summaries[key(order[0])]) || 1;
    var medals = ['&#129351; ', '&#129352; ', '&#129353; '];
    return '<h4>DIVISIONS · RANKED · CLICK TO ZOOM</h4>' + order.map(function (n, ix) {
      var v = grand(D.summaries[key(n)]);
      return '<div class="row dl" data-dv="' + esc(n) + '"><div class="n">' + (medals[ix] || '') + esc(n) + ' Division</div><div class="v">' + lk(v) +
             '</div><div class="bar"><i style="width:' + (v ? Math.max(2, v / top * 100) : 0) + '%;background:linear-gradient(90deg,#2a7f4a,#DDA83A)"></i></div></div>';
    }).join('');
  }
  function panelState() {
    openPanel('Maharashtra', 'Maharashtra State', 'All divisions · ' + selLine(),
              summaryBody(D.state_summary) + divisionList(),
              D.division ? D.division + ' Division' : null, D.division ? backToDivision : null);
  }
  function panelMaharashtra() {
    panel.innerHTML = '<div class="ph"><span class="lv">MAHARASHTRA</span><div class="nm">Crop map</div><div class="cr">Real map · free · no API key</div><button class="xx" id="xx" title="Remove this card (bring it back with the menu button)">&#10005;</button></div>' +
      '<div class="pb"><div class="empty">&#128269; <b>Search</b> any district, tehsil or circle on the bar above to see its ' +
      '<b>all-crop, all-year, Kharif + Rabi</b> totals.<br><br>Or select a <b>Division</b> in the filters: all its districts are outlined here, ' +
      'and a click on any district shows only that district.</div></div>';
    showPanel(); renderCardBar();
    document.getElementById('xx').onclick = function () { panel.classList.add('hide'); tog.classList.add('show'); renderCardBar(); };
  }
  function showPanel() {
    panel.classList.toggle('hide', !bookMode);
    tog.classList.remove('show');
  }

  /* ---------- state mask (dims everything outside Maharashtra) ---------- */
  var maskLoaded = false;
  function loadMask() {
    if (maskLoaded) { return Promise.resolve(); }
    maskLoaded = true;
    return firstHit(['Maharashtra, India'], 0).then(function (res) {
      if (!res || !isPoly(res)) { return; }
      var g = res.geojson, rings = [];
      function ring(r) { return r.map(function (p) { return [p[1], p[0]]; }); }
      if (g.type === 'Polygon') { rings.push(ring(g.coordinates[0])); }
      else { g.coordinates.forEach(function (pg) { rings.push(ring(pg[0])); }); }
      L.polygon([[[-85, -180], [-85, 180], [85, 180], [85, -180]]].concat(rings),
                { pane: 'mask', stroke: false, fillColor: '#0B1930', fillOpacity: 0.38, interactive: false }).addTo(map);
      if (TIFF_HOLD) { addHalo(g, map, 5); }
      L.geoJSON(g, { pane: TIFF_HOLD ? 'bound' : 'mask', interactive: false, style: { color: '#0B1930', weight: 2.2, dashArray: '2 5', fillOpacity: 0 } }).addTo(map);
    }).catch(function () {});
  }

  /* ---------- districts layer ---------- */
  var group = L.featureGroup().addTo(map);
  var extra = L.layerGroup().addTo(map);
  var layers = {};
  var active = null;

  function baseStyle(n) {
    if (TIFF_HOLD) { return { color: '#0B1930', weight: 1.8, fillColor: '#ffffff', fillOpacity: 0, opacity: 1 }; }
    return { color: '#ffffff', weight: 2.2, fillColor: rankColor(n), fillOpacity: 0.68, opacity: 1 };
  }
  function restyleAll() {
    Object.keys(layers).forEach(function (n) {
      var l = layers[n];
      if (active === n) { l.setStyle({ color: '#DDA83A', weight: 4.5, fillOpacity: TIFF_HOLD ? 0 : 0.5 }); l.bringToFront(); }
      else if (active) { l.setStyle(Object.assign(baseStyle(n), TIFF_HOLD ? { color: '#4b5563', weight: 1.4 } : { fillOpacity: 0.2, color: '#9aa4af' })); }
      else { l.setStyle(baseStyle(n)); }
    });
    tehsilGroup.eachLayer(function (t) { t.bringToFront(); });
    var mc = map.getContainer();
    mc.classList.toggle('hasact', !!active);
    [].forEach.call(mc.querySelectorAll('.dmk'), function (el) { el.classList.toggle('act', el.getAttribute('data-n') === active); });
  }
  function addDistrict(n, res) {
    var v = grand(dsum(n)), layer;
    if (isPoly(res)) {
      if (TIFF_HOLD) { addHalo(res.geojson, map, 5); }
      layer = L.geoJSON(res.geojson, { style: baseStyle(n), pane: TIFF_HOLD ? 'bound' : 'overlayPane' });
    }
    else { layer = L.circle([parseFloat(res.lat), parseFloat(res.lon)], { radius: 15000, color: '#fff', weight: 2, fillColor: rankColor(n), fillOpacity: .7 }); }
    attachCard(layer, D.division, n, '', 'Rank #' + (RANK[n] || '-') + ' · total ' + short(v));
    layer.on('mouseover', function () { if (active !== n) { layer.setStyle({ weight: 3.2, fillOpacity: TIFF_HOLD ? 0 : .85, color: '#0B1930' }); layer.bringToFront(); } });
    layer.on('mouseout', function () { restyleAll(); });
    layer.on('click', function () { selectDistrict(n); });
    layer._bounds = boundsOf(res);
    layer._geo = isPoly(res) ? res.geojson : null;     // polygon used to clip the thematic layer
    layers[n] = layer;
    group.addLayer(layer);
    layer.setStyle({ fillOpacity: 0 });
    setTimeout(restyleAll, 60);      // fade the colour in
    layer._anchor = anchorOf(res, layer);
    addPie(n, layer);
    addRankLabel(n, layer);
  }
  /* point inside the district where the pie / rank badge / name are drawn (centre of its largest polygon) */
  function anchorOf(res, layer) {
    var g = isPoly(res) ? res.geojson : null, best = null, bestA = -1;
    function inside(pt, r) {
      var c = false, i, j;
      for (i = 0, j = r.length - 1; i < r.length; j = i++) {
        if (((r[i][1] > pt[1]) !== (r[j][1] > pt[1])) && (pt[0] < (r[j][0] - r[i][0]) * (pt[1] - r[i][1]) / (r[j][1] - r[i][1]) + r[i][0])) { c = !c; }
      }
      return c;
    }
    function info(r) {
      var a = 0, cx = 0, cy = 0, i, p, q, f;
      for (i = 0; i < r.length - 1; i++) {
        p = r[i]; q = r[i + 1]; f = p[0] * q[1] - q[0] * p[1];
        a += f; cx += (p[0] + q[0]) * f; cy += (p[1] + q[1]) * f;
      }
      if (!a) { return null; }
      return { area: Math.abs(a / 2), lng: cx / (3 * a), lat: cy / (3 * a), ring: r };
    }
    if (g) {
      (g.type === 'Polygon' ? [g.coordinates] : g.coordinates).forEach(function (pg) {
        var ri = info(pg[0]); if (ri && ri.area > bestA) { bestA = ri.area; best = ri; }
      });
    }
    if (best && inside([best.lng, best.lat], best.ring)) { return L.latLng(best.lat, best.lng); }
    return layer._bounds.getCenter();
  }
  function pieSize(g) { return 30 + 34 * Math.sqrt(Math.max(0, (g - gMin) / ((gMax - gMin) || 1))); }
  function addRankLabel(n, layer) {
    var g = grand(dsum(n)), rk = RANK[n];
    if (!rk || !layer._anchor) { return; }
    var s = pieSize(g);
    var html = '<div class="dmk" data-n="' + esc(n) + '">' +
      '<span class="rbadge" style="background:' + rankColor(n) + ';left:' + Math.round(-s / 2 - 10) + 'px;top:' + Math.round(-s / 2 - 10) + 'px">' + rk + '</span>' +
      '<div class="dnm" style="top:' + Math.round(s / 2 + 3) + 'px"><b>' + esc(n) + '</b><small>' + short(g) + '</small></div></div>';
    rankLayer.addLayer(L.marker(layer._anchor, { icon: L.divIcon({ className: 'dmwrap', iconSize: [0, 0], iconAnchor: [0, 0], html: html }),
                                                  zIndexOffset: 900, interactive: false }));
  }
  function addPie(n, layer) {
    var sm = dsum(n), g = grand(sm);
    if (!g) { return; }
    var k = seasonTotal(sm, 'Kharif') || 0, kp = Math.round(k / g * 100);
    var size = pieSize(g);
    var icon = L.divIcon({ className: '', iconSize: [size, size], iconAnchor: [size / 2, size / 2],
      html: '<div class="pie" style="width:' + size + 'px;height:' + size + 'px;background:conic-gradient(#3f9a5c 0 ' + kp + '%,#d99a2b ' + kp + '% 100%)"></div>' });
    var mk = L.marker(layer._anchor || layer._bounds.getCenter(), { icon: icon, zIndexOffset: 500 });
    attachCard(mk, D.division, n, '', 'Kharif ' + lk(k) + ' · Rabi ' + lk(seasonTotal(sm, 'Rabi')));
    mk.on('click', function () { selectDistrict(n); });
    pies.addLayer(mk);
  }
  function clearExtra() { extra.clearLayers(); }
  function drawExtra(res) {
    clearExtra();
    if (isPoly(res)) {
      L.geoJSON(res.geojson, { interactive: false, style: { color: '#B98220', weight: 3.5, dashArray: '7 5', fillColor: '#DDA83A', fillOpacity: TIFF_HOLD ? 0 : .3, className: 'flow' } }).addTo(extra);
    } else {
      L.marker([parseFloat(res.lat), parseFloat(res.lon)], { icon: L.divIcon({ className: '', html: '<div class="pulse"></div>', iconSize: [22, 22], iconAnchor: [11, 11] }) }).addTo(extra);
    }
  }

  function selectDistrict(n, others) {
    active = n; clearExtra(); restyleAll();
    if (TIFF_HOLD) { setClip(layers[n] ? layers[n]._geo : null, n + ' District'); loadTehsils(n); syncSel(n, ''); }
    focusPoints(D.division, n);
    if (layers[n]) { flyFit(layers[n]._bounds, 1.3); }
    openPanel('District', n, D.division + ' Division', summaryBody(dsum(n)) + otherList(others), D.division + ' Division', backToDivision);
    setStatus('Showing: <b>' + esc(n) + ' District</b>' + (layers[n] ? '' : ' (boundary not found on map)'));
  }
  function backToDivision() {
    active = null; clearExtra(); restyleAll(); clearPoints();
    if (TIFF_HOLD) { setClip(null); clearTehsils(); syncSel('', ''); }
    if (group.getLayers().length) { flyFit(group.getBounds(), 1.3); }
    panelDivision();
    setStatus('Showing: <b>' + esc(D.division) + ' Division</b> · click a district');
  }
  function resetAll() {
    active = null; clearExtra(); restyleAll(); clearPoints();
    if (TIFF_HOLD) { setClip(null); clearTehsils(); syncSel('', ''); }
    flyFit(MH, 1.3);
    panelState();
    setStatus('Showing: <b>Maharashtra</b> · all divisions, ' + esc(selLine()));
  }

  /* ---------- show ANY place: zoom + crop sums ---------- */
  function geoQueries(e) {
    var n = clean(e.name), d = clean(e.district), t = clean(e.tehsil), M = ', Maharashtra, India';
    if (e.level === 'Division') { return [n + ' division' + M, n + M]; }
    if (e.level === 'District') { return distQueries(n); }
    if (e.level === 'Tehsil') { return [n + ', ' + d + M, n + ' taluka, ' + d + M, n + M]; }
    return [n + ', ' + t + ', ' + d + M, n + ', ' + d + M, n + M];
  }
  function noData(e) {
    return '<div class="empty">Crop totals for this <b>' + esc(e.level) + '</b> are not preloaded on the map.<br>Pick it once in the <b>Search location</b> box ' +
           'above the map (or in the Division / District / Tehsil filters) and the full crop data will appear here.</div>';
  }
  var searchTok = 0;     // lets Clear cancel a search whose answer is still on its way
  function showEntity(e, others) {
    var stok = ++searchTok;
    if (e.level === 'District' && D.division === e.division && layers[e.name]) { selectDistrict(e.name, others); return; }
    active = null; restyleAll(); clearExtra();
    if (TIFF_HOLD) {
      if (e.level === 'Tehsil' || e.level === 'Circle') { loadTehsils(e.district); syncSel(e.district, e.level === 'Tehsil' ? e.name : e.tehsil); }
      else { clearTehsils(); syncSel(e.level === 'District' ? e.name : '', ''); }
    }
    if (e.district && e.level !== 'Division') { focusPoints(e.division, e.district); } else { clearPoints(); }
    var sm = sumOf(e);
    var inDiv = D.division && e.division === D.division && e.level !== 'Division';
    openPanel(e.level, e.name, crumb(e), (sm ? summaryBody(sm) : noData(e)) + otherList(others),
              inDiv ? D.division + ' Division' : 'Maharashtra', inDiv ? backToDivision : resetAll);
    setStatus('<span class="spin"></span>Locating <b>' + esc(e.name) + '</b>…');
    (TIFF_HOLD && e.level === 'Tehsil' ? tehsilHit(e) : firstHit(geoQueries(e), 0)).then(function (res) {
      if (stok !== searchTok) { return; }
      if (!res && TIFF_HOLD && e.level === 'Tehsil') {
        var dl = layers[e.district];
        if (dl && dl._geo) { setClip(dl._geo, e.district + ' District'); }
        setStatus('<b>' + esc(e.name) + '</b> – its own boundary is not on the map, showing the ' + esc(e.district) + ' district part');
        return;
      }
      if (!res) { setStatus('<b>' + esc(e.name) + '</b> – exact boundary not found on the map' + (sm ? ' (crop data shown)' : '')); return; }
      drawExtra(res);
      if (TIFF_HOLD) { setClip(e.level === 'Division' ? null : clipOf(res), e.name + ' ' + e.level); }
      flyFit(boundsOf(res), 1.5, 15);
      setStatus('Showing: <b>' + esc(e.name) + ' ' + esc(e.level) + '</b>');
    });
  }

  /* ---------- legend ---------- */
  function addLegend() {
    var lg = L.control({ position: 'bottomright' });
    lg.onAdd = function () {
      var d = L.DomUtil.create('div', 'legend');
      makeMovable(d, null);
      d.innerHTML = '<b>District rank · crop area</b><br><span style="color:#667180">' + esc(selLine()) + ' · hectare (ha)</span><div class="g" style="background:linear-gradient(90deg,' + PALETTE.join(',') + ')"></div>' +
                    '<div class="t"><span><b style="color:#1a9850">#1 Highest</b><br>' + short(gMax) + '</span><span style="text-align:right"><b style="color:#b3261e">#' + RANKN + ' Lowest</b><br>' + short(gMin) + '</span></div>';
      if (TIFF_HOLD) {
        d.insertAdjacentHTML('afterbegin', '<span class="xcl dk" title="Remove this card">&#10005;</span>');
        var hideLg = registerCard(d, 'Crop area legend card', 'Crop area');
        d.querySelector('.xcl').onclick = hideLg;
        L.DomEvent.disableClickPropagation(d);
      }
      return d;
    };
    lg.addTo(map);
  }

  /* ---------- start ---------- */
  function filterEntity() {
    return { level: D.circle ? 'Circle' : 'Tehsil', name: D.circle || D.tehsil, division: D.division, district: D.district, tehsil: D.tehsil, circle: D.circle };
  }
  function finish() {
    districtsReady = true;
    if (tehsilFor) { var pend = tehsilFor; tehsilFor = null; loadTehsils(pend); }
    restyleAll();
    if (cleared) { return; }
    if (D.search) { showEntity(D.search, []); }
    else if (D.tehsil && D.district) { showEntity(filterEntity(), []); }
    else if (D.district) { selectDistrict(D.district); }
    else if (group.getLayers().length) {
      if (!TIFF_HOLD) { flyFit(group.getBounds(), 1.4); }
      setStatus('Showing: <b>' + esc(D.division) + ' Division</b> · click a district');
    }
  }
  function start() {
    if (!TIFF_HOLD) { loadDistrictDots(); }
    if (!D.division) {
      panelMaharashtra(); setStatus('Showing: <b>Maharashtra</b> · search a place or select a Division');
      if (D.search) { showEntity(D.search, []); }
      else if (!TIFF_HOLD) { flyFit(INDIA, 0, 0, true); }      // whole India on screen
      loadMask();
      return;
    }
    panelDivision(); addLegend();
    var names = D.order.slice();
    if (D.district && names.indexOf(D.district) > -1) { names.splice(names.indexOf(D.district), 1); names.unshift(D.district); }
    var done = 0, total = names.length, chain = Promise.resolve();
    setStatus('<span class="spin"></span>Loading ' + esc(D.division) + ' districts… 0/' + total);
    names.forEach(function (n) {
      chain = chain.then(function () {
        var dn = clean(n);
        return firstHit(distQueries(dn), 0).then(function (res) {
          done++;
          if (res) {
            addDistrict(n, res);
            if (!active && !cleared && !D.search && !TIFF_HOLD) { flyFit(group.getBounds(), 0, 0, true); }
          }
          setStatus('<span class="spin"></span>Loading ' + esc(D.division) + ' districts… ' + done + '/' + total);
          if (res && !cleared && D.district && n === D.district && !D.search && !D.tehsil) { selectDistrict(n); }
        });
      });
    });
    chain.then(finish).then(loadMask);
  }

  /* ---------- search bar ---------- */
  function manualSearch() {
    var q = document.getElementById('q').value.trim();
    if (!q) { return; }
    var m = findMatches(q);
    if (m.length) { showEntity(m[0], m.slice(1, 13)); return; }
    setStatus('Searching…');
    var ptok = ++searchTok;
    firstHit([q + ', Maharashtra, India'], 0).then(function (res) {
      if (ptok !== searchTok) { return; }
      if (!res) { setStatus('No result for <b>' + esc(q) + '</b>'); return; }
      active = null; restyleAll(); drawExtra(res);
      var nm = res.display_name.split(',').slice(0, 3).join(',');
      openPanel('Place', q, nm, '<div class="empty">&#128205; Village / place found on the map.<br>Crop totals are stored for <b>Division, District, Tehsil and Circle</b> – ' +
                'type one of those names to see sums, charts and crop mix.</div>', 'Maharashtra', resetAll);
      flyFit(boundsOf(res), 1.5, 16);
      setStatus('Showing: <b>' + esc(nm) + '</b>');
    });
  }
  document.getElementById('go').onclick = manualSearch;
  document.getElementById('q').addEventListener('keydown', function (e) { if (e.key === 'Enter') { manualSearch(); } });
  document.getElementById('q').addEventListener('change', manualSearch);
  function clearSearch() {
    searchTok++;
    document.getElementById('q').value = '';
    currentOthers = [];
    clearExtra();
    if (TIFF_HOLD) { clearClip(); setStatus('Selection cleared · showing the full thematic layer'); return; }
    cleared = true; bookMode = false; active = null; restyleAll(); clearPoints(); ptLock = false;
    panel.classList.add('hide'); tog.classList.remove('show'); renderCardBar();
    map.closePopup();
    flyFit(INDIA, 1.2);
    setStatus('Showing: <b>full map</b> · point on or click a district');
    return;
    if (D.tehsil && D.district) { showEntity(filterEntity(), []); }
    else if (D.district) { selectDistrict(D.district); }
    else if (D.division) { backToDivision(); }
    else { resetAll(); }
    setStatus('Search cleared');
  }
  document.getElementById('clr').onclick = clearSearch;
  document.getElementById('reset').onclick = resetAll;

  /* ---------- Kharif crop thematic layer (uploaded TIFF) ---------- */
  var TIFF_HOLD = !!(D.tiff && D.tiff.image);
  var tiffOverlay = null;
  /* canvas layer: draws the TIFF picture under the boundary lines and can clip it to one polygon */
  var TiffCanvas = L.Layer.extend({
    initialize: function (src, bounds, opts) {
      this._b = bounds; this._op = (opts && opts.opacity != null) ? opts.opacity : 1; this._clip = null; this._raf = 0;
      var me = this; this._img = new Image();
      this._img.onload = function () { me._schedule(); };
      this._img.src = src;
    },
    onAdd: function (m) {
      this._map = m;
      this._c = L.DomUtil.create('canvas', 'tiff-canvas leaflet-zoom-animated');
      this._c.style.pointerEvents = 'none';
      this._c.style.opacity = this._op;
      m.getPane('tiffpane').appendChild(this._c);
      m.on('move zoom viewreset resize moveend zoomend', this._schedule, this);
      m.on('zoomanim', this._animateZoom, this);
      this._schedule();
    },
    onRemove: function (m) {
      m.off('move zoom viewreset resize moveend zoomend', this._schedule, this);
      m.off('zoomanim', this._animateZoom, this);
      L.DomUtil.remove(this._c);
    },
    setOpacity: function (o) { this._op = o; if (this._c) { this._c.style.opacity = o; } },
    setClip: function (g) { this._clip = g || null; this._schedule(); },
    _animateZoom: function (e) {
      var m = this._map;
      var off = m._latLngToNewLayerPoint(m.containerPointToLatLng([0, 0]), e.zoom, e.center);
      L.DomUtil.setTransform(this._c, off, m.getZoomScale(e.zoom));
    },
    _schedule: function () {
      if (this._raf || !this._map) { return; }
      var me = this;
      this._raf = requestAnimationFrame(function () { me._raf = 0; me._draw(); });
    },
    _draw: function () {
      var m = this._map, c = this._c, sz = m.getSize(), img = this._img;
      if (!c) { return; }
      if (c.width !== sz.x) { c.width = sz.x; }
      if (c.height !== sz.y) { c.height = sz.y; }
      L.DomUtil.setPosition(c, m.containerPointToLayerPoint([0, 0]));
      var ctx = c.getContext('2d');
      ctx.clearRect(0, 0, c.width, c.height);
      if (!img.complete || !img.naturalWidth) { return; }
      var nw = m.latLngToContainerPoint(this._b.getNorthWest()), se = m.latLngToContainerPoint(this._b.getSouthEast());
      var dw = se.x - nw.x, dh = se.y - nw.y;
      if (dw <= 0 || dh <= 0) { return; }
      var x0 = Math.max(0, nw.x), y0 = Math.max(0, nw.y), x1 = Math.min(c.width, se.x), y1 = Math.min(c.height, se.y);
      if (x1 <= x0 || y1 <= y0) { return; }
      ctx.save();
      if (this._clip) {
        var g = this._clip, polys = g.type === 'Polygon' ? [g.coordinates] : g.coordinates;
        ctx.beginPath();
        polys.forEach(function (poly) {
          poly.forEach(function (ring) {
            ring.forEach(function (p, i) {
              var q = m.latLngToContainerPoint([p[1], p[0]]);
              if (i) { ctx.lineTo(q.x, q.y); } else { ctx.moveTo(q.x, q.y); }
            });
            ctx.closePath();
          });
        });
        ctx.clip('evenodd');
      }
      ctx.imageSmoothingEnabled = false;
      var kx = img.naturalWidth / dw, ky = img.naturalHeight / dh;
      ctx.drawImage(img, (x0 - nw.x) * kx, (y0 - nw.y) * ky, (x1 - x0) * kx, (y1 - y0) * ky, x0, y0, x1 - x0, y1 - y0);
      ctx.restore();
    }
  });
  var clipEl = null, tiffBounds = null;
  function clipOf(res) { return isPoly(res) ? res.geojson : null; }
  /* clip the thematic picture to one district / tehsil polygon (null = show the whole layer) */
  function setClip(g, label) {
    if (tiffOverlay) { tiffOverlay.setClip(g); }
    if (clipEl) {
      clipEl.style.display = g ? 'flex' : 'none';
      clipEl.firstChild.textContent = g ? 'Showing only: ' + (label || 'selection') : '';
    }
  }
  /* Clear: remove the clip + selection, back to the full thematic layer */
  function clearClip() {
    active = null; clearExtra(); restyleAll(); setClip(null); clearTehsils(); syncSel('', '');
    if (D.division) { panelDivision(); setStatus('Showing: <b>' + esc(D.division) + ' Division</b> · click a district'); }
    else { panelMaharashtra(); setStatus('Showing: <b>Maharashtra</b> · full thematic layer'); }
    if (tiffBounds) { map.flyToBounds(tiffBounds, { paddingTopLeft: [map.getSize().x > 900 ? 380 : 24, 60], paddingBottomRight: [24, 24], duration: 1.2 }); }
  }

  /* the TEHSIL's own boundary: the search must not return the district outline instead */
  function normName(s) { return clean(s).toLowerCase().replace(/\b(taluka|taluk|tahsil|tehsil|district|dist|tal)\b/g, '').replace(/[^a-z0-9]/g, ''); }
  function skeleton(s) { return normName(s).replace(/[aeiouyh]/g, '').replace(/(.)\1+/g, '$1').replace(/w/g, 'v'); }
  function lev(a, b) {
    var p = [], i, j;
    for (j = 0; j <= b.length; j++) { p[j] = j; }
    for (i = 1; i <= a.length; i++) {
      var prev = p[0]; p[0] = i;
      for (j = 1; j <= b.length; j++) {
        var t = p[j];
        p[j] = Math.min(p[j] + 1, p[j - 1] + 1, prev + (a.charAt(i - 1) === b.charAt(j - 1) ? 0 : 1));
        prev = t;
      }
    }
    return p[b.length];
  }
  /* how well does a map name fit the tehsil name?  3 exact, 2.5 same spelling skeleton (Kalmeshwar = Kalameshwar), 2 close */
  function nameScore(cand, want) {
    var c = normName(cand);
    if (!c || !want) { return 0; }
    if (c === want) { return 3; }
    var sk = skeleton(want);
    if (sk.length >= 3 && skeleton(cand) === sk) { return 2.5; }
    if (1 - lev(c, want) / Math.max(c.length, want.length) >= 0.78) { return 2; }
    return 0;
  }
  function bboxArea(r) { var b = r.boundingbox; return Math.abs((parseFloat(b[1]) - parseFloat(b[0])) * (parseFloat(b[3]) - parseFloat(b[2]))); }
  var distMem = {};
  function distInfo(d) {          // {area, bb:[south, west, north, east]} of the district
    if (distMem[d]) { return Promise.resolve(distMem[d]); }
    var l = layers[d];
    if (l && l._bounds) {
      var bb = l._bounds;
      distMem[d] = { area: (bb.getNorth() - bb.getSouth()) * (bb.getEast() - bb.getWest()), bb: [bb.getSouth(), bb.getWest(), bb.getNorth(), bb.getEast()] };
      return Promise.resolve(distMem[d]);
    }
    return firstHit(distQueries(d), 0).then(function (res) {
      if (!res) { return null; }
      var b = res.boundingbox.map(parseFloat);
      distMem[d] = { area: bboxArea(res), bb: [b[0], b[2], b[1], b[3]] };
      return distMem[d];
    });
  }

  /* ---- Overpass fallback: every tehsil (taluka) boundary of the district in ONE request ---- */
  function samePt(a, b) { return a[0] === b[0] && a[1] === b[1]; }
  function ringsOf(ways) {
    var segs = ways.map(function (w) { return w.slice(); }), out = [];
    while (segs.length) {
      var ring = segs.shift(), guard = 0;
      while (!samePt(ring[0], ring[ring.length - 1]) && segs.length && guard++ < 6000) {
        var end = ring[ring.length - 1], f = -1, rev = false, i;
        for (i = 0; i < segs.length; i++) {
          if (samePt(segs[i][0], end)) { f = i; break; }
          if (samePt(segs[i][segs[i].length - 1], end)) { f = i; rev = true; break; }
        }
        if (f < 0) { break; }
        var s2 = segs.splice(f, 1)[0];
        if (rev) { s2.reverse(); }
        ring = ring.concat(s2.slice(1));
      }
      if (ring.length > 3 && samePt(ring[0], ring[ring.length - 1])) { out.push(ring); }
    }
    return out;
  }
  function osmToResult(el, d) {
    var tg = el.tags || {}, outer = [], inner = [];
    (el.members || []).forEach(function (m) {
      if (m.type !== 'way' || !m.geometry || m.geometry.length < 2) { return; }
      var pts = m.geometry.map(function (p) { return [p.lon, p.lat]; });
      (m.role === 'inner' ? inner : outer).push(pts);
    });
    var rings = ringsOf(outer).concat(ringsOf(inner));
    if (!rings.length || !el.bounds) { return null; }
    var names = [tg.name, tg['name:en'], tg.alt_name, tg.official_name, tg['name:mr']].filter(Boolean);
    return {
      boundingbox: [String(el.bounds.minlat), String(el.bounds.maxlat), String(el.bounds.minlon), String(el.bounds.maxlon)],
      geojson: { type: 'MultiPolygon', coordinates: rings.map(function (r) { return [r]; }) },
      display_name: (tg.name || '') + ', ' + d, names: names, cls: 'boundary', type: 'administrative'
    };
  }
  var opMem = {};
  function overpassTehsils(d) {
    if (opMem[d]) { return opMem[d]; }
    opMem[d] = distInfo(d).then(function (di) {
      if (!di) { return []; }
      var pad = 0.03, bb = di.bb;
      var box = [bb[0] - pad, bb[1] - pad, bb[2] + pad, bb[3] + pad].join(',');
      var q = '[out:json][timeout:40];relation["boundary"="administrative"]["admin_level"~"^(6|7)$"](' + box + ');out geom;';
      var urls = ['https://overpass-api.de/api/interpreter', 'https://overpass.kumi.systems/api/interpreter'];
      function go(i) {
        if (i >= urls.length) { return Promise.resolve([]); }
        return fetch(urls[i], { method: 'POST', headers: { 'Content-Type': 'application/x-www-form-urlencoded' }, body: 'data=' + encodeURIComponent(q) })
          .then(function (r) { if (!r.ok) { throw new Error('overpass'); } return r.json(); })
          .then(function (j) { return (j.elements || []).map(function (el) { return osmToResult(el, d); }).filter(Boolean); })
          .catch(function () { return go(i + 1); });
      }
      return go(0);
    }).then(function (list) { if (!list.length) { delete opMem[d]; } return list; });
    return opMem[d];
  }

  function tehsilHit(e) {
    var n = clean(e.name), d = clean(e.district), M = ', Maharashtra, India', want = normName(n);
    var qs = [n + ' taluka, ' + d + ' district' + M, n + ' tahsil, ' + d + M, n + ' tehsil, ' + d + M,
              n + ', ' + d + ' district' + M, n + ' taluka' + M];
    return distInfo(d).then(function (di) {
      var maxA = di ? di.area : null, best = null, bestS = -1;
      function score(r, names) {
        if (!isPoly(r)) { return -1; }
        var disp = String(r.display_name || ''), ns = 0;
        (names && names.length ? names : [disp.split(',')[0]]).forEach(function (nm) { ns = Math.max(ns, nameScore(nm, want)); });
        if (ns < 2) { return -1; }
        if (maxA && bboxArea(r) >= maxA * 0.9) { return -1; }       // that is the whole district, not the tehsil
        var s = ns;
        if (disp.toLowerCase().indexOf(d.toLowerCase()) > -1) { s += 2; }
        if (r.category === 'boundary' || r.cls === 'boundary') { s += 1; }
        return s;
      }
      function take(list) { (list || []).forEach(function (r) { var s = score(r, r.names); if (s > bestS) { bestS = s; best = r; } }); }
      function step(i) {
        if (i >= qs.length) { return Promise.resolve(best); }
        return nominatim(qs[i]).then(function (arr) {
          take(arr);
          return bestS >= 4.5 ? best : step(i + 1);
        }).catch(function () { return step(i + 1); });
      }
      return step(0).then(function (r) {
        if (r) { return r; }
        return overpassTehsils(d).then(function (list) { take(list); return best; });   // spelling differs on the map
      });
    });
  }

  /* tehsil boundaries of the selected district (click a tehsil -> only that tehsil is shown) */
  var tehsilGroup = L.layerGroup().addTo(map);
  var tehsilFor = null, tehsilTok = 0, districtsReady = false;
  function clearTehsils() { tehsilTok++; tehsilFor = null; tehsilGroup.clearLayers(); }
  function loadTehsils(d) {
    if (!TIFF_HOLD || !D.division || !d || tehsilFor === d) { return; }
    tehsilGroup.clearLayers(); tehsilFor = d;
    var tok = ++tehsilTok;
    if (!districtsReady) { return; }      // finish() starts it once the district boundaries are drawn
    var chain = Promise.resolve();
    INDEX.filter(function (e) { return e.level === 'Tehsil' && e.division === D.division && e.district === d; }).forEach(function (e) {
      chain = chain.then(function () {
        if (tok !== tehsilTok) { return null; }
        return tehsilHit(e).then(function (res) {
          if (tok !== tehsilTok || !isPoly(res)) { return; }
          addHalo(res.geojson, tehsilGroup, 3.6);
          var l = L.geoJSON(res.geojson, { pane: 'bound', style: { color: '#0B1930', weight: 1.4, dashArray: '4 3', fillColor: '#ffffff', fillOpacity: 0, opacity: 0.95 } });
          l.bindTooltip(esc(e.name) + ' Tehsil', { sticky: true });
          l.on('mouseover', function () { l.setStyle({ weight: 3, dashArray: null }); });
          l.on('mouseout', function () { l.setStyle({ weight: 1.4, dashArray: '4 3' }); });
          l.on('click', function (ev) { L.DomEvent.stopPropagation(ev); showEntity(e, []); });
          tehsilGroup.addLayer(l);
        });
      });
    });
  }

  /* ================= ADDED: crop hover card + blinking tehsil points (Maharashtra only) ================= */
  var CARDS = {}, CARDINFO = {}, reCard = null;
  var ccard = document.createElement('div');
  ccard.id = 'ccard';
  WRAPEL.appendChild(ccard);

  function pctCell(p) {
    if (p == null) { return '<td>—</td>'; }
    return '<td class="' + (p > 0 ? 'up' : (p < 0 ? 'dn2' : '')) + '">' + (p > 0 ? '▲ +' : (p < 0 ? '▼ ' : '')) + p.toFixed(1) + '%</td>';
  }
  function cropBlock(r, cls, title) {
    var h = '<div class="bl ' + cls + '"><div class="tg">' + title + '</div><div class="cn">' + esc(r.crop) + '</div>' +
            '<table><tr><td>' + (r.n < 5 ? r.n + '-year' : '5-year') + ' average</td><td>' + r.avg + '</td><td></td></tr>';
    r.later.forEach(function (y) {
      h += '<tr><td>' + esc(y.year) + '</td>' +
           (y.area == null ? '<td colspan="2" class="na">Data not available</td>' : '<td>' + y.area + '</td>' + pctCell(y.pct)) + '</tr>';
    });
    return h + '</table></div>';
  }
  function cardHtml(dv, ds, th, extraLine) {
    var id = [dv, ds, th || ''].join('|'), c = CARDS[id] || {};
    var sub = (th ? 'Tehsil · ' + esc(ds) + ' District' : 'District · ' + esc(dv) + ' Division') + (extraLine ? ' · ' + esc(extraLine) : '');
    return ['Kharif', 'Rabi'].map(function (season) {
      var x = c[season];
      var h = '<div class="sc ' + season.toLowerCase() + '"><div class="hd">' + season + ' · ' + esc(th || ds) + '<small>' + sub + '</small></div>';
      if (!(id in CARDS)) { return h + '<div class="ft">Loading crop data…</div></div>'; }
      if (!x) { return h + '<div class="ft">' + season + ' data not available.</div></div>'; }
      h += cropBlock(x.high, 'hi', 'Highest crop');
      if (x.low) { h += cropBlock(x.low, 'lo', 'Lowest crop'); }
      return h + '<div class="ft">Area in hectare. Average of ' + esc(CARDINFO.base_label) + '; % is the change from that average.</div></div>';
    }).join('');
  }
  function placeCard(ev) {
    var w = WRAPEL.getBoundingClientRect(), o = ev.originalEvent;
    var x = o.clientX - w.left + 16, y = o.clientY - w.top + 16;
    if (x + ccard.offsetWidth > w.width - 8) { x -= ccard.offsetWidth + 32; }
    if (y + ccard.offsetHeight > w.height - 8) { y = w.height - ccard.offsetHeight - 8; }
    ccard.style.left = Math.max(8, x) + 'px';
    ccard.style.top = Math.max(8, y) + 'px';
  }
  function hideCard() { ccard.style.display = 'none'; reCard = null; }
  window.addEventListener('message', function (ev) {
    if (!ev.data || ev.data.yt !== 'cards') { return; }
    CARDINFO = ev.data.cards; CARDS = CARDINFO.cards;
    if (reCard) { reCard(); }
  });
  window.parent.postMessage({ yt: 'ready' }, '*');
  function attachCard(layer, dv, ds, th, extraLine) {
    function show(ev) {
      reCard = function () { ccard.innerHTML = cardHtml(dv, ds, th, extraLine); ccard.style.display = 'flex'; placeCard(ev); };
      reCard();
    }
    layer.on('mouseover', show);
    layer.on('mousemove', placeCard);
    layer.on('mouseout', hideCard);
    if (th) { layer.on('click', show); }          // touch screens: tap a point
  }
  map.on('movestart zoomstart click', hideCard);

  map.createPane('tpts'); map.getPane('tpts').style.zIndex = 640;
  var pointGroup = L.layerGroup().addTo(map);
  var ptFor = '', ptTok = 0, ptLock = false;
  function clearPoints() { ptTok++; ptFor = ''; pointGroup.clearLayers(); hideCard(); }
  function inGeo(ll, g) {
    if (!g) { return false; }
    var inside = false;
    (g.type === 'Polygon' ? [g.coordinates] : g.coordinates).forEach(function (pg) {
      pg.forEach(function (r) {
        for (var i = 0, j = r.length - 1; i < r.length; j = i++) {
          if (((r[i][1] > ll.lat) !== (r[j][1] > ll.lat)) &&
              (ll.lng < (r[j][0] - r[i][0]) * (ll.lat - r[i][1]) / (r[j][1] - r[i][1]) + r[i][0])) { inside = !inside; }
        }
      });
    });
    return inside;
  }
  var outlineGroup = L.layerGroup().addTo(map);
  var stateGeo = {};      // outlines of viewed districts: 'division|district' -> {geo, dv, ds}
  function districtGeo(dv, ds) {
    if (dv === D.division && layers[ds]) { return layers[ds]._geo; }
    return stateGeo[dv + '|' + ds] ? stateGeo[dv + '|' + ds].geo : null;
  }
  function makeDot(at, dv, ds, th) {
    var m = L.marker(at, { pane: 'tpts', icon: L.divIcon({ className: '', iconSize: th ? [16, 16] : [14, 14], iconAnchor: th ? [8, 8] : [7, 7], html: '<div class="tpt' + (th ? ' teh' : '') + '"></div>' }) });
    attachCard(m, dv, ds, th, '');
    return m;
  }
  /* district headquarters: the district points need no network request */
  var HQ = { mumbai: [18.96, 72.82], mumbaicity: [18.96, 72.82], mumbaisuburban: [19.12, 72.86], thane: [19.22, 72.98], palghar: [19.70, 72.77],
    raigad: [18.64, 72.87], raigarh: [18.64, 72.87], ratnagiri: [16.99, 73.30], sindhudurg: [16.11, 73.70], nashik: [20.00, 73.79], nasik: [20.00, 73.79],
    dhule: [20.90, 74.77], nandurbar: [21.37, 74.24], jalgaon: [21.01, 75.56], ahmednagar: [19.09, 74.74], ahmadnagar: [19.09, 74.74], ahilyanagar: [19.09, 74.74],
    pune: [18.52, 73.86], satara: [17.68, 74.00], sangli: [16.85, 74.58], solapur: [17.66, 75.91], kolhapur: [16.70, 74.24],
    aurangabad: [19.88, 75.34], sambhajinagar: [19.88, 75.34], chhatrapatisambhajinagar: [19.88, 75.34], jalna: [19.84, 75.88], beed: [18.99, 75.76], bid: [18.99, 75.76],
    latur: [18.40, 76.57], osmanabad: [18.18, 76.04], dharashiv: [18.18, 76.04], nanded: [19.15, 77.32], parbhani: [19.27, 76.77], hingoli: [19.72, 77.15],
    amravati: [20.93, 77.75], akola: [20.70, 77.00], washim: [20.11, 77.13], buldhana: [20.53, 76.18], buldana: [20.53, 76.18], yavatmal: [20.39, 78.13],
    nagpur: [21.15, 79.09], wardha: [20.75, 78.60], bhandara: [21.17, 79.65], gondia: [21.46, 80.20], gondiya: [21.46, 80.20],
    chandrapur: [19.96, 79.30], gadchiroli: [20.18, 80.00] };
  map.createPane('dpts'); map.getPane('dpts').style.zIndex = 640;
  var distDots = L.layerGroup().addTo(map), DOTS = [];
  function addStateDot(e, at) {
    DOTS.push({ dv: e.division, ds: e.district, at: at });
    var m = makeDot(at, e.division, e.district, '');
    m.on('click', function () { openDistrictDot(e.division, e.district, at); });
    distDots.addLayer(m);
  }
  function loadDistrictDots() {
    var chain = Promise.resolve();
    INDEX.filter(function (e) { return e.level === 'District'; }).forEach(function (e) {
      var at = HQ[clean(e.name).toLowerCase().replace(/[^a-z]/g, '')];
      if (at) { addStateDot(e, L.latLng(at[0], at[1])); return; }
      chain = chain.then(function () {      // a spelling that is not in the list above
        return firstHit(distQueries(clean(e.name)), 0).then(function (res) { if (res) { addStateDot(e, boundsOf(res).getCenter()); } });
      });
    });
  }
  /* zoomed out: district points; zoomed in on a district: its tehsil points */
  function dotVisibility() {
    if (map.getZoom() >= 8) { map.removeLayer(distDots); hideCard(); } else if (!map.hasLayer(distDots)) { map.addLayer(distDots); }
  }
  map.on('zoomend', dotVisibility);
  function openDistrictDot(dv, ds, at) {
    hideCard();
    if (dv === D.division && layers[ds]) { selectDistrict(ds); return; }
    focusPoints(dv, ds);
    map.flyTo(at, 9.25, { duration: 1 });
    openPanel('District', ds, dv + ' Division', summaryBody(D.summaries[key(dv, ds)]), 'Maharashtra', resetAll);
    setStatus('Showing: <b>' + esc(ds) + ' District</b> · point on a blinking dot for the tehsil');
  }

  /* outline of the viewed district (one request); hovering it shows the district card */
  var outlineJobs = {};
  function loadOutline(dv, ds) {
    var id = dv + '|' + ds;
    if (!outlineJobs[id]) {
      outlineJobs[id] = fetchOutline(dv, ds).then(function (g) {
        if (g) { drawHighlights(); } else { delete outlineJobs[id]; }
        return g;
      });
    }
    return outlineJobs[id];
  }
  function fetchOutline(dv, ds) {
    var have = districtGeo(dv, ds);
    if (have) { return Promise.resolve(have); }
    return firstHit(distQueries(clean(ds)), 0).then(function (res) {
      if (!isPoly(res)) { return null; }
      var base = { color: '#F3D48B', weight: 1, opacity: 0.9, fillColor: '#F3D48B', fillOpacity: 0 };
      var l = L.geoJSON(res.geojson, { style: base }).addTo(outlineGroup);
      stateGeo[dv + '|' + ds] = { geo: res.geojson, dv: dv, ds: ds };
      attachCard(l, dv, ds, '', '');
      if (ptFor === dv + '|' + ds) { flyFit(boundsOf(res), 0.8); ptLock = true; }
      return res.geojson;
    });
  }
  /* zoomed in: every district boundary gets a thin gold line */
  var HL_ZOOM = 8;
  map.createPane('hl'); map.getPane('hl').style.zIndex = 455; map.getPane('hl').style.pointerEvents = 'none';
  var hlGroup = L.layerGroup().addTo(map), hlDone = {};
  function addHighlight(id, g) {
    if (!g || hlDone[id]) { return; }
    hlDone[id] = true;
    [{ color: '#0B1930', weight: 3, opacity: 0.5 }, { color: '#F3D48B', weight: 1.4, opacity: 1 }].forEach(function (st) {
      st.fill = false;
      hlGroup.addLayer(L.geoJSON(g, { pane: 'hl', interactive: false, style: st }));
    });
  }
  function drawHighlights() {
    if (map.getZoom() < HL_ZOOM) { map.removeLayer(hlGroup); map.removeLayer(outlineGroup); return; }
    if (!map.hasLayer(hlGroup)) { map.addLayer(hlGroup); }
    if (!map.hasLayer(outlineGroup)) { map.addLayer(outlineGroup); }
    Object.keys(layers).forEach(function (n) { addHighlight(D.division + '|' + n, layers[n]._geo); });
    Object.keys(stateGeo).forEach(function (k) { addHighlight(k, stateGeo[k].geo); });
  }
  /* boundaries that are on screen and not loaded yet are fetched one after another */
  var hlChain = Promise.resolve();
  function highlightVisible() {
    drawHighlights();
    if (TIFF_HOLD || map.getZoom() < HL_ZOOM) { return; }
    var view = map.getBounds().pad(0.25);
    DOTS.forEach(function (d) {
      if (!view.contains(d.at) || districtGeo(d.dv, d.ds)) { return; }
      hlChain = hlChain.then(function () {
        if (map.getZoom() < HL_ZOOM || !map.getBounds().pad(0.25).contains(d.at)) { return null; }   // moved away meanwhile
        return loadOutline(d.dv, d.ds);
      });
    });
  }
  map.on('moveend', highlightVisible);

  /* only names and centre points of the talukas (small, quick answer), kept in the browser */
  function tehsilCentres(ds, g) {
    var k = 'yt_teh_v1:' + ds;
    try { var c = localStorage.getItem(k); if (c) { return Promise.resolve(JSON.parse(c)); } } catch (e) {}
    var pts = [];
    (g.type === 'Polygon' ? [g.coordinates] : g.coordinates).forEach(function (pg) { pts = pts.concat(pg[0]); });
    var b = L.latLngBounds(pts.map(function (p) { return [p[1], p[0]]; }));
    var q = '[out:json][timeout:25];relation["boundary"="administrative"]["admin_level"~"^(6|7)$"](' +
            [b.getSouth(), b.getWest(), b.getNorth(), b.getEast()].join(',') + ');out tags center;';
    return fetch('https://overpass-api.de/api/interpreter?data=' + encodeURIComponent(q))
      .then(function (r) { if (!r.ok) { throw new Error('overpass'); } return r.json(); })
      .then(function (j) {
        var list = (j.elements || []).filter(function (el) { return el.center && el.tags; }).map(function (el) {
          var t = el.tags;
          return { at: el.center, names: [t.name, t['name:en'], t.alt_name, t.official_name].filter(Boolean) };
        });
        if (list.length) { try { localStorage.setItem(k, JSON.stringify(list)); } catch (e) {} }
        return list;
      }).catch(function () { return []; });
  }
  function showPoints(dv, ds) {
    var id = dv + '|' + ds;
    if (ptFor === id) { return; }
    clearPoints(); ptFor = id;
    window.parent.postMessage({ yt: 'need', key: id }, '*');      // tehsil cards of this district only
    var tok = ptTok;
    var tehs = INDEX.filter(function (e) { return e.level === 'Tehsil' && e.division === dv && e.district === ds; });
    loadOutline(dv, ds).then(function (dg) {
      if (tok !== ptTok) { return null; }
      return (dg ? tehsilCentres(ds, dg) : Promise.resolve([])).then(function (list) {
        if (tok !== ptTok) { return; }
        var pairs = [], usedT = {}, usedR = {};
        list.forEach(function (r, ri) {
          if (!inGeo({ lat: r.at.lat, lng: r.at.lon }, dg)) { return; }     // neighbour district
          tehs.forEach(function (e, ti) {
            var sc = 0;
            r.names.forEach(function (nm) { sc = Math.max(sc, nameScore(nm, normName(e.name))); });
            if (sc >= 2) { pairs.push([sc, ti, ri]); }
          });
        });
        pairs.sort(function (a, b) { return b[0] - a[0]; });
        pairs.forEach(function (p) {
          if (usedT[p[1]] || usedR[p[2]]) { return; }
          usedT[p[1]] = usedR[p[2]] = true;
          pointGroup.addLayer(makeDot([list[p[2]].at.lat, list[p[2]].at.lon], dv, ds, tehs[p[1]].name));
        });
        var missing = [], chain = Promise.resolve();
        tehs.forEach(function (e, ti) {
          if (usedT[ti]) { return; }
          chain = chain.then(function () {
            if (tok !== ptTok) { return null; }
            return tehsilHit(e).then(function (res) {
              if (tok !== ptTok) { return; }
              if (isPoly(res)) { pointGroup.addLayer(makeDot(anchorOf(res, { _bounds: boundsOf(res) }), dv, ds, e.name)); }
              else { missing.push(e.name); }
            });
          });
        });
        return chain.then(function () {
          if (tok === ptTok && missing.length) { setStatus('Tehsil location not found on map: <b>' + missing.map(esc).join(', ') + '</b>'); }
        });
      });
    }).catch(function () {
      if (tok === ptTok) { ptFor = ''; setStatus('Tehsil points could not be loaded. Click the district again.'); }
    });
  }
  /* a district was clicked / searched: show its points, and do not let the fly-to pick another district */
  function focusPoints(dv, ds) { ptLock = true; showPoints(dv, ds); }
  /* zooming into a district by hand also shows its tehsil points */
  map.on('moveend', function () {
    if (ptLock) { ptLock = false; return; }
    var z = map.getZoom();
    if (z < 7.5) { clearPoints(); return; }
    if (z < 8.75) { return; }
    var c = map.getCenter(), hit = null, best = Infinity;
    Object.keys(layers).forEach(function (n) { if (inGeo(c, layers[n]._geo)) { hit = { dv: D.division, ds: n }; } });
    Object.keys(stateGeo).forEach(function (k) { if (inGeo(c, stateGeo[k].geo)) { hit = stateGeo[k]; } });
    if (!hit) {
      DOTS.forEach(function (d) { var m = map.distance(c, d.at); if (m < best && map.getBounds().contains(d.at)) { best = m; hit = d; } });
    }
    if (hit) { showPoints(hit.dv, hit.ds); }
  });

  /* a card that can be removed with its X and brought back from the layer control (top-right icon) */
  var cardList = [], cardBarEl = null;
  function renderCardBar() {
    if (!cardBarEl) { return; }
    var h = '';
    cardList.forEach(function (c, i) { if (c.hidden ? c.hidden() : c.el.style.display === 'none') { h += '<button data-i="' + i + '">&#43; ' + esc(c.short) + '</button>'; } });
    cardBarEl.innerHTML = h ? '<span>Show removed cards:</span>' + h : '';
    cardBarEl.style.display = h ? '' : 'none';
  }
  function registerCard(el, label, short) {
    var g = L.layerGroup().addTo(map);
    layerCtl.addOverlay(g, label);
    map.on('overlayadd overlayremove', function (ev) {
      if (ev.layer === g) { el.style.display = ev.type === 'overlayadd' ? '' : 'none'; renderCardBar(); }
    });
    cardList.push({ el: el, short: short || label, show: function () { map.addLayer(g); } });
    return function () { map.removeLayer(g); };
  }
  /* a small bar (top-right) that shows a button for every removed card to bring it back */
  function addCardBar() {
    var c = L.control({ position: 'topright' });
    c.onAdd = function () {
      var d = L.DomUtil.create('div', 'cardbar');
      makeMovable(d, null);
      d.style.display = 'none';
      L.DomEvent.disableClickPropagation(d);
      L.DomEvent.on(d, 'click', function (ev) {
        var b = ev.target.closest ? ev.target.closest('button') : null;
        if (b && cardList[+b.getAttribute('data-i')]) { cardList[+b.getAttribute('data-i')].show(); }
      });
      cardBarEl = d;
      return d;
    };
    c.addTo(map);
    cardList.push({ el: statusEl, short: 'Status', show: function () { statusEl.style.display = ''; renderCardBar(); } });
    cardList.push({ el: panel, short: 'Crop panel', hidden: function () { return panel.classList.contains('hide'); },
                    show: function () { panel.classList.remove('hide'); tog.classList.remove('show'); renderCardBar(); } });
  }

  /* ---- District / Tehsil selector: only while a thematic layer is shown; lists the districts and
         tehsils of the division the uploaded TIFF belongs to ---- */
  var selDiv = null, selEl = null;
  function sortByName(a, b) { return a.name < b.name ? -1 : a.name > b.name ? 1 : 0; }
  function selDistricts() { return INDEX.filter(function (e) { return e.level === 'District' && e.division === selDiv; }).sort(sortByName); }
  function selTehsils(d) { return INDEX.filter(function (e) { return e.level === 'Tehsil' && e.division === selDiv && e.district === d; }).sort(sortByName); }
  function optHtml(first, list) {
    return '<option value="">' + esc(first) + '</option>' + list.map(function (e) { return '<option value="' + esc(e.name) + '">' + esc(e.name) + '</option>'; }).join('');
  }
  function overlapRatio(a, b) {
    var ix = Math.max(0, Math.min(a.getNorth(), b.getNorth()) - Math.max(a.getSouth(), b.getSouth())) *
             Math.max(0, Math.min(a.getEast(), b.getEast()) - Math.max(a.getWest(), b.getWest()));
    var ua = (a.getNorth() - a.getSouth()) * (a.getEast() - a.getWest()), ub = (b.getNorth() - b.getSouth()) * (b.getEast() - b.getWest());
    return ix / ((ua + ub - ix) || 1);
  }
  /* which division is the TIFF in?  file name first, then the TIFF's location */
  function detectDivision(T) {
    var fn = String(T.name || '').toLowerCase().replace(/[^a-z]/g, '');
    var divs = INDEX.filter(function (e) { return e.level === 'Division'; });
    var byName = divs.filter(function (e) { var k = clean(e.name).toLowerCase().replace(/[^a-z]/g, ''); return k && fn.indexOf(k) > -1; });
    var cand = byName.length ? byName : divs;
    if (cand.length === 1) { return Promise.resolve(cand[0].name); }
    var best = null, bestV = 0.08, chain = Promise.resolve();
    cand.forEach(function (e) {
      chain = chain.then(function () {
        return firstHit(geoQueries(e), 0).then(function (res) {
          if (!res) { return; }
          var v = overlapRatio(tiffBounds, boundsOf(res));
          if (v > bestV) { bestV = v; best = e.name; }
        });
      });
    });
    return chain.then(function () { return best; });
  }
  function syncSel(d, t) {
    if (!selEl) { return; }
    var sd = selEl.querySelector('.sd'), st2 = selEl.querySelector('.stl');
    if (!selDiv || !sd) { return; }
    if (d && !selDistricts().some(function (e) { return e.name === d; })) { return; }
    sd.value = d || '';
    st2.innerHTML = optHtml('All tehsils', d ? selTehsils(d) : []);
    st2.disabled = !d;
    st2.value = t || '';
  }
  function entOf(level, name) {
    for (var i = 0; i < INDEX.length; i++) { var e = INDEX[i]; if (e.level === level && e.name === name && e.division === selDiv) { return e; } }
    return null;
  }
  function addSelector() {
    var ctl = L.control({ position: 'topright' });
    ctl.onAdd = function () {
      var d = L.DomUtil.create('div', 'legend tleg tsel');
      makeMovable(d, '.th');
      d.innerHTML = '<div class="th"><b>Select district / tehsil</b><span class="txs"><span class="tx tcl" title="Remove this card">&#10005;</span></span></div>' +
        '<div class="tselb"><div class="tsd">Finding the division of this TIFF…</div>' +
        '<label>District<select class="sd" disabled><option value="">All districts</option></select></label>' +
        '<label>Tehsil<select class="stl" disabled><option value="">All tehsils</option></select></label>' +
        '<div class="tselh">Only the chosen district / tehsil part of the thematic layer is shown. Choose “All” (or press Clear) to see the whole layer.</div></div>';
      L.DomEvent.disableClickPropagation(d);
      L.DomEvent.disableScrollPropagation(d);
      selEl = d;
      var sd = d.querySelector('.sd'), st2 = d.querySelector('.stl');
      sd.onchange = function () {
        if (!sd.value) { clearClip(); return; }
        st2.innerHTML = optHtml('All tehsils', selTehsils(sd.value)); st2.disabled = false;
        var e = entOf('District', sd.value); if (e) { showEntity(e, []); }
      };
      st2.onchange = function () {
        var e = st2.value ? entOf('Tehsil', st2.value) : entOf('District', sd.value);
        // tehsil names can repeat in other districts: take the one of the chosen district
        if (st2.value) { e = selTehsils(sd.value).filter(function (x) { return x.name === st2.value; })[0] || e; }
        if (e) { showEntity(e, []); }
      };
      var hideSel = registerCard(d, 'District / Tehsil selector card', 'Select area');
      d.querySelector('.tcl').onclick = hideSel;
      return d;
    };
    ctl.addTo(map);
    detectDivision(D.tiff).then(function (name) {
      selDiv = name || D.division || null;
      var info = selEl.querySelector('.tsd');
      if (!selDiv) { info.textContent = 'Division of this TIFF could not be found.'; return; }
      info.innerHTML = 'Division: <b>' + esc(selDiv) + '</b>';
      var sd = selEl.querySelector('.sd');
      sd.innerHTML = optHtml('All districts', selDistricts()); sd.disabled = false;
      syncSel(active || '', '');
    }).catch(function () { selEl.querySelector('.tsd').textContent = 'Division of this TIFF could not be found.'; });
  }

  function addTiff() {
    var T = D.tiff;
    if (!T || !T.image) { return; }
    map.createPane('tiffpane');
    map.getPane('tiffpane').style.zIndex = 380;      // above the dark mask, BELOW the boundary lines (overlay pane = 400)
    var b = L.latLngBounds([T.bounds[0], T.bounds[1]], [T.bounds[2], T.bounds[3]]);
    tiffBounds = b;
    tiffOverlay = new TiffCanvas(T.image, b, { opacity: 0.92 }).addTo(map);
    layerCtl.addOverlay(tiffOverlay, 'Kharif crop thematic layer (TIFF)');
    var wide = map.getSize().x > 900;
    map.fitBounds(b, { paddingTopLeft: [wide ? 380 : 24, 60], paddingBottomRight: [24, 24] });
    addCardBar();
    addSelector();
    var lg = L.control({ position: 'topright' });
    lg.onAdd = function () {
      var d = L.DomUtil.create('div', 'legend tleg');
      makeMovable(d, '.th');
      var rows = '';
      (T.classes || []).forEach(function (c) {
        rows += '<div class="tr"><i style="background:' + esc(c.color) + '"></i><div class="tn"><b>' + esc(c.name) + '</b>' +
                '<small>' + (c.code ? esc(c.code) + ' &middot; ' : '') + 'Class ' + esc(c.value) + ' &middot; ' + num(c.area_ha) + ' ha &middot; ' + esc(c.pct) + '%</small></div></div>';
      });
      if (T.more) { rows += '<div class="tr"><div class="tn"><small>+ ' + esc(T.more) + ' more classes</small></div></div>'; }
      d.innerHTML = '<div class="th"><b>' + esc(T.title) + '</b><span class="txs"><span class="tx" title="Minimise / open">&#8211;</span><span class="tx tcl" title="Remove this card">&#10005;</span></span></div>' +
                    '<div class="ts">' + esc(T.name) + '</div>' +
                    '<div class="tclip" style="display:none"><span></span><b title="Remove the clip and show the full layer">&#10005; Clear</b></div>' +
                    '<div class="tb"><div class="tl">' + rows + '</div>' +
                    '<label class="tc">Opacity <input type="range" min="15" max="100" value="92"></label>' +
                    (T.note ? '<div class="tnote">' + esc(T.note) + '</div>' : '') + '</div>';
      L.DomEvent.disableClickPropagation(d);
      L.DomEvent.disableScrollPropagation(d);
      var body = d.querySelector('.tb'), tx = d.querySelector('.tx');
      tx.onclick = function () {
        var hid = body.style.display === 'none';
        body.style.display = hid ? '' : 'none';
        tx.innerHTML = hid ? '&#8211;' : '+';
      };
      d.querySelector('input').oninput = function () { tiffOverlay.setOpacity(this.value / 100); };
      clipEl = d.querySelector('.tclip');
      clipEl.querySelector('b').onclick = clearClip;
      var hideTl = registerCard(d, 'Thematic legend card', 'Legend');
      d.querySelector('.tcl').onclick = hideTl;
      return d;
    };
    lg.addTo(map);
  }
  addTiff();

  makeMovable(panel, '.ph');                       // left crop panel: drag its header
  makeMovable(document.getElementById('bar'), '#grip');   // whole search bar: drag the grip
  makeMovable(document.getElementById('clr'), null);      // Clear button
  makeMovable(document.getElementById('reset'), null);    // Maharashtra button
  makeMovable(document.getElementById('go'), null);
  makeMovable(statusEl, null);

  start();
})();
</script>
</body>
</html>"""


def _loc_signature(tree) -> tuple:
    """Cheap fingerprint of the location tree (so cached map data refreshes when the database list changes)."""
    return tuple((dv, len(ds), sum(len(t) for t in ds.values())) for dv, ds in tree.items())


@st.cache_data(show_spinner=False, ttl=1800, max_entries=2)
def _map_search_index_cached(_tree, sig):
    return build_map_search_index(_tree)


@st.cache_data(show_spinner=False, ttl=1800, max_entries=12)
def _map_crop_data_cached(_tree, sig, division, district, tehsil, circle, season_sel, year_sel, crop_sel):
    """build_map_crop_data() for one selection, computed once and reused (CLEAR / View Book / reruns stay fast)."""
    return build_map_crop_data(
        _tree, division, district, tehsil, circle,
        search_target=None, search_index=_map_search_index_cached(_tree, sig),
        season_sel=season_sel, year_sel=year_sel, crop_sel=crop_sel,
    )


@st.cache_data(show_spinner=False, ttl=1800, max_entries=6)
def _map_html_cached(sel_key, tiff_key, _map_data):
    return build_maharashtra_map_html(_map_data)


def build_maharashtra_map_html(map_data: dict) -> str:
    """Return the self-contained live crop map for the current selection."""
    payload = json.dumps(map_data, ensure_ascii=False).replace("</", "<\\/")
    return MAHARASHTRA_MAP_TEMPLATE.replace("__DATA__", payload)


SCROLL_TO_MAP_HTML = """<script>
(function () {
  var tries = 0;
  function go() {
    try {
      var d = window.parent.document;
      var t = [].slice.call(d.querySelectorAll('.section-title')).filter(function (e) { return e.textContent.trim() === 'Live crop map'; })[0];
      if (t) { (t.closest('.section-card') || t).scrollIntoView({ behavior: 'smooth', block: 'start' }); return; }
    } catch (e) {}
    if (++tries < 25) { setTimeout(go, 160); }
  }
  setTimeout(go, 250);
})();
</script>"""


JARVIS_DRAG_HTML = """<script>
(function () {
  function main() {
  var P, D;
  try {
    P = window;                       /* running inside the Streamlit page */
    if (!P.document.querySelector('[data-testid="stApp"], .stApp')) { P = window.parent; }   /* running in the helper frame */
    D = P.document;
  } catch (e) { return; }
  /* a newer copy of this script replaces an older one cleanly (no double handlers) */
  if (P.__jvCleanup) { try { P.__jvCleanup(); } catch (e) {} }

  var KEY = 'jv_btn_pos', M = 6, THRESH = 4;
  var offs = [], rz = null, raf = 0, obs = null;
  function on(t, ev, fn, opt) { t.addEventListener(ev, fn, opt); offs.push(function () { t.removeEventListener(ev, fn, opt); }); }
  function noTrans(el, yes) {          /* the button has a CSS transition: it must be off while dragging */
    if (yes) { el.style.setProperty('transition', 'none', 'important'); } else { el.style.removeProperty('transition'); }
  }
  function setPos(el, x, y) { el._jvPos = [x, y]; el.style.translate = x + 'px ' + y + 'px'; }

  /* ---------- finders ---------- */
  function launcherOf(el) {
    var b = el && el.closest ? el.closest('button') : null;
    if (!b) { return null; }
    var c = b.closest('[data-testid="stElementContainer"], .element-container');
    var pr = c && c.previousElementSibling;
    return (pr && pr.querySelector('.jarvis-launcher-wrap')) ? b : null;
  }
  function findLauncher() {
    var w = D.querySelector('.jarvis-launcher-wrap');
    var c = w && w.closest('[data-testid="stElementContainer"], .element-container');
    var n = c && c.nextElementSibling;
    return n ? n.querySelector('button') : null;
  }
  /* The JARVIS window: found through its title text, so it works whatever markup
     this Streamlit version uses for dialogs. Returns {card, title} or null. */
  function findJarvis() {
    if (!D.querySelector('[data-testid="stDialog"], [role="dialog"]')) { return null; }   /* no window open: nothing to find (keeps the page fast) */
    var hs = D.querySelectorAll('h1, h2, h3, [data-testid="stDialogTitle"]'), title = null, i;
    for (i = 0; i < hs.length; i++) {
      if (/JARVIS/i.test(hs[i].textContent || '') && !hs[i].closest('button') && hs[i].getBoundingClientRect().width > 0
          && /Agricultural|Assistant/i.test(hs[i].textContent || '')) { title = hs[i]; break; }
    }
    if (!title) {                      /* any element carrying the window title text */
      try {
        var xr = D.evaluate("//*[not(self::script) and not(self::style) and not(self::button) and contains(text(),'Agricultural AI Assistant')]",
                            D, null, 9, null).singleNodeValue;
        if (xr && !xr.closest('button') && xr.getBoundingClientRect().width > 0) { title = xr; }
      } catch (e) {}
    }
    if (!title) { return null; }
    /* start at the inner dialog element, then climb to the OUTER box (the visible window):
       stop when the parent is the full-screen overlay / modal root */
    var W = P.innerWidth, H = P.innerHeight, el = title.closest('[role="dialog"]') || title, steps = 0;
    while (el.parentElement && el.parentElement !== D.body && el.parentElement !== D.documentElement && steps++ < 8) {
      var par = el.parentElement, pr = par.getBoundingClientRect();
      if (pr.width >= W * 0.95 && pr.height >= H * 0.9) { break; }
      if (par.matches && par.matches('[data-testid="stDialog"], [data-baseweb="modal"]')) { break; }
      el = par;
    }
    return { card: el, title: title };
  }
  function headerCard(t, x, y) {       /* the JARVIS window, if the press landed on its title bar */
    if (!t || !t.closest) { return null; }
    var f = findJarvis();
    if (!f || !f.card.contains(t)) { return null; }
    if (t.closest('button, input, textarea, select, [role="button"], [role="slider"], [contenteditable], #jv-rz, .jv-rze, .jv-rzs')) { return null; }
    var r = f.card.getBoundingClientRect();
    return (f.title.contains(t) || (y - r.top) <= 72) ? f.card : null;
  }

  /* ---------- keep the floating button on screen ---------- */
  function clampLauncher(b) {
    var r = b.getBoundingClientRect(), W = P.innerWidth, H = P.innerHeight, p = b._jvPos || [0, 0];
    var dx = r.left < M ? M - r.left : (r.right > W - M ? (W - M) - r.right : 0);
    var dy = r.top < M ? M - r.top : (r.bottom > H - M ? (H - M) - r.bottom : 0);
    if (dx || dy) { setPos(b, p[0] + dx, p[1] + dy); }
  }
  function save(b) { try { P.sessionStorage.setItem(KEY, JSON.stringify(b._jvPos)); } catch (e) {} }

  /* ---------- free dragging (button + window) ---------- */
  function startDrag(e, el, kind) {
    if (e.button !== undefined && e.button !== 0) { return; }
    var sx = e.clientX, sy = e.clientY, moved = false;
    var r0 = el.getBoundingClientRect(), base = el._jvPos || [0, 0];
    var W = P.innerWidth, H = P.innerHeight, minX, maxX, minY, maxY;
    if (kind === 'btn') { minX = M - r0.left; maxX = (W - M) - r0.right; minY = M - r0.top; maxY = (H - M) - r0.bottom; }
    else { minX = 90 - r0.right; maxX = (W - 90) - r0.left; minY = -r0.top; maxY = (H - 56) - r0.top; }
    var pend = null, ticking = false;
    function apply() {
      ticking = false;
      if (!pend) { return; }
      var dx = Math.max(minX, Math.min(maxX, pend[0])), dy = Math.max(minY, Math.min(maxY, pend[1]));
      setPos(el, base[0] + dx, base[1] + dy);
    }
    function move(ev) {
      var dx = ev.clientX - sx, dy = ev.clientY - sy;
      if (!moved) {
        if (Math.abs(dx) + Math.abs(dy) < THRESH) { return; }
        moved = true; noTrans(el, true); el.classList.add('jv-moving'); D.body.style.userSelect = 'none';
      }
      pend = [dx, dy];
      if (!ticking) { ticking = true; P.requestAnimationFrame(apply); }
      ev.preventDefault();
    }
    function up() {
      P.removeEventListener('pointermove', move, true);
      P.removeEventListener('pointerup', up, true);
      P.removeEventListener('pointercancel', up, true);
      if (moved) {
        apply(); noTrans(el, false); el.classList.remove('jv-moving'); D.body.style.userSelect = '';
        if (kind === 'btn') { save(el); P.__jvSwallow = Date.now(); }   /* a drag must not count as a click */
      }
    }
    P.addEventListener('pointermove', move, { capture: true, passive: false });
    P.addEventListener('pointerup', up, true);
    P.addEventListener('pointercancel', up, true);
  }

  on(D, 'pointerdown', function (e) {
    var b = launcherOf(e.target);
    if (b) { startDrag(e, b, 'btn'); return; }
    var card = headerCard(e.target, e.clientX, e.clientY);
    if (card) { startDrag(e, card, 'dlg'); }
  }, true);
  on(D, 'dragstart', function (e) { if (launcherOf(e.target)) { e.preventDefault(); } }, true);
  on(D, 'touchstart', function (e) {   /* touch: grabbing the title bar must not scroll the page */
    var t = e.touches && e.touches[0];
    if (t && headerCard(e.target, t.clientX, t.clientY)) { e.preventDefault(); }
  }, { capture: true, passive: false });
  on(D, 'click', function (e) {
    if (P.__jvSwallow && Date.now() - P.__jvSwallow < 450 && launcherOf(e.target)) { e.stopImmediatePropagation(); e.preventDefault(); }
  }, true);

  /* ---------- resizing the JARVIS window (corner grip; mouse + touch) ---------- */
  var rzE = null, rzS = null;
  function removeHandle() {
    [rz, rzE, rzS].forEach(function (n) { if (n && n.parentNode) { n.parentNode.removeChild(n); } });
    rz = rzE = rzS = null;
  }
  function mk(cls, title, mode, card, html) {
    var el = D.createElement('div');
    el.className = cls; el.title = title; el._card = card;
    if (html) { el.innerHTML = html; }
    card.appendChild(el);              /* inside the window: it stays clickable while the dialog is open */
    el.addEventListener('pointerdown', function (ev) { startResize(ev, mode); });
    el.addEventListener('touchstart', function (ev) { ev.preventDefault(); }, { passive: false });
    return el;
  }
  function ensureHandle(card) {
    if (rz && rz._card === card && rz.isConnected) { return; }
    removeHandle();
    try { if (P.getComputedStyle(card).position === 'static') { card.style.position = 'relative'; } } catch (e) {}
    rz = mk('jv-rzc', 'Drag to resize the window', 'se', card,
            '<svg viewBox="0 0 16 16" width="16" height="16"><path d="M14 5L5 14M14 10L10 14" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" fill="none"/></svg>');
    rz.id = 'jv-rz';
    rzE = mk('jv-rze', 'Drag to change the width', 'e', card);
    rzS = mk('jv-rzs', 'Drag to change the height', 's', card);
  }
  /* The chat box inside the window has a fixed height: stretch / shrink it with the window */
  function fillChat(card) {
    try {
      var ms = card.querySelectorAll('[data-testid="stChatMessage"]'), inp = card.querySelector('[data-testid="stChatInput"]');
      if (!ms.length || !inp) { return; }
      var el = ms[ms.length - 1].parentElement, V = D.defaultView || P, scr = null;
      while (el && el !== card) {
        var oy = V.getComputedStyle(el).overflowY;
        if (oy === 'auto' || oy === 'scroll') { scr = el; break; }
        el = el.parentElement;
      }
      if (!scr) { return; }
      var base = scr.getBoundingClientRect().height;
      var d = (card.getBoundingClientRect().bottom - 28) - inp.getBoundingClientRect().bottom;
      var h = Math.max(120, base + d);
      scr.style.setProperty('max-height', 'none', 'important');
      scr.style.setProperty('height', h + 'px', 'important');
    } catch (e) {}
  }

  /* Which element really controls the window's width / height? Try the window box and its
     wrappers one by one: the first one whose change makes the window itself bigger wins. */
  function chainOf(card) {
    var arr = [card], el = card, W = P.innerWidth, H = P.innerHeight, i;
    for (i = 0; i < 5; i++) {
      var par = el.parentElement;
      if (!par || par === D.body || par === D.documentElement) { break; }
      var pr = par.getBoundingClientRect();
      if (pr.width >= W * 0.95 && pr.height >= H * 0.9) { break; }
      arr.push(par); el = par;
    }
    return arr;
  }
  function pickTarget(card, prop) {
    var dim = prop === 'width' ? 'width' : 'height', r0 = card.getBoundingClientRect(), chain = chainOf(card), i;
    for (i = 0; i < chain.length; i++) {
      var el = chain[i];
      var pv = el.style.getPropertyValue(prop), pp = el.style.getPropertyPriority(prop);
      var pm = el.style.getPropertyValue('max-' + prop), pmp = el.style.getPropertyPriority('max-' + prop);
      el.style.setProperty(prop, (r0[dim] + 60) + 'px', 'important');
      el.style.setProperty('max-' + prop, 'none', 'important');
      var grew = card.getBoundingClientRect()[dim] - r0[dim] > 25;
      if (pv) { el.style.setProperty(prop, pv, pp); } else { el.style.removeProperty(prop); }
      if (pm) { el.style.setProperty('max-' + prop, pm, pmp); } else { el.style.removeProperty('max-' + prop); }
      if (grew) { return el; }
    }
    try { console.log('JARVIS resize: no element changed the ' + prop + ' of the window', chain); } catch (e) {}
    return card;
  }
  function startResize(e, mode) {
    e.preventDefault(); e.stopPropagation();
    var card = rz._card, r0 = card.getBoundingClientRect(), sx = e.clientX, sy = e.clientY;
    var W = P.innerWidth, H = P.innerHeight;
    var minW = Math.min(320, W - 16), minH = 260;
    var gx = mode.indexOf('e') > -1, gy = mode.indexOf('s') > -1, warned = false;
    var tw = pickTarget(card, 'width'), th = pickTarget(card, 'height');
    card.setAttribute('data-jv-sized', '1');       /* inner dialog now follows the outer box size */
    [tw, th, card].forEach(function (el) { noTrans(el, true); });
    function move(ev) {
      var w = gx ? Math.max(minW, Math.min(W - 12, r0.width + (ev.clientX - sx))) : r0.width;
      var h = gy ? Math.max(minH, Math.min(H - 12, r0.height + (ev.clientY - sy))) : r0.height;
      if (gx) { tw.style.setProperty('max-width', 'none', 'important'); tw.style.setProperty('width', w + 'px', 'important'); }
      if (gy) { th.style.setProperty('max-height', 'none', 'important'); th.style.setProperty('height', h + 'px', 'important'); }
      card.style.setProperty('overflow', 'auto', 'important');
      var r = card.getBoundingClientRect(), p = card._jvPos || [0, 0];
      setPos(card, p[0] + (r0.left - r.left), p[1] + (r0.top - r.top));   /* keep the top-left corner where it was */
      if (gy) { fillChat(card); }
      if (!warned) {
        var rr = card.getBoundingClientRect();
        if ((gx && Math.abs(rr.width - w) > 10) || (gy && Math.abs(rr.height - h) > 10)) {
          warned = true;
          try { console.log('[JARVIS resize] the window did not follow', { wanted: [Math.round(w), Math.round(h)], got: [Math.round(rr.width), Math.round(rr.height)], widthEl: tw, heightEl: th, card: card }); } catch (e) {}
        }
      }
      ev.preventDefault();
    }
    function up() {
      P.removeEventListener('pointermove', move, true);
      P.removeEventListener('pointerup', up, true);
      P.removeEventListener('pointercancel', up, true);
      [tw, th, card].forEach(function (el) { noTrans(el, false); });
    }
    P.addEventListener('pointermove', move, { capture: true, passive: false });
    P.addEventListener('pointerup', up, true);
    P.addEventListener('pointercancel', up, true);
  }

  /* ---------- Streamlit re-creates elements on reruns ---------- */
  var saved = null;
  try { saved = JSON.parse(P.sessionStorage.getItem(KEY) || 'null'); } catch (e) {}
  var queued = false;
  function scan() {
    queued = false;
    var b = findLauncher();
    if (b && saved && !b._jvRestored) { b._jvRestored = true; setPos(b, saved[0], saved[1]); clampLauncher(b); }
    var f = findJarvis();
    if (f) {
      var old = D.querySelectorAll('[data-jv-card]');
      for (var k = 0; k < old.length; k++) { if (old[k] !== f.card) { old[k].removeAttribute('data-jv-card'); old[k].removeAttribute('data-jv-sized'); } }
      f.card.setAttribute('data-jv-card', '1');      /* CSS hooks for the window look */
      f.title.setAttribute('data-jv-title', '1');
      ensureHandle(f.card);
    } else { removeHandle(); }
  }
  obs = new MutationObserver(function () { if (!queued) { queued = true; P.setTimeout(scan, 150); } });
  obs.observe(D.body, { childList: true, subtree: true });
  on(P, 'resize', function () { var b = findLauncher(); if (b) { clampLauncher(b); save(b); } });
  on(P, 'orientationchange', function () { setTimeout(function () { var b = findLauncher(); if (b) { clampLauncher(b); save(b); } }, 350); });
  P.__jvCleanup = function () { offs.forEach(function (f) { f(); }); offs = []; if (obs) { obs.disconnect(); } removeHandle(); };
  scan();
  try { console.log('[JARVIS drag] ready', P === window ? '(page)' : '(frame)'); } catch (e) {}
  }

  /* keep the helper frame out of the page layout */
  try {
    var fe = window.frameElement, c = fe && fe.closest('[data-testid="stElementContainer"], .element-container');
    if (c) { c.style.position = 'absolute'; c.style.width = '1px'; c.style.height = '1px'; c.style.opacity = '0'; c.style.pointerEvents = 'none'; }
  } catch (e) {}
  /* When we are inside the helper iframe, run the code in the PAGE's own context, so it keeps working
     when Streamlit re-creates this little frame on a rerun. If the page refuses, run it here. */
  try {
    var PW = window.parent;
    if (PW && PW !== window && PW.document.querySelector('[data-testid="stApp"], .stApp')) {
      var sc = PW.document.createElement('script');
      sc.textContent = '(' + main.toString() + ')();';
      PW.document.head.appendChild(sc);
      sc.parentNode.removeChild(sc);
      if (PW.__jvCleanup) { return; }          /* the injected copy is running */
    }
  } catch (e) {}
  main();
})();
</script>"""


JARVIS_FLEX_CSS = """
/* JARVIS floating button + window: movable and resizable (mouse + touch) */
.element-container:has(.jarvis-launcher-wrap) + .element-container button,
[data-testid="stElementContainer"]:has(.jarvis-launcher-wrap) + [data-testid="stElementContainer"] button {
    cursor:grab !important;
    touch-action:none !important;
    user-select:none !important;
    -webkit-user-select:none !important;
    -webkit-touch-callout:none !important;
    will-change:translate;
}
.jv-moving, .jv-moving * { cursor:grabbing !important; }
/* the window's title bar is the handle */
[data-jv-title] { cursor:grab; user-select:none; -webkit-user-select:none; touch-action:none; }
/* once resized, the inner dialog fills the window and scrolls inside it */
[data-jv-sized] { overflow:hidden !important; }
[data-jv-sized] div[role="dialog"] {
    width:100% !important; max-width:100% !important; height:100% !important; max-height:100% !important;
    overflow:auto !important; box-sizing:border-box;
}
/* resize grips (added by the helper script, inside the window): corner + right edge + bottom edge */
#jv-rz {
    position:absolute; right:8px; bottom:8px; width:30px; height:30px; z-index:60;
    display:flex; align-items:center; justify-content:center;
    color:#B98220; background:rgba(255,255,255,.92);
    border:1px solid rgba(221,168,58,.7); border-radius:9px;
    box-shadow:0 4px 12px rgba(11,25,48,.25);
    cursor:nwse-resize; touch-action:none; user-select:none; -webkit-user-select:none;
}
#jv-rz:hover { background:#DDA83A; color:#0B1930; }
.jv-rze, .jv-rzs { position:absolute; z-index:60; touch-action:none; background:transparent; }
.jv-rze { top:34px; right:0; bottom:46px; width:10px; cursor:ew-resize; }
.jv-rzs { left:34px; right:46px; bottom:0; height:10px; cursor:ns-resize; }
.jv-rze:hover, .jv-rzs:hover { background:rgba(221,168,58,.35); }
"""


def enable_jarvis_drag():
    """Lets the user drag the floating JARVIS button and move / resize the JARVIS window."""
    st.markdown("<style>" + JARVIS_FLEX_CSS + "</style>", unsafe_allow_html=True)
    if hasattr(st, "iframe"):
        st.iframe(JARVIS_DRAG_HTML, height=1)
    elif components is not None:
        components.html(JARVIS_DRAG_HTML, height=0)


def scroll_to_map_section():
    """Scrolls the page down to the map (used by the VIEW IN MAP button)."""
    if hasattr(st, "iframe"):
        st.iframe(SCROLL_TO_MAP_HTML, height=1)
    elif components is not None:
        components.html(SCROLL_TO_MAP_HTML, height=0)


def show_maharashtra_map(map_html: str):
    """Display the map (same iframe approach as show_book)."""
    if hasattr(st, "iframe"):
        st.iframe(map_html, height=MAP_HEIGHT_PX)
    elif components is not None:
        components.html(map_html, height=MAP_HEIGHT_PX, scrolling=False)
    else:
        st.error("Please upgrade Streamlit:  pip install -U streamlit")


def page_three():
    if not st.session_state.logged_in:
        go(2)

    # Top navigation
    md(top_strip_html("<b>Pradhan Mantri Fasal Bima Yojana · Maharashtra</b>"))

    nav1, nav2, nav3, nav4, nav5 = st.columns(
        [1.3, 1.1, 1.05, 1.05, 0.8], vertical_alignment="center"
    )
    with nav1:
        st.markdown(
            f"""
            <div class="brand-left">
                {brand_logo_html()}
                <div>
                    <div class="brand-title">YES-TECH</div>
                    <div class="brand-sub">Crop Monitoring Dashboard</div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with nav2:
        # Statistical Analysis - opens page 5 (dedicated crop-pattern maps page)
        if st.button("Statistical Analysis", width="stretch", key="stat_analysis_nav_btn"):
            st.session_state["_p5_enter"] = True   # show the loading screen while page 5 is built
            go(5)
    with nav3:
        if st.button("Report Download", width="stretch"):
            st.session_state.selected_nav = "Report Download"
            st.session_state["_open_report_dialog"] = True   # pop-up opens straight away (one time)
    with nav4:
        # Ask JARVIS Assistant button in header
        _jarvis_nav_button()
    with nav5:
        # Logout - top right corner
        if st.button("⏻  Logout", width="stretch", key="logout_top"):
            logout()

    # Automatic image slider (full width). Images = SLIDER_IMAGES,
    # time per image = SLIDE_SECONDS (both in IMAGE / URL CONFIGURATION)
    md(slider_html())

    st.markdown("<div style='height:8px'></div>", unsafe_allow_html=True)

    st.markdown(
        """
        <div class="dash-hero">
            <div class="dash-title">Crop Monitoring Dashboard</div>
            <div class="dash-sub">
                Select a division, district, tehsil and circle to explore
                NDVI, NDWI, rainfall, MAI and VCI readings for the chosen
                season and year.
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # ---------------- LOCATION FILTERS ----------------
    # Division -> District -> Tehsil -> Circle (each list depends on the
    # previous choice), then Season and Year. The CLEAR button resets them all.

    st.markdown(
        """
        <div class="filter-card">
            <div class="filter-title">SELECT LOCATION · SEASON · YEAR</div>
        """,
        unsafe_allow_html=True,
    )

    # Locations come ONLY from the database now — no more hardcoded / dummy
    # sample list. If the database can't be opened, the dropdowns stay
    # empty and a clear warning is shown instead of silently showing fake
    # data.
    db_tree = load_location_tree_from_db()
    if not db_tree:
        load_location_tree_from_db.clear()   # try again on the next run
        st.error(
            "⚠️ The database could not be read — no locations to show. "
            "Make sure PostgreSQL is running and the .env settings are correct."
        )
    location_tree = db_tree
    location_divisions = list(location_tree.keys())

    f1, f2, f3, f4 = st.columns(4)

    with f1:
        division = st.selectbox(
            "Division",
            ["Select division"] + location_divisions,
            key="division_select",
        )

    districts = []
    if division != "Select division":
        districts = list(location_tree[division].keys())

    with f2:
        district = st.selectbox(
            "District",
            ["Select district"] + districts,
            key="district_select",
        )

    tehsils = []
    if district != "Select district":
        tehsils = list(location_tree[division][district].keys())

    with f3:
        tehsil = st.selectbox(
            "Tehsil",
            ["Select tehsil"] + tehsils,
            key="tehsil_select",
        )

    circles = []
    if tehsil != "Select tehsil":
        circles = location_tree[division][district][tehsil]

    with f4:
        circle = st.selectbox(
            "Circle",
            ["Select circle"] + circles,
            key="circle_select",
        )

    f5, f6, f7, f8, f9, f9b, f10 = st.columns([1.3, 1.0, 1.4, 1.1, .95, 1.0, .7])

    with f5:
        season = st.radio(
            "Season",
            [ALL_SEASONS, "Kharif", "Rabi"],
            horizontal=True,
            key="season_radio",
        )

    # The Year list follows the season:
    #   Kharif and Rabi -> 2019-20 ... 2025-26 (same pattern)
    # When the season changes and the old year is not in the new list,
    # the latest year of the new list is selected automatically.
    year_options = [ALL_YEARS] + years_for_season(season)
    if st.session_state.get("year_select") not in year_options:
        st.session_state.year_select = ALL_YEARS

    with f6:
        year = st.selectbox("Year", year_options, key="year_select")

    # Crop name list also follows the season (first crop is the default)
    crop_options = [ALL_CROPS] + (
        KHARIF_CROPS + RABI_CROPS if season == ALL_SEASONS else crops_for_season(season)
    )
    if st.session_state.get("crop_select") not in crop_options:
        st.session_state.crop_select = ALL_CROPS

    with f7:
        crop = st.selectbox("Crop name", crop_options, key="crop_select")

    # ADDED: keep what the user really chose (may be "All ...") and give the
    # rest of the page (existing book pages / report) the concrete values it
    # always used.
    season_sel, year_sel, crop_sel = season, year, crop
    season, year, crop = _effective_filters(season_sel, year_sel, crop_sel)

    # Clean versions of the location fields: a placeholder ("Select
    # district" etc.) becomes None, which means "all of them" for the crop
    # area roll-up below (Division-only, Division+District, Division+
    # District+Tehsil, or the full Division+District+Tehsil+Circle).
    division_v = _clean_select(division, "Select division")
    district_v = _clean_select(district, "Select district")
    tehsil_v = _clean_select(tehsil, "Select tehsil")
    circle_v = _clean_select(circle, "Select circle")

    # The book can now be viewed as soon as a Division is chosen — District,
    # Tehsil and Circle are optional refinements. Whatever is left
    # unselected is rolled up (summed) in the crop-area field of the book:
    # Division only -> whole division, + District -> whole district,
    # + Tehsil -> whole tehsil, all four -> that single circle.
    all_selected = division_v is not None

    # If any field changes after the book was opened, the book closes again
    # and VIEW BOOK has to be pressed for the new selection.
    selection_key = (division, district, tehsil, circle, season_sel, year_sel, crop_sel)
    if st.session_state.get("book_sig") != selection_key:
        st.session_state.book_sig = selection_key
        st.session_state.book_open = False
    book_visible = all_selected and st.session_state.get("book_open", False)

    if book_visible:
        status_text = "Book is open — press Clear to choose again"
    elif all_selected:
        status_text = "Press View Book to open the book"
    else:
        status_text = "Select at least a Division, then press View Book"

    with f8:
        st.markdown(
            f"""
            <div style="padding-top:28px;color:{COLORS["muted"]};font-size:.75rem;">
                <b>Selection status</b><br>
                {status_text}
            </div>
            """,
            unsafe_allow_html=True,
        )

    with f9:
        # VIEW BOOK: opens the record book for the selected fields
        st.button(
            "📖 View Book",
            width="stretch",
            key="view_book_btn",
            disabled=(not all_selected) or book_visible,
            on_click=open_book,
        )

    with f9b:
        # VIEW IN MAP: jumps straight to the map (no scrolling) and shows the
        # selected Division / District / Tehsil / Circle there.
        st.button(
            "🗺 View in Map",
            width="stretch",
            key="view_in_map_btn",
            disabled=not all_selected,
            on_click=view_in_map,
        )

    with f10:
        # CLEAR: empties every field, closes the book and gets it ready
        # for the next selection.
        st.button(
            "CLEAR",
            width="stretch",
            key="clear_btn",
            on_click=clear_filters,
        )

    st.markdown("</div>", unsafe_allow_html=True)

    # ---------------- BOOK ----------------
    # Real 3D book. Stays closed until a Division is selected AND the
    # VIEW BOOK button is clicked; then the cover swings open and the pages
    # can be turned. Crop area (hectare + acre) is rolled up from
    # the database to whichever level (division/district/tehsil/circle) is
    # actually selected.

    st.write("")
    if book_visible:
        # If a full circle is selected but the database has no row at all for
        # this exact Division/District/Tehsil/Circle/Year/Season, don't show
        # any simulated numbers — just a clear "data not present" message.
        # what the user really chose (the "All ..." options stay "All ...")
        season_lbl = "Kharif & Rabi" if season_sel == ALL_SEASONS else season
        year_lbl = "All Years" if year_sel == ALL_YEARS else year
        crop_lbl = "All Crops" if crop_sel == ALL_CROPS else crop
        _any_all = ALL_SEASONS == season_sel or ALL_YEARS == year_sel
        if circle_v and _any_all:
            # a circle only needs a record in ONE of the selected seasons / years
            circle_record = (
                "found" if _any_circle_record(division_v, district_v, tehsil_v, circle_v,
                                              season_sel, year_sel, year) else None
            )
        elif circle_v:
            circle_record = get_crop_record(division_v, district_v, tehsil_v, circle_v, year, season)
        else:
            circle_record = "n/a"  # not a full circle selection, so this check doesn't apply
        no_circle_data = circle_v is not None and circle_record is None

        if no_circle_data:
            extra_hint = ""
            try:
                yr_val = int(str(year).split("-")[0])
                if yr_val < 2024:
                    extra_hint = " (Historical 2019–2023 records are available at the Tahsil level — set Circle to 'Select circle' to view Tahsil totals)."
            except Exception:
                pass
            st.warning(
                f"⚠️ No circle-level record found in the database for **{circle_v}** "
                f"({season_lbl} {year_lbl}).{extra_hint} Showing the record book without this circle's "
                "figures — try a different circle, year or season."
            )
            show_book(
                build_book_html(
                    None, division_v, district_v, tehsil_v, circle_v, season_lbl, year_lbl, crop_lbl,
                    no_data=True,
                )
            )
        else:
            values = make_demo_values(year, season, circle_v, crop, division_v, district_v, tehsil_v)
            values["season_label"] = season_lbl
            values["year_label"] = year_lbl
            values["crop_label"] = crop_lbl
            if crop_sel == ALL_CROPS or _any_all:
                # something is left on "All": sum over every selected season / year / crop
                area_ha, area_level = _selection_area(
                    division_v, district_v, tehsil_v, circle_v,
                    season_sel, year_sel, crop_sel, year,
                )
                values["area_sum_note"] = " Summed over all selected seasons, years and crops."
            else:
                area_ha, area_level = get_crop_area(
                    division_v, district_v, tehsil_v, circle_v, year, season, crop
                )
            values["crop_area_ha"] = area_ha
            values["crop_area_acre"] = (
                round(area_ha * HECTARE_TO_ACRE, 2) if area_ha is not None else None
            )
            values["crop_area_level"] = area_level
            # Key indicators / trends / monthly record / summary pages read the
            # ndvi table for the same selected location (None -> "no data" pages)
            values["ndvi_real"] = get_ndvi_book_data(
                division_v, district_v, tehsil_v, circle_v, season_sel, year_sel
            )
            # ADDED: Division (or Division + District) selected without a
            # Tehsil -> one book page per district (or per tehsil) with the
            # crop sums for whatever Season / Year / Crop was chosen.
            if circle_v is None:
                with st.spinner("Collecting crop totals..."):
                    values["entity_breakdown"] = compute_entity_breakdown(
                        location_tree, division_v, district_v,
                        season_sel, year_sel, crop_sel, tehsil=tehsil_v,
                    )
            if values.get("crop_value") is None and area_ha is not None:
                values["crop_value"] = area_ha
                values["data_source"] = "database"
            show_book(
                build_book_html(
                    values, division_v, district_v, tehsil_v, circle_v, season, year, crop
                )
            )
    else:
        show_book(build_book_html(None, "", "", "", "", season, year, ready=all_selected))

    # ---------------- NAV CONTENT ----------------

    st.write("")
    selected = st.session_state.selected_nav

    if selected == "Data Overview":
        pass   # (the "Data Overview" box was removed)

    else:
        # The format choice + download button live in a pop-up (dialog): clicking
        # inside it only re-runs the dialog, NOT the whole page, so the live crop
        # map further down is never reloaded / blanked by a report download.
        @st.dialog("📥 Download report", width="small")
        def _report_dialog():
            report_format = st.radio(
                "Report format",
                ["PDF", "CSV", "Excel-ready table"],
                horizontal=True,
            )

            if all_selected:
                # Division is enough to prepare a report — District, Tehsil and
                # Circle are optional refinements, same rule as View Book.
                # Whatever is left unselected is rolled up (summed) from
                # the database, exactly like the record book does.
                location_label = circle_v or tehsil_v or district_v or division_v
                district_label = district_v or "All districts"
                tehsil_label = tehsil_v or "All tehsils"
                circle_label = circle_v or "All circles"
                # "RECORD DETAILS" (and the CSV) should show "All ..." for
                # whichever of Season / Year / Crop was left on its "All"
                # option, instead of the single concrete value the figures
                # below are actually computed from.
                season_label = "Kharif & Rabi" if season_sel == ALL_SEASONS else season
                year_label = "All Years" if year_sel == ALL_YEARS else year
                crop_label = "All Crops" if crop_sel == ALL_CROPS else crop

                v = make_demo_values(year, season, circle_v, crop, division_v, district_v, tehsil_v)
                # Reports use the same ndvi-table readings as the record book
                nd = get_ndvi_book_data(division_v, district_v, tehsil_v, circle_v, season_sel, year_sel)
                series = ["ndvi_series", "ndwi_series", "rainfall_series", "mai_series"]
                if (nd is None or len(nd["months"]) < 2 or nd["vci"] is None
                        or any(x is None for k in series for x in nd[k])):
                    st.warning("NDVI data for this selection is incomplete, so the report cannot be made.")
                    return
                v["months"] = nd["months"]
                for k, d in zip(series, [3, 3, 0, 1]):
                    v[k] = [round(x, d) if d else int(round(x)) for x in nd[k]]
                for k, d in [("ndvi", 3), ("ndwi", 3), ("rain", 0), ("mai", 1), ("vci", 1)]:
                    v[k] = round(nd[k], d) if d else int(round(nd[k]))
                v["rain_label"] = nd["rain_label"]
                area_ha, _area_level = get_crop_area(
                    division_v, district_v, tehsil_v, circle_v, year, season, crop
                )
                if area_ha is not None:
                    v["crop_value"] = area_ha
                    v["data_source"] = "database"
                # Crop area (ha / acre) for the whole selection - same figure as the book's Record Details page
                try:
                    if crop_sel == ALL_CROPS or season_sel == ALL_SEASONS or year_sel == ALL_YEARS:
                        _ra, _rl = _selection_area(
                            division_v, district_v, tehsil_v, circle_v,
                            season_sel, year_sel, crop_sel, year,
                        )
                    else:
                        _ra, _rl = area_ha, _area_level
                    v["crop_area_ha"] = _ra
                    v["crop_area_acre"] = round(_ra * HECTARE_TO_ACRE, 2) if _ra is not None else None
                    v["crop_area_level"] = _rl
                except Exception:
                    pass
                # Division (or Division + District) without a Tehsil -> also
                # roll up the district-wise (or tehsil-wise) crop totals, same
                # data the 3D record book's "Overview" pages show, so the PDF
                # report carries it too instead of just the single KPI sample.
                if circle_v is None:
                    with st.spinner("Collecting crop totals for the report..."):
                        v["entity_breakdown"] = compute_entity_breakdown(
                            location_tree, division_v, district_v,
                            season_sel, year_sel, crop_sel, tehsil=tehsil_v,
                        )
                report_df = pd.DataFrame(
                    {
                        "Division": [division_v] * len(v["months"]),
                        "District": [district_label] * len(v["months"]),
                        "Tehsil": [tehsil_label] * len(v["months"]),
                        "Circle": [circle_label] * len(v["months"]),
                        "Season": [season_label] * len(v["months"]),
                        "Crop_Name": [crop_label] * len(v["months"]),
                        "Year": [year_label] * len(v["months"]),
                        "Month": v["months"],
                        "NDVI": v["ndvi_series"],
                        "NDWI": v["ndwi_series"],
                        "Rainfall_mm": v["rainfall_series"],
                        "MAI_percent": v["mai_series"],
                        "Crop_Area_ha": [v.get("crop_area_ha")] * len(v["months"]),
                        "Data_Source": [v.get("data_source")] * len(v["months"]),
                    }
                )
                if report_format == "PDF":
                    with st.spinner("Preparing the PDF report..."):
                        reportlab_ok = _ensure_reportlab()
                    if not reportlab_ok:
                        st.error(
                            "PDF export needs the 'reportlab' package and it could not be "
                            "installed automatically. Run this command in a terminal, then "
                            "restart the app:"
                        )
                        st.code(f'"{sys.executable}" -m pip install reportlab', language="bash")
                    else:
                        try:
                            pdf_bytes = build_report_pdf(
                                v, division_v, district_label, tehsil_label, circle_label,
                                season_label, year_label, crop_label,
                                location_title=location_label,
                                sample_season=season, sample_year=year, sample_crop=crop,
                            )
                        except Exception as exc:  # show the real reason instead of failing silently
                            st.error(f"PDF could not be created: {exc}")
                        else:
                            pdf_name = re.sub(
                                r"[^A-Za-z0-9_-]+", "_",
                                f"YES_TECH_{location_label}_{season}_{crop}_{year}",
                            ).strip("_")
                            st.download_button(
                                "Download report (PDF)",
                                data=pdf_bytes,
                                file_name=f"{pdf_name}.pdf",
                                mime="application/pdf",
                                width="stretch",
                                on_click="ignore",
                            )
                else:
                    csv_bytes = report_df.to_csv(index=False).encode("utf-8")
                    st.download_button(
                        "Download selected record",
                        data=csv_bytes,
                        file_name=re.sub(
                            r"[^A-Za-z0-9_-]+", "_",
                            f"YES_TECH_{location_label}_{season}_{year}",
                        ).strip("_") + ".csv",
                        mime="text/csv",
                        width="stretch",
                        on_click="ignore",
                    )
            else:
                st.info("Select at least a division first to prepare a report.")

        # "Report Download" in the top menu -> the pop-up opens directly (no card / button on the page)
        if st.session_state.pop("_open_report_dialog", False):
            _report_dialog()

    # ---------------- MAHARASHTRA LIVE CROP MAP (added) ----------------
    # Real map at the bottom of the page. Division selected -> all its
    # districts with their all-crop / all-year / both-season sums from
    # the database; click a district for only that district. Searching a
    # place (map bar or the box below) zooms there and shows its sums.
    st.write("")
    st.markdown(
        """
        <div class="section-card" style="padding:14px 24px;height:auto;border-radius:16px;">
            <div class="section-label" style="font-size:.68rem;">MAHARASHTRA MAP</div>
            <div class="section-title" style="font-size:1.25rem;margin:3px 0 4px;">Live crop map</div>
            <div class="muted" style="font-size:.8rem;line-height:1.35;">
                Select a division above to see all its districts with the crop totals
                for the Season / Year / Crop chosen above (All = every crop, all years
                and both seasons, data from the database),
                or search any division / district / tehsil / circle to zoom there
                with its crop sums. Click a district on the map to see only that
                district. Zoom down to village level or switch to satellite.
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    # (the "type to search" box above the map was removed)
    tiff_layer = kharif_tiff_map_layer()   # Kharif crop TIFF upload (thematic layer)
    _loc_sig = _loc_signature(location_tree)
    with st.spinner("Collecting crop totals for the map (first time only)..."):
        map_data = _map_crop_data_cached(
            location_tree, _loc_sig, division_v, district_v, tehsil_v, circle_v,
            season_sel, year_sel, crop_sel,
        )
    # ADDED: data of the district / tehsil hover cards
    district_cards = {"cards": _map_district_cards(location_tree),
                      "base_label": f"{YEARS[0]} to {YEARS[4]}", "years": YEARS[5:7]}
    map_data["from_book"] = st.session_state.get("map_from_book", 0)
    _tiff_key = ""
    if tiff_layer:
        map_data["tiff"] = tiff_layer
        import hashlib
        _tiff_key = hashlib.md5(
            (str(tiff_layer.get("image") or "") + json.dumps(
                {k: v for k, v in tiff_layer.items() if k != "image"}, sort_keys=True, default=str
            )).encode("utf-8", "ignore")
        ).hexdigest()
    show_crop_map(_map_html_cached(
        (_loc_sig, division_v, district_v, tehsil_v, circle_v, season_sel, year_sel, crop_sel,
         map_data["from_book"], hash(MAHARASHTRA_MAP_TEMPLATE)), _tiff_key, map_data,
    ), location_tree, district_cards)
    if st.session_state.pop("scroll_to_map", False):
        scroll_to_map_section()

    # Floating JARVIS Trigger Button (bottom-right)
    _jarvis_floating_launcher()
    enable_jarvis_drag()    # drag the button / move + resize the JARVIS window

    # Bottom strip (footer) of the dashboard: equal rounded corners on BOTH
    # sides and equal left/right margin, so it no longer looks curved on one
    # side and cut-off / flat on the other.
    st.markdown(
        """
        <style>
        .footer.fullbleed {
            margin-left:0 !important;
            margin-right:0 !important;
            margin-top:30px !important;
            margin-bottom:18px !important;
            border:1px solid var(--yt-line) !important;
            border-radius:22px !important;
            box-shadow:0 8px 24px rgba(11,25,48,.07);
            overflow:hidden;
            box-sizing:border-box;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )
    footer()


# ============================================================
# PAGE 5 — STATISTICAL ANALYSIS
# ------------------------------------------------------------
# The whole page (crop-pattern graphs, PDF report, NDVI Analysis) now
# lives in statistical_analysis.py, in the same folder as this file.
# bind() hands it the helpers that stay here (logo, footer, go, ...).
# ============================================================
import statistical_analysis


def page_five():
    statistical_analysis.bind(globals())
    statistical_analysis.page_five()



# ============================================================
# APP ROUTER
# ============================================================

if st.session_state.page == 1:
    page_one()
elif st.session_state.page == 2:
    page_two()
elif st.session_state.page == 5:
    page_five()
else:
    page_three()
