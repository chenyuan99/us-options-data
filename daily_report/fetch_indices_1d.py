#!/usr/bin/env python
"""Authoritative index data: v8 chart range=1d (meta.previousClose = real prev close)
+ range=ytd first close for YTD base. Avoids stale multi-day bars.
"""

import json

if __package__:
    from .chart_data import chart_result, fetch_chart_batch
else:
    from chart_data import chart_result, fetch_chart_batch

SYMBOLS = [
    ("^DJI", "道琼斯"),
    ("^IXIC", "纳斯达克"),
    ("^GSPC", "标普500"),
    ("^NDX", "纳斯达克100"),
]


def main():
    out = {}
    batch = fetch_chart_batch([tk for tk, _ in SYMBOLS], ["1d", "ytd"], delay=0.3)
    for tk, label in SYMBOLS:
        try:
            r1 = chart_result(batch, tk, "1d")
            meta = r1["meta"]
            price = meta.get("regularMarketPrice")
            prev = meta.get("previousClose") or meta.get("chartPreviousClose")
            closes = [c for c in r1["indicators"]["quote"][0]["close"] if c is not None]
            if price is None and closes:
                price = closes[-1]
            change = price - prev
            change_pct = change / prev * 100.0
            # ytd base
            ry = chart_result(batch, tk, "ytd")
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
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
