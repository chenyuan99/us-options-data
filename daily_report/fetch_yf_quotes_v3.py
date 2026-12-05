#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Yahoo chart-based quotes: today's change via range=5d (fresh last bar),
YTD base via range=ytd first close. Verifies last-bar timestamp == today.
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
    ("^DJI", "道琼斯", "index"),
    ("^IXIC", "纳斯达克", "index"),
    ("^GSPC", "标普500", "index"),
    ("^NDX", "纳斯达克100", "index"),
    ("AAPL", "苹果", "tech"),
    ("NVDA", "英伟达", "tech"),
    ("MSFT", "微软", "tech"),
    ("TSLA", "特斯拉", "tech"),
    ("AMZN", "亚马逊", "tech"),
    ("GOOGL", "谷歌", "tech"),
    ("META", "Meta", "tech"),
    ("XLK", "科技", "sector"),
    ("XLC", "通信服务", "sector"),
    ("XLV", "医疗保健", "sector"),
    ("XLU", "公用事业", "sector"),
    ("XLF", "金融", "sector"),
    ("XLRE", "房地产", "sector"),
    ("XLB", "基础材料", "sector"),
    ("XLI", "工业", "sector"),
    ("XLY", "非必需消费", "sector"),
    ("XLP", "必需消费", "sector"),
    ("XLE", "能源", "sector"),
    ("SPY", "标普500ETF", "sector"),
]

_session = requests.Session()
_session.headers.update({"User-Agent": UA})
TODAY = dt.date(2026, 9, 23)


def chart(symbol, rng, timeout=20):
    resp = _session.get(CHART_URL + symbol, params={"range": rng, "interval": "1d"}, timeout=timeout)
    if resp.status_code != 200:
        raise RuntimeError("HTTP %s" % resp.status_code)
    return resp.json()["chart"]["result"][0]


def main():
    out = {}
    for tk, label, group in SYMBOLS:
        try:
            # recent: 5d
            r5 = chart(tk, "5d")
            closes5 = [(t, c) for t, c in zip(r5["timestamp"], r5["indicators"]["quote"][0]["close"]) if c is not None]
            last_t, last = closes5[-1]
            prev_t, prev = closes5[-2]
            last_date = dt.datetime.utcfromtimestamp(last_t).date()
            fresh = (last_date == TODAY)
            change = last - prev
            change_pct = change / prev * 100.0
            # YTD base
            ry = chart(tk, "ytd")
            closesy = [c for c in ry["indicators"]["quote"][0]["close"] if c is not None]
            base = closesy[0]
            ytd_pct = (last / base - 1.0) * 100.0
            out[tk] = {
                "label": label,
                "group": group,
                "price": round(last, 2),
                "prev_close": round(prev, 2),
                "change": round(change, 2),
                "change_pct": round(change_pct, 2),
                "ytd_pct": round(ytd_pct, 2),
                "fresh": fresh,
                "last_date": str(last_date),
            }
        except Exception as e:
            out[tk] = {"label": label, "group": group, "error": str(e)}
        time.sleep(0.25)
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
