"""Shared Yahoo chart client for daily report scripts."""

import math
import time
from urllib.parse import quote

import requests

try:
    from us_options_fetch import fetch_chart_batch as _native_batch
except ImportError:
    _native_batch = None

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0 Safari/537.36"
)
CHART_URL = "https://query2.finance.yahoo.com/v8/finance/chart/"


def _python_fetch(session, symbol, date_range, interval, timeout):
    try:
        response = session.get(
            CHART_URL + quote(symbol, safe=""),
            params={"range": date_range, "interval": interval},
            timeout=timeout,
        )
        response.raise_for_status()
        return response.json()
    except (requests.RequestException, ValueError) as exc:
        return {"error": str(exc), "error_code": "chart_request_failed"}


def fetch_chart_batch(symbols, ranges, interval="1d", timeout=20.0, max_concurrency=5, delay=0.25):
    """Return {symbol: {range: raw chart JSON or error}} with an optional native fast path."""
    symbols = list(dict.fromkeys(symbol.strip().upper() for symbol in symbols))
    ranges = list(dict.fromkeys(date_range.strip() for date_range in ranges))
    if not symbols or "" in symbols or not ranges or "" in ranges:
        raise ValueError("symbols and ranges must not be empty")
    if not interval.strip() or not math.isfinite(timeout) or timeout <= 0 or max_concurrency <= 0:
        raise ValueError(
            "positive finite timeout, nonempty interval and positive concurrency required"
        )
    if _native_batch is not None:
        try:
            result = _native_batch(
                symbols,
                ranges,
                interval=interval,
                timeout=timeout,
                max_concurrency=max_concurrency,
            )
            if isinstance(result, dict) and all(
                isinstance(result.get(symbol), dict)
                and all(date_range in result[symbol] for date_range in ranges)
                for symbol in symbols
            ):
                # Keep per-request errors; don't retry a throttled batch via another transport.
                return result
        except (RuntimeError, ValueError, OSError):
            pass

    results = {}
    pairs = [(symbol, date_range) for symbol in symbols for date_range in ranges]
    with requests.Session() as session:
        session.headers.update({"User-Agent": UA})
        for index, (symbol, date_range) in enumerate(pairs):
            results.setdefault(symbol, {})[date_range] = _python_fetch(
                session, symbol, date_range, interval, timeout
            )
            if index < len(pairs) - 1 and delay > 0:
                time.sleep(delay)
    return results


def chart_result(batch, symbol, date_range):
    """Extract the first Yahoo chart result or raise a useful per-symbol error."""
    raw = batch.get(symbol, {}).get(date_range)
    if not isinstance(raw, dict):
        raise RuntimeError(f"{symbol} {date_range}: missing chart response")
    chart = raw.get("chart")
    if not isinstance(chart, dict):
        chart = {}
    if raw.get("error") or chart.get("error") or not chart.get("result"):
        raise RuntimeError(
            f"{symbol} {date_range}: {raw.get('error') or chart.get('error') or 'no data'}"
        )
    return chart["result"][0]
