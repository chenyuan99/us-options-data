"""Parse all archived daily emails -> structured JSON for the dashboard.
Robust to quote style (single/double), name variants, thousands separators.
"""

import html as htmlmod
import json
import os
import re

_BASE = os.environ.get("REPORT_WS") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ARCHIVE = os.path.join(_BASE, "email_archive")
OUT = os.path.join(_BASE, "dashboard_data.json")

# Match a table row with 4 cells: name, price, pct, ytd (cells may contain <span>, styles with either quote)
ROW_RE = re.compile(
    r"<tr[^>]*>\s*<td[^>]*>(.*?)</td>\s*"  # name
    r"<td[^>]*>(.*?)</td>\s*"  # price
    r"<td[^>]*>(.*?)</td>\s*"  # change pct
    r"<td[^>]*>(.*?)</td>\s*</tr>",
    re.S | re.I,
)
TAG_RE = re.compile(r"<[^>]+>")


def clean(s):
    s = TAG_RE.sub("", s)
    s = htmlmod.unescape(s).replace("\u00a0", " ").strip()
    return s


def num(s):
    s = clean(s).replace(",", "").replace("%", "").replace("+", "").strip()
    if s in ("", "—", "-", "N/A"):
        return None
    try:
        return float(s)
    except ValueError:
        return None


IDX_KEYS = [
    ("dji", ["道琼斯"]),
    ("spx", ["标普500", "标普 500"]),
    ("ixic", ["纳斯达克综合", "纳斯达克"]),  # order: check 纳斯达克100 first separately
    ("ndx", ["纳斯达克100", "纳斯达克 100"]),
    ("vix", ["VIX"]),
]

TECH_KEYS = {
    "AAPL": "苹果",
    "NVDA": "英伟达",
    "MSFT": "微软",
    "TSLA": "特斯拉",
    "AMZN": "亚马逊",
    "GOOGL": "谷歌",
    "META": "Meta",
}


def classify_index(name):
    n = name.replace(" ", "")
    if "纳斯达克100" in n:
        return "ndx"
    if "道琼斯" in n:
        return "dji"
    if "标普500" in n:
        return "spx"
    if "纳斯达克" in n:
        return "ixic"
    if "VIX" in n.upper() or "恐慌" in n:
        return "vix"
    return None


def classify_tech(name):
    n = name.replace(" ", "")
    for tk, cn in TECH_KEYS.items():
        if tk in n.upper() or cn.replace(" ", "") in n:
            return tk
    return None


SECTOR_CELL_RE = re.compile(
    r">\s*([^\u003c>]{1,10}?)\s+(XLK|XLC|XLV|XLU|XLF|XLRE|XLB|XLI|XLY|XLP|XLE|SPY)\s*\u003c/div\u003e"
    r"\s*\u003cdiv[^>]*\u003e\s*([+-]?\d+(?:\.\d+)?)%\s*\u003c/div\u003e",
    re.I | re.S,
)
SECTOR_NAMES = {
    "XLK": "科技",
    "XLC": "通信服务",
    "XLV": "医疗保健",
    "XLU": "公用事业",
    "XLF": "金融",
    "XLRE": "房地产",
    "XLB": "基础材料",
    "XLI": "工业",
    "XLY": "非必需消费",
    "XLP": "必需消费",
    "XLE": "能源",
    "SPY": "基准",
}


def extract_sectors(raw):
    out = {}
    for _cn, code, pct in SECTOR_CELL_RE.findall(raw):
        if code not in out:
            out[code] = float(pct)
    return out


records = []
for fn in sorted(os.listdir(ARCHIVE)):
    m = re.match(r"daily_us_market_email_(\d{8})\.html$", fn)
    if not m:
        continue
    d = m.group(1)
    date_iso = f"{d[:4]}-{d[4:6]}-{d[6:]}"
    raw = open(os.path.join(ARCHIVE, fn), encoding="utf-8").read()

    idx = {}
    tech = {}
    for row in ROW_RE.findall(raw):
        name = clean(row[0])
        price = num(row[1])
        pct = num(row[2])
        ytd = num(row[3])
        if price is None:
            continue
        k = classify_index(name)
        if k and k not in idx:
            # VIX sanity guard: realistic range ~9-80; outlier means a mis-parsed row
            if k == "vix" and not (9 <= price <= 80):
                k = None
            if k:
                idx[k] = {"price": price, "pct": pct, "ytd": ytd}
                continue
        tk = classify_tech(name)
        if tk and tk not in tech:
            tech[tk] = {"price": price, "pct": pct, "ytd": ytd}

    # headline: try <h1 ...>美股日报 | YYYY.MM.DD</h1><p ...>SUBTITLE</p>
    headline = ""
    hm = re.search(r"<h1[^>]*>美股日报[^<]*</h1>\s*<p[^>]*>(.*?)</p>", raw, re.S | re.I)
    if hm:
        headline = clean(hm.group(1))
    if not headline:
        hm2 = re.search(r"<title>(.*?)</title>", raw, re.S | re.I)
        if hm2:
            headline = clean(hm2.group(1))

    # sectors count from "X 涨 Y 跌 Z 平" pattern
    sector_note = ""
    sm = re.search(r"(\d+)\s*涨\s*(\d+)\s*跌\s*(\d+)\s*平", clean(raw))
    if sm:
        sector_note = f"{sm.group(1)}涨{sm.group(2)}跌{sm.group(3)}平"

    records.append(
        {
            "date": date_iso,
            "date_num": d,
            "file": fn,
            "headline": headline[:120],
            "idx": idx,
            "tech": tech,
            "sector": sector_note,
            "etf": extract_sectors(raw),
        }
    )

records.sort(key=lambda r: r["date_num"])
with open(OUT, "w", encoding="utf-8") as f:
    json.dump(records, f, ensure_ascii=False, indent=1)

# report coverage
print("total mails:", len(records))
for k in ["dji", "spx", "ixic", "ndx", "vix"]:
    print(k, sum(1 for r in records if k in r["idx"]))
print("tech any:", sum(1 for r in records if r["tech"]))
print("headline:", sum(1 for r in records if r["headline"]))
print("sector:", sum(1 for r in records if r["sector"]))
print("--- sample ---")
for r in records[-3:]:
    print(r["date"], {k: v["pct"] for k, v in r["idx"].items()}, "|", r["headline"][:40])
