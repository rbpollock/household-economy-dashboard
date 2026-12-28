#!/usr/bin/env python3
"""Live household-economy server.

Serves the illustrated story landing at /, the World Localization Day intro at
/intro, the live dashboard at /dashboard, the model pages, and a JSON API at
/api/data. Data is pulled from the BLS public API (CPI) and FRED CSV endpoints
(average prices, energy, macro), cached on disk, and recomputed on demand. No
API keys required.
"""
import csv
import io
import json
import os
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

BASE = os.path.dirname(os.path.abspath(__file__))
IS_VERCEL = bool(os.environ.get("VERCEL"))
CACHE_DIR = "/tmp" if IS_VERCEL else BASE
CACHE_PATH = os.path.join(CACHE_DIR, "cache.json")
BLS_CACHE_PATH = os.path.join(CACHE_DIR, "bls_cache.json")
FALLBACK_PATH = os.path.join(BASE, "fallback_raw.json")
INDEX_PATH = os.path.join(BASE, "index.html")
INTRO_PATH = os.path.join(BASE, "intro.html")
DASHBOARD_PATH = os.path.join(BASE, "dashboard.html")
PORT = int(os.environ.get("PORT", "8770"))
TTL_SECONDS = 3600
BLS_TTL_SECONDS = 6 * 3600
FETCH_LOCK = threading.Lock()
MEMORY = {"payload": None, "fetched_epoch": 0.0, "errors": []}

# ---------------------------------------------------------------- definitions
BLS_SERIES = [
    ("all", "CUUR0000SA0", "All items"),
    ("core", "CUUR0000SA0L1E", "Core (ex food & energy)"),
    ("food_home", "CUUR0000SAF11", "Food at home"),
    ("energy", "CUUR0000SA0E", "Energy"),
    ("shelter", "CUUR0000SAH1", "Shelter"),
    ("private_transport", "CUUR0000SAT1", "Private transportation"),
    ("intracity", "CUUR0000SETG03", "Intracity transportation (taxi, rideshare, mass transit)"),
    ("gasoline", "CUUR0000SETB01", "Gasoline, all types"),
    ("electricity", "CUUR0000SEHF01", "Electricity"),
    ("utility_gas", "CUUR0000SEHF02", "Utility (piped) gas"),
]

PRICE_SERIES = [
    ("APU0000708111", "Eggs (dozen)", "dozen", 2),
    ("APU0000709112", "Milk, whole (gal)", "gal", 2),
    ("APU0000702111", "Bread, white (lb)", "lb", 2),
    ("APU0000703112", "Ground beef (lb)", "lb", 2),
    ("APU0000706111", "Chicken, whole (lb)", "lb", 2),
    ("APU0000FF1101", "Chicken breast (lb)", "lb", 2),
    ("APU0000704111", "Bacon (lb)", "lb", 2),
    ("APU0000710212", "Cheddar cheese (lb)", "lb", 2),
    ("APU0000717311", "Coffee, ground roast (lb)", "lb", 2),
    ("APU0000711211", "Bananas (lb)", "lb", 2),
    ("APU0000712311", "Tomatoes (lb)", "lb", 2),
    ("APU0000701111", "Flour, all-purpose (lb)", "lb", 2),
    ("APU0000715211", "Sugar, white (lb)", "lb", 2),
    ("APU000074714", "Gasoline, regular (gal)", "gal", 2),
    ("APU000072610", "Electricity (kWh)", "kWh", 3),
    ("APU000072620", "Utility gas (therm)", "therm", 2),
]

MACRO_SERIES = {
    "gas_weekly": "GASREGW",
    "wti": "DCOILWTICO",
    "unrate": "UNRATE",
    "psavert": "PSAVERT",
    "ahe": "CES0500000003",
    "revolsl": "REVOLSL",
    "card_delinq": "DRCCLACBS",
    "pcepi": "PCEPI",
    "pcepilfe": "PCEPILFE",
    "sentiment": "UMCSENT",
    "payems": "PAYEMS",
    "gdp": "A191RL1Q225SBEA",
}

ALL_FRED = sorted({s[0] for s in PRICE_SERIES} | set(MACRO_SERIES.values()))

