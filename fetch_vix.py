# -*- coding: utf-8 -*-
"""
fetch_vix.py — 从 Yahoo Finance 获取新鲜 VIX 数据（收盘价+涨跌幅+近5日走势）
用途：每日美股日报邮件自动化（腾讯自选股 usVIX 返回陈旧数据，故改用此脚本）

用法：
    python fetch_vix.py            # 输出 JSON
    python fetch_vix.py --compact  # 仅输出一行摘要（适合嵌入邮件/日志）
"""
import json
import ssl
import sys
import urllib.request
from datetime import datetime, timezone


def fetch_vix():
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    url = "https://query1.finance.yahoo.com/v8/finance/chart/%5EVIX?range=10d&interval=1d"
    req = urllib.request.Request(
        url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    )
    data = json.loads(urllib.request.urlopen(req, context=ctx, timeout=20).read())
    res = data["chart"]["result"][0]
    meta = res["meta"]

    price = meta.get("regularMarketPrice")
    market_ts = meta.get("regularMarketTime")
    if market_ts:
        market_time = datetime.fromtimestamp(market_ts, tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    # 从日线序列取最近的有效收盘（跳过 None），作为昨收基准
    ts = res.get("timestamp", [])
    closes = res["indicators"]["quote"][0]["close"]
    pairs = [(t, c) for t, c in zip(ts, closes) if c is not None]
    hist = [
        {
            "date": datetime.fromtimestamp(t, tz=timezone.utc).strftime("%Y-%m-%d"),
            "close": round(c, 2),
        }
        for t, c in pairs[-6:]
    ]
    prev_close = hist[-2]["close"] if len(hist) >= 2 else meta.get("chartPreviousClose")

    change = price - prev_close
    change_pct = (change / prev_close * 100) if prev_close else 0.0

    return {
        "symbol": "^VIX",
        "price": round(price, 2),
        "prev_close": round(prev_close, 2),
        "change": round(change, 2),
        "change_pct": round(change_pct, 2),
        "market_time": market_time,
        "recent_closes": hist,
    }


if __name__ == "__main__":
    compact = "--compact" in sys.argv
    try:
        vix = fetch_vix()
        if compact:
            print(
                f"VIX {vix['price']} ({vix['change']:+.2f}, {vix['change_pct']:+.2f}%) "
                f"@ {vix['market_time']}"
            )
        else:
            print(json.dumps(vix, ensure_ascii=False, indent=2))
    except Exception as e:
        print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False))
        sys.exit(1)
