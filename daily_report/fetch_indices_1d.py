#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Authoritative index data: v8 chart range=1d (meta.previousClose = real prev close)
+ range=ytd first close for YTD base. Avoids stale multi-day bars.
"""
import json
import sys
import time
import datetime as dt

import requests

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
      "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0 Safari/537.36")
CHART_URL = "https://query2.finance.yahoo.com/v8/finance/chart/"

SYMBOLS = [
    ("^DJI", "道琼斯"),
    ("^IXIC", "纳斯达克"),
    ("^GSPC", "标普500"),
    ("^NDX", "纳斯达克100"),
]

_session = requests.Session()
_session.headers.update({"User-Agent": UA})


def chart(symbol, rng):
    resp = _session.get(CHART_URL + symbol, params={"range": rng, "interval": "1d"}, timeout=20)
    if resp.status_code != 200:
        raise RuntimeError("HTTP %s" % resp.status_code)
    return resp.json()["chart"]["result"][0]


def main():
    out = {}
    for tk, label in SYMBOLS:
        try:
            r1 = chart(tk, "1d")
            meta = r1["meta"]
            price = meta.get("regularMarketPrice")
            prev = meta.get("previousClose") or meta.get("chartPreviousClose")
            closes = [c for c in r1["indicators"]["quote"][0]["close"] if c is not None]
            if price is None and closes:
                price = closes[-1]
            change = price - prev
            change_pct = change / prev * 100.0
            # ytd base
            ry = chart(tk, "ytd")
            base = [c for c in ry["indicators"]["quote"][0]["close"] if c is not None][0]
            ytd_pct = (price / base - 1.0) * 100.0
            out[tk] = {
                "label": label,
                "price": round(price, 2),
                "prev_close": round(prev, 2),
                "change": round(change, 2),
                "change_pct": round(change_pct, 2),
                "ytd_pct": round(ytd_pct, 2),
            }
        except Exception as e:
            out[tk] = {"label": label, "error": str(e)}
        time.sleep(0.3)
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