STATIC = {
    "stress_rows": [
        {"name": "401(k) hardship withdrawals", "sub": "Share of eligible participants taking one",
         "latest": "6.0% (2025) — record", "baseline": "2.0% (2019)", "signal": "red",
         "note": "Median withdrawal $1,900. 36% to avoid foreclosure or eviction; 31% for medical bills; 46% took more than one. Under-$100k earners 3.5× as likely.",
         "source": "Vanguard, How America Saves 2026", "status": "Vanguard 2025"},
        {"name": "Buy-now-pay-later for groceries", "sub": "Share of BNPL users who have used it for food",
         "latest": "29% (2026)", "baseline": "Less than half two years earlier", "signal": "red",
         "note": "More than doubled in two years. 1 in 3 grocery-BNPL users missed a payment (Urban Institute); 63% of BNPL borrowers carry multiple loans (CFPB).",
         "source": "LendingTree survey, n≈2,000", "status": "LendingTree 2026"},
        {"name": "Food bank demand", "sub": "Pounds distributed / pantry visits",
         "latest": "LA: 116M lbs, 93M meals (Jan–Sep 2026)", "baseline": "Above near-record 2025; some pantries exceed pandemic", "signal": "red",
         "note": "NYC pantry visits +85% vs pre-pandemic; Atlanta's food bank serves 70% more people than five years ago; first-time NYC pantry users up ~56% Aug–Oct.",
         "source": "CNBC / City Harvest / LA Regional Food Bank", "status": "Nov 2026"},
        {"name": "Families missing meals", "sub": "Share reporting missed meals for lack of food",
         "latest": "10% (Feb 2026)", "baseline": "4% (summer 2020)", "signal": "red",
         "note": "16% relied on food donations; among households under $50k, nearly 20% skipped meals or went without.",
         "source": "NY Fed Survey of Consumer Expectations", "status": "NY Fed Feb 2026"},
        {"name": "Food-insecure households", "sub": "Annual USDA measure",
         "latest": "13.7% — 18.3M households (2024)", "baseline": "10.5% (2019)", "signal": "red",
         "note": "Up 3.2 points in five years; the highest annual rate since 2014.",
         "source": "USDA Economic Research Service", "status": "USDA 2024"},
        {"name": "Credit card debt", "sub": "Total balances and average per consumer",
         "latest": "$1.29T (Q3 2026) — record; $6,678 avg", "baseline": "$930B (late 2019)", "signal": "amber",
         "note": "Average new-card APR ~24%. Aggregate delinquency 5.0% of debt, up 0.3 pt q/q; bank card delinquency 2.8%, down 0.1 pt.",
         "source": "NY Fed / TransUnion / LendingTree", "status": "NY Fed Q3 2026"},
        {"name": "Auto repossessions", "sub": "Vehicles repossessed, national",
         "latest": "~3.08M modeled for 2026; 1.73M in 2024", "baseline": "1.73M (2024); 2009 peak ~3.2M", "signal": "amber",
         "note": "Already the highest since 2009 before 2026; the 90+ day auto delinquency share hit a record in spring 2026. 2026 figure is a model, not a count.",
         "source": "CURepossession / Cox Automotive", "status": "2026 model"},
        {"name": "Dining out weekly", "sub": "Share eating at a restaurant at least once a week",
         "latest": "39% (Jul 2026) — record low", "baseline": "53% (2019)", "signal": "amber",
         "note": "20% now dine out only a few times a year or less — double 2019. In-person grocery shopping 74%, also a record low.",
         "source": "Gallup", "status": "Gallup Jul 2026"},
        {"name": "Real wages", "sub": "Average hourly pay after inflation",
         "latest": "−0.7% (12 months to Nov 2026)", "baseline": "+1.4% (2019)", "signal": "amber",
         "note": "Pay rose 3.0% to $38.10 an hour; prices rose 3.7%.",
         "source": "BLS / FRED", "status": "LIVE", "live_key": "real_wage"},
        {"name": "Personal saving rate", "sub": "Savings as share of after-tax income",
         "latest": "4.2% (Nov 2026)", "baseline": "7.3% (2019 avg); 4.9% a year ago", "signal": "amber",
         "note": "Households save ~$7,600 a year, ~$1,200 less than at last year's rate; only 47% have $1,000 on hand for an emergency.",
         "source": "BEA / Fortune / Bankrate", "status": "LIVE", "live_key": "saving_rate"},
        {"name": "Young adults living at home", "sub": "Share of adults under 30 living with a parent",
         "latest": "49% (2025)", "baseline": "37% (2019)", "signal": "amber",
         "note": "Up 12 points since 2019; 47% of 18–29-year-olds received help from outside the household to pay an expense.",
         "source": "Fed SHED 2025", "status": "SHED 2025"},
        {"name": "The “egg index”", "sub": "Average price, grade A large, per dozen",
         "latest": "$2.30 (Nov 2026)", "baseline": "$2.86 a year ago; $6.23 record (Mar 2025)", "signal": "calm",
         "note": "−19.5% y/y and 63% below the record. But over five years: coffee +93.7%, ground beef +43.4%, electricity +36.6%.",
         "source": "BLS average price / FRED", "status": "LIVE", "live_key": "egg_index"},
    ],
    "gridwise": {
        "quarter": "Q3 2026",
        "period": "Q3 2026 vs Q3 2025",
        "source": "Gridwise Rideshare and Delivery Report",
        "url": "https://gridwise.io/analytics/q3-2026-rideshare-delivery-report",
        "items": [
            {"label": "Uber average fare", "value": "$24.30", "change": "+8.4%", "dir": "up"},
            {"label": "Lyft average fare", "value": "$19.76", "change": "+6.2%", "dir": "up"},
            {"label": "Uber platform fee", "value": "$5.45", "change": "+20.0%", "dir": "up"},
            {"label": "Lyft platform fee", "value": "$3.30", "change": "+35.2%", "dir": "up"},
            {"label": "Driver gross pay", "value": "$24.09/hr", "change": "+8.3%", "dir": "up"},
            {"label": "Trips per working hour", "value": "1.67", "change": "tied record low", "dir": "flat"},
        ],
    },
    "sources": [
        {"label": "BLS CPI public API (CPI-U, NSA; series CUUR0000SA0, SA0L1E, SAF11, SA0E, SAH1, SAT1, SETG03, SETB01, SEHF01, SEHF02)", "url": "https://www.bls.gov/cpi/"},
        {"label": "FRED average price series (APU0000708111, 0709112, 0702111, 0703112, 0706111, FF1101, 0704111, 0710212, 0717311, 0711211, 0712311, 0701111, 0715211, 074714, 072610, 072620)", "url": "https://fred.stlouisfed.org/release?rid=188"},
        {"label": "FRED macro series (UNRATE, PSAVERT, CES0500000003, REVOLSL, DRCCLACBS, PCEPI, PCEPILFE, UMCSENT, PAYEMS, A191RL1Q225SBEA, GASREGW, DCOILWTICO)", "url": "https://fred.stlouisfed.org/"},
        {"label": "Gridwise, Q3 2026 Rideshare and Delivery Report", "url": "https://gridwise.io/analytics/q3-2026-rideshare-delivery-report"},
        {"label": "Vanguard, How America Saves 2026 (via Cadence Financial Management)", "url": "https://www.financialcadence.com/insights-blog/2026/12/1/hardship-withdrawals-reach-a-record-high"},
        {"label": "NPR, “Struggling Americans turn to ‘buy now, pay later’ loans for groceries,” Dec 21, 2026", "url": "https://www.npr.org/2026/12/21/nx-s1-6085148/buy-now-pay-later-loans-groceries"},
        {"label": "NPR, “More people are going hungry now than at height of the pandemic,” May 27, 2026", "url": "https://www.npr.org/2026/05/27/nx-s1-5836441/food-insecurity-economy-new-york-fed"},
        {"label": "CNBC, “Some U.S. food banks see demand top pandemic levels,” Nov 24, 2026", "url": "https://www.cnbc.com/2026/11/24/us-food-banks-demand-snap.html"},
        {"label": "USDA ERS, Food Security in the U.S. — Key Statistics & Graphics", "url": "https://www.ers.usda.gov/topics/food-nutrition-assistance/food-security-in-the-us/key-statistics-graphics"},
        {"label": "Gallup, “More Ordering Groceries Online; Fewer Dining Out,” Oct 21, 2026", "url": "https://news.gallup.com/poll/716090/ordering-groceries-online-fewer-dining.aspx"},
        {"label": "Federal Reserve, Report on the Economic Well-Being of U.S. Households in 2025 (SHED), May 2026", "url": "https://www.federalreserve.gov/publications/2026-economic-well-being-of-us-households-in-2025-executive-summary.htm"},
        {"label": "Harris Poll for The Guardian, Oct 15, 2026", "url": "https://www.theguardian.com/business/2026/oct/15/voters-economy-cost-of-living-prices-poll"},
        {"label": "Yahoo Finance / The Auto Wire, “Repo Watch,” Oct 21, 2026 (Cox Automotive and CURepossession estimates)", "url": "https://finance.yahoo.com/economy/articles/repo-watch-good-credit-got-220000409.html"},
        {"label": "Federal Reserve Bank of New York, Household Debt and Credit Report, Q3 2026", "url": "https://www.newyorkfed.org/newsevents/news/research/2026/20261110"},
        {"label": "Costco Wholesale, FY2026 Form 10-K (U.S./Canada renewal rate 92.3%)", "url": "https://www.sec.gov/Archives/edgar/data/909832/000090983226000093/cost-20260830.htm"},
    ],
}


# ---------------------------------------------------------------- utilities
def curl(args, timeout=35):
    proc = subprocess.run(
        ["curl", "-sS", "--max-time", str(timeout)] + args,
        capture_output=True, text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError((proc.stderr or proc.stdout or "curl failed").strip()[:180])
    return proc.stdout


def fetch_fred(sid):
    txt = curl([f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}"])
    rows = list(csv.reader(io.StringIO(txt)))
    out = []
    for r in rows[1:]:
        if len(r) < 2:
            continue
        d, v = r[0].strip(), r[1].strip()
        if not d or v in ("", ".", "NA"):
            continue
        try:
            out.append([d, float(v)])
        except ValueError:
            continue
    if not out:
        raise RuntimeError("empty series")
    return out


def fetch_bls():
    payload = {
        "seriesid": [s[1] for s in BLS_SERIES],
        "startyear": "2019",
        "endyear": "2026",
    }
    txt = curl([
        "-X", "POST",
        "-H", "Content-Type: application/json",
        "--data-binary", json.dumps(payload),
        "https://api.bls.gov/publicAPI/v1/timeseries/data/",
    ], timeout=45)
    data = json.loads(txt)
    if data.get("status") != "REQUEST_SUCCEEDED":
        raise RuntimeError("BLS status " + str(data.get("status")))
    out = {}
    for s in data.get("Results", {}).get("series", []):
        rows = []
        for x in s.get("data", []):
            p = x.get("period", "")
            if not p.startswith("M") or p == "M13":
                continue
            try:
                v = float(x["value"])
            except (KeyError, TypeError, ValueError):
                continue
            rows.append([f"{x['year']}-{p[1:]}", v])
        rows.sort(key=lambda z: z[0])
        if rows:
            out[s["seriesID"]] = rows
    if not out:
        raise RuntimeError("BLS returned no series")
    return out


def fetch_raw():
    raw = {"bls": {}, "fred": {}, "errors": [], "fetched_at": datetime.now(timezone.utc).isoformat()}
    bls_cached = load_json(BLS_CACHE_PATH)
    if bls_cached and bls_cached.get("bls") and time.time() - bls_cached.get("epoch", 0) < BLS_TTL_SECONDS:
        raw["bls"] = bls_cached["bls"]
    else:
        try:
            raw["bls"] = fetch_bls()
            save_json(BLS_CACHE_PATH, {"epoch": time.time(), "bls": raw["bls"]})
        except Exception as e:  # noqa: BLE001
            raw["errors"].append("BLS: " + str(e)[:140])
            if bls_cached and bls_cached.get("bls"):
                raw["bls"] = bls_cached["bls"]
    with ThreadPoolExecutor(max_workers=8) as ex:
        futs = {ex.submit(fetch_fred, sid): sid for sid in ALL_FRED}
        for fut in as_completed(futs):
            sid = futs[fut]
            try:
                raw["fred"][sid] = fut.result()
            except Exception as e:  # noqa: BLE001
                raw["errors"].append(f"{sid}: {str(e)[:80]}")
    return raw


def merge_raw(new, old):
    if not old:
        return new
    merged = {"bls": dict(old.get("bls", {})), "fred": dict(old.get("fred", {})),
              "errors": list(new.get("errors", [])),
              "fetched_at": new.get("fetched_at") or old.get("fetched_at")}
    merged["bls"].update(new.get("bls", {}))
    merged["fred"].update(new.get("fred", {}))
    return merged


def load_json(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:  # noqa: BLE001
        return None


def save_json(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f)
    os.replace(tmp, path)


def month_name(ym):
    try:
        y, m = int(ym[:4]), int(ym[5:7])
        return datetime(y, m, 1).strftime("%b %Y")
    except Exception:  # noqa: BLE001
        return ym


def day_label(d):
    try:
        return datetime.fromisoformat(d[:10]).strftime("%b %d, %Y").replace(" 0", " ")
    except Exception:  # noqa: BLE001
        return d


def q_name(d):
    try:
        y, m = int(d[:4]), int(d[5:7])
        return f"Q{(m - 1) // 3 + 1} {y}"
    except Exception:  # noqa: BLE001
        return d


def last_row(rows):
    return rows[-1] if rows else [None, None]


def same_month(rows, year_delta=1):
    if not rows:
        return None
    d = rows[-1][0]
    if len(d) == 7:
        target = f"{int(d[:4]) - year_delta}-{d[5:7]}"
        for rd, rv in rows:
            if rd[:7] == target:
                return rv
        return None
    target = datetime.fromisoformat(d) - timedelta(days=365 * year_delta)
    best = None
    for rd, rv in rows:
        try:
            diff = abs((datetime.fromisoformat(rd) - target).days)
        except ValueError:
            continue
        if best is None or diff < best[0]:
            best = (diff, rv)
    return best[1] if best and best[0] <= 45 else None


def yoy_pct(rows, year_delta=1):
    if not rows:
        return None
    prev = same_month(rows, year_delta)
    if prev in (None, 0):
        return None
    return (rows[-1][1] / prev - 1.0) * 100.0


def month_date_label(rows):
    d = rows[-1][0] if rows else ""
    return month_name(d[:7]) if len(d) >= 7 else d


def index_2019(rows):
    if not rows:
        return []
    base_vals = [v for d, v in rows if d[:4] == "2019"]
    if not base_vals:
        return []
    base = sum(base_vals) / len(base_vals)
    return [[d[:7], round(v / base * 100, 2)] for d, v in rows if d[:7] >= "2019-01"]


def round_or_none(v, nd=2):
    return None if v is None else round(v, nd)


# ---------------------------------------------------------------- compute
def compute_payload(raw):
    bls = raw.get("bls", {})
    fred = raw.get("fred", {})
    errors = raw.get("errors", [])
    fetched_at = raw.get("fetched_at") or datetime.now(timezone.utc).isoformat()

    # --- CPI categories
    cats = {}
    for key, sid, label in BLS_SERIES:
        rows = bls.get(sid)
        if not rows:
            continue
        latest_val, latest_date = rows[-1][1], rows[-1][0]
        cats[key] = {
            "key": key,
            "label": label,
            "series_id": sid,
            "value": round_or_none(yoy_pct(rows, 1), 3),
            "five_year": round_or_none(yoy_pct(rows, 5), 2),
            "latest": latest_val,
            "date": month_date_label(rows),
            "date_iso": latest_date,
            "history": [[d, round(v, 3)] for d, v in rows if d >= "2019-01"],
        }
    categories = sorted(
        [c for c in cats.values() if c["value"] is not None],
        key=lambda c: c["value"], reverse=True,
    )

    # --- average prices
    prices = []
    for sid, label, unit, dec in PRICE_SERIES:
        rows = fred.get(sid)
        if not rows:
            continue
        now = rows[-1][1]
        prices.append({
            "id": sid,
            "label": label,
            "unit": unit,
            "value": round(now, dec),
            "date": month_date_label(rows),
            "date_iso": rows[-1][0],
            "yoy": round_or_none(yoy_pct(rows, 1), 1),
            "five_year": round_or_none(yoy_pct(rows, 5), 1),
            "year_ago": round_or_none(same_month(rows, 1), dec),
            "five_year_ago": round_or_none(same_month(rows, 5), dec),
        })
    prices_sorted = sorted(
        [p for p in prices if p["five_year"] is not None],
        key=lambda p: p["five_year"], reverse=True,
    )

    # --- energy
    gas_rows = fred.get("GASREGW")
    gas_week = None
    if gas_rows:
        gas_week = {
            "value": round(gas_rows[-1][1], 2),
            "date": gas_rows[-1][0],
            "date_label": day_label(gas_rows[-1][0]),
            "yoy": round_or_none(yoy_pct(gas_rows, 1), 1),
            "year_ago": round_or_none(same_month(gas_rows, 1), 2),
        }
    elec_rows = fred.get("APU000072610")
    util_rows = fred.get("APU000072620")
    wti_rows = fred.get("DCOILWTICO")
    energy = {
        "gasoline_weekly": gas_week,
        "electricity": {
            "value": round(elec_rows[-1][1] * 100, 1) if elec_rows else None,
            "date": month_date_label(elec_rows) if elec_rows else None,
            "yoy": round_or_none(yoy_pct(elec_rows, 1), 1) if elec_rows else None,
        },
        "utility_gas": {
            "value": round(util_rows[-1][1], 2) if util_rows else None,
            "date": month_date_label(util_rows) if util_rows else None,
            "yoy": round_or_none(yoy_pct(util_rows, 1), 1) if util_rows else None,
        },
        "wti": {
            "value": round(wti_rows[-1][1], 2) if wti_rows else None,
            "date": wti_rows[-1][0] if wti_rows else None,
            "yoy": round_or_none(yoy_pct(wti_rows, 1), 1) if wti_rows else None,
        },
        "cpi_energy": cats.get("energy", {}).get("value"),
        "cpi_gasoline": cats.get("gasoline", {}).get("value"),
        "cpi_electricity": cats.get("electricity", {}).get("value"),
        "cpi_utility_gas": cats.get("utility_gas", {}).get("value"),
    }

    # --- rides
    rides = {
        "intracity": cats.get("intracity", {}),
        "public_transport": cats.get("private_transport", {}),
        "gridwise": STATIC["gridwise"],
    }

    # --- macro
    def macro_stat(sid, label, change_is_points=False, is_quarter=False):
        rows = fred.get(sid)
        if not rows:
            return None
        latest_val = rows[-1][1]
        prev_year = same_month(rows, 1)
        change = None
        if prev_year is not None:
            change = latest_val - prev_year if change_is_points else (latest_val / prev_year - 1) * 100
        return {
            "value": latest_val,
            "date": q_name(rows[-1][0]) if is_quarter else month_date_label(rows),
            "date_iso": rows[-1][0],
            "change": round_or_none(change, 2),
            "change_type": "pts" if change_is_points else "pct",
            "label": label,
            "history": [[d, v] for d, v in rows[-72:]],
        }

    unrate = macro_stat("UNRATE", "Unemployment rate", change_is_points=True)
    psavert = macro_stat("PSAVERT", "Personal saving rate", change_is_points=True)
    ahe = macro_stat("CES0500000003", "Average hourly earnings", is_quarter=False)
    revolver = macro_stat("REVOLSL", "Revolving credit", is_quarter=False)
    delinq = macro_stat("DRCCLACBS", "Credit-card delinquency, banks", change_is_points=True, is_quarter=True)
    pce = macro_stat("PCEPI", "PCE price index")
    core_pce = macro_stat("PCEPILFE", "Core PCE")
    sentiment = macro_stat("UMCSENT", "Consumer sentiment", change_is_points=True)
    payrolls = None
    if fred.get("PAYEMS") and len(fred["PAYEMS"]) >= 2:
        pr = fred["PAYEMS"]
        payrolls = {
            "value": round(pr[-1][1] - pr[-2][1], 0),
            "date": month_date_label(pr),
            "date_iso": pr[-1][0],
            "label": "Payroll change (thousands)",
        }
    gdp = None
    if fred.get("A191RL1Q225SBEA"):
        gr = fred["A191RL1Q225SBEA"]
        gdp = {"value": gr[-1][1], "date": q_name(gr[-1][0]), "date_iso": gr[-1][0], "label": "Real GDP growth (SAAR)"}

    real_wage_val = None
    if ahe and cats.get("all") and cats["all"].get("value") is not None:
        real_wage_val = ((1 + ahe["change"] / 100) / (1 + cats["all"]["value"] / 100) - 1) * 100

    macro = {
        "unemployment": unrate,
        "saving_rate": psavert,
        "wages": ahe,
        "real_wage": {
            "value": round_or_none(real_wage_val, 1),
            "date": ahe["date"] if ahe else None,
            "pay_yoy": ahe["change"] if ahe else None,
            "cpi_yoy": cats.get("all", {}).get("value"),
        },
        "revolving": {
            "value": round(revolver["value"] / 1_000_000.0, 3) if revolver else None,  # millions -> $T
            "date": revolver["date"] if revolver else None,
            "yoy": revolver["change"] if revolver else None,
        },
        "card_delinq": delinq,
        "pce": pce,
        "core_pce": core_pce,
        "sentiment": sentiment,
        "payrolls": payrolls,
        "gdp": gdp,
        "recession_say": 61,
        "recession_odds": 8.1,
    }

    # --- live-fill stress rows
    stress_rows = []
    for row in STATIC["stress_rows"]:
        r = dict(row)
        lk = r.get("live_key")
        if lk == "real_wage" and macro["real_wage"]["value"] is not None:
            r["latest"] = f"{macro['real_wage']['value']:+.1f}% ({macro['real_wage']['date']})"
            r["note"] = f"Pay rose {macro['real_wage']['pay_yoy']:.1f}% to ${ahe['value']:.2f} an hour; prices rose {macro['real_wage']['cpi_yoy']:.1f}%."
        elif lk == "saving_rate" and psavert:
            r["latest"] = f"{psavert['value']:.1f}% ({psavert['date']})"
        elif lk == "egg_index":
            egg = next((p for p in prices if p["id"] == "APU0000708111"), None)
            if egg:
                r["latest"] = f"${egg['value']:.2f} ({egg['date']})"
                r["note"] = (f"{egg['yoy']:+.1f}% y/y; five-year change {egg['five_year']:+.1f}%. "
                             "Coffee +93.7%, ground beef +43.4%, electricity +36.6% over five years.")
        stress_rows.append(r)

    # --- index series for the energy & rides chart
    chart_series = []
    def add_series(key, label, source_rows, color):
        pts = index_2019(source_rows) if source_rows else []
        if pts:
            chart_series.append({"key": key, "label": label, "color": color, "points": pts})

    add_series("cpi", "CPI, all items", bls.get("CUUR0000SA0"), "#181611")
    add_series("electricity", "Electricity", bls.get("CUUR0000SEHF01"), "#c17a22")
    add_series("intracity", "Intracity transport (incl. rideshare)", bls.get("CUUR0000SETG03"), "#6b4ea8")
    add_series("gasoline", "Gasoline", fred.get("APU000074714"), "#a01c14")

    # --- KPI set
    kpis = []
    if cats.get("all"):
        kpis.append({"key": "cpi", "label": "CPI inflation", "value": f"{cats['all']['value']:.1f}%",
                     "sub": f"12 months to {cats['all']['date']}", "tone": "red" if cats['all']['value'] >= 3 else "amber",
                     "spark": [v for _, v in index_2019(cats['all']['history'])]})
    if macro["real_wage"]["value"] is not None:
        kpis.append({"key": "real_wage", "label": "Real wage growth", "value": f"{macro['real_wage']['value']:+.1f}%",
                     "sub": f"Pay {macro['real_wage']['pay_yoy']:+.1f}% vs prices {macro['real_wage']['cpi_yoy']:+.1f}%",
                     "tone": "red" if macro['real_wage']['value'] < 0 else "green", "spark": None})
    if psavert:
        kpis.append({"key": "saving", "label": "Personal saving rate", "value": f"{psavert['value']:.1f}%",
                     "sub": f"{psavert['date']} · {psavert['change']:+.1f} pts y/y",
                     "tone": "amber", "spark": [v for _, v in psavert.get("history", [])]})
    if energy["gasoline_weekly"]:
        g = energy["gasoline_weekly"]
        kpis.append({"key": "gasoline", "label": "Gasoline, regular", "value": f"${g['value']:.2f}",
                     "sub": f"week of {g['date_label']} · {g['yoy']:+.1f}% y/y",
                     "tone": "red" if g["yoy"] and g["yoy"] > 10 else "amber",
                     "spark": [v for _, v in gas_rows[-104:]]})
    if energy["electricity"]["value"] is not None:
        e = energy["electricity"]
        kpis.append({"key": "electricity", "label": "Electricity", "value": f"{e['value']:.1f}¢",
                     "sub": f"per kWh · {e['date']} · {e['yoy']:+.1f}% y/y",
                     "tone": "amber",
                     "spark": [v for _, v in elec_rows[-60:]]})
    if cats.get("intracity"):
        k = cats["intracity"]
        kpis.append({"key": "intracity", "label": "Intracity transport", "value": f"{k['value']:+.1f}%",
                     "sub": f"rideshare, taxi & transit CPI · {k['date']}",
                     "tone": "red" if k["value"] > 10 else "amber",
                     "spark": [v for _, v in index_2019(k['history'])]})

    payload = {
        "fetched_at": fetched_at,
        "errors": errors,
        "kpis": kpis,
        "inflation": {"categories": categories, "series": chart_series,
                      "pce": pce, "core_pce": core_pce},
        "energy": energy,
        "rides": rides,
        "prices": {"items": prices_sorted, "as_of": month_name(prices_sorted[0]["date_iso"]) if prices_sorted else None},
        "macro": macro,
        "stress": {"rows": stress_rows, "tally": {"red": 5, "amber": 6, "calm": 1}},
        "static": {"sources": STATIC["sources"]},
        "source_count": len(ALL_FRED) + len(BLS_SERIES),
    }
    return payload


def get_payload(force=False):
    now = time.time()
    if not force and MEMORY["payload"] is not None and now - MEMORY["fetched_epoch"] < TTL_SECONDS:
        return MEMORY["payload"]
    with FETCH_LOCK:
        if not force and MEMORY["payload"] is not None and time.time() - MEMORY["fetched_epoch"] < TTL_SECONDS:
            return MEMORY["payload"]
        cached = load_json(CACHE_PATH) or load_json(FALLBACK_PATH)
        try:
            fresh = fetch_raw()
            merged = merge_raw(fresh, cached)
            payload = compute_payload(merged)
            if len(merged.get("fred", {})) >= 10 and merged.get("bls"):
                try:
                    save_json(CACHE_PATH, merged)
                except Exception:  # noqa: BLE001 - read-only filesystem on serverless
                    pass
            MEMORY["payload"] = payload
            MEMORY["fetched_epoch"] = time.time()
            return payload
        except Exception as e:  # noqa: BLE001
            if cached:
                payload = compute_payload(cached)
                payload["errors"] = list(payload.get("errors", [])) + ["refresh failed: " + str(e)[:120]]
                payload["stale"] = True
                MEMORY["payload"] = payload
                MEMORY["fetched_epoch"] = time.time() - TTL_SECONDS + 60
                return payload
            raise


# ---------------------------------------------------------------- HTTP
class Handler(BaseHTTPRequestHandler):
    server_version = "HouseholdDashboard/1.0"

    def _send(self, code, body, ctype="application/json", extra=None):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if extra:
            for k, v in extra.items():
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        try:
            if path in ("/", "/index.html"):
                with open(INDEX_PATH, "rb") as f:
                    self._send(200, f.read(), "text/html; charset=utf-8")
                return
            if path in ("/dashboard", "/dashboard.html"):
                with open(DASHBOARD_PATH, "rb") as f:
                    self._send(200, f.read(), "text/html; charset=utf-8")
                return
            if path in ("/intro", "/intro.html"):
                with open(INTRO_PATH, "rb") as f:
                    self._send(200, f.read(), "text/html; charset=utf-8")
                return
            if path in ("/story", "/story.html"):
                with open(INDEX_PATH, "rb") as f:
                    self._send(200, f.read(), "text/html; charset=utf-8")
                return
            if path in ("/transition", "/transition.html"):
                with open(os.path.join(BASE, "transition.html"), "rb") as f:
                    self._send(200, f.read(), "text/html; charset=utf-8")
                return
            if path in ("/v2", "/v2.html"):
                with open(os.path.join(BASE, "v2.html"), "rb") as f:
                    self._send(200, f.read(), "text/html; charset=utf-8")
                return
            if path in ("/localization", "/localization.html"):
                with open(os.path.join(BASE, "localization.html"), "rb") as f:
                    self._send(200, f.read(), "text/html; charset=utf-8")
                return
            if path == "/model.js":
                with open(os.path.join(BASE, "model.js"), "rb") as f:
                    self._send(200, f.read(), "application/javascript; charset=utf-8")
                return
            if path == "/theme.css":
                with open(os.path.join(BASE, "theme.css"), "rb") as f:
                    self._send(200, f.read(), "text/css; charset=utf-8")
                return
            if path == "/og-image.png":
                with open(os.path.join(BASE, "og-image.png"), "rb") as f:
                    self._send(200, f.read(), "image/png")
                return
            if path == "/og-landing.png":
                with open(os.path.join(BASE, "og-landing.png"), "rb") as f:
                    self._send(200, f.read(), "image/png")
                return
            if path.startswith("/assets/illustrations/") and path.endswith((".png", ".webp")):
                full_path = os.path.realpath(os.path.join(BASE, path.lstrip("/")))
                allowed = os.path.realpath(os.path.join(BASE, "assets", "illustrations"))
                if full_path.startswith(allowed + os.sep) and os.path.isfile(full_path):
                    ctype = "image/webp" if full_path.endswith(".webp") else "image/png"
                    with open(full_path, "rb") as f:
                        self._send(200, f.read(), ctype)
                    return
            if path == "/api/data":
                qs = parse_qs(parsed.query)
                force = "refresh" in qs
                payload = get_payload(force=force)
                self._send(200, json.dumps(payload))
                return
            if path == "/api/status":
                self._send(200, json.dumps({"ok": True, "fetched_at": MEMORY["payload"].get("fetched_at") if MEMORY["payload"] else None,
                                            "errors": MEMORY["payload"].get("errors", []) if MEMORY["payload"] else []}))
                return
            if path == "/health":
                self._send(200, "ok", "text/plain")
                return
            self._send(404, json.dumps({"error": "not found"}))
        except Exception as e:  # noqa: BLE001
            self._send(500, json.dumps({"error": str(e)[:300]}))

    def do_POST(self):  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path == "/api/refresh":
            try:
                payload = get_payload(force=True)
                self._send(200, json.dumps(payload))
            except Exception as e:  # noqa: BLE001
                self._send(500, json.dumps({"error": str(e)[:300]}))
            return
        self._send(404, json.dumps({"error": "not found"}))

    def log_message(self, fmt, *args):  # noqa: A003
        pass


def main():
    if not os.path.exists(INDEX_PATH) or not os.path.exists(INTRO_PATH) or not os.path.exists(DASHBOARD_PATH):
        raise SystemExit("index.html, intro.html and dashboard.html must exist next to server.py")
    # Warm the cache at boot; failures fall back to cache/fallback_raw.json.
    try:
        get_payload()
    except Exception as e:  # noqa: BLE001
        print("warmup failed:", e)
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    print(f"Household dashboard on http://127.0.0.1:{PORT}")
    server.serve_forever()


if __name__ == "__main__":
    main()
