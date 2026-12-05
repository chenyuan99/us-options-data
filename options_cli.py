#!/usr/bin/env python3
"""
Options Data CLI Tool
=====================
Standalone tool to fetch US stock options data from Yahoo Finance.
No Flask server required - can be called directly in automation tasks.

Usage:
  python options_cli.py --symbol SPY
  python options_cli.py --symbols SPY,QQQ,AAPL,NVDA,TSLA
  python options_cli.py --symbol SPY --expiry 1735689600
  python options_cli.py --symbol SPY --raw

Output: JSON to stdout with structured options summary.
"""

import argparse
import datetime
import json
import random
import sys
import time
from typing import Optional

import requests

# 惰性导入 pyo3 并发扩展（可选加速；不可用时回退到串行实现）。
try:  # pragma: no cover - 依赖本机是否已安装该扩展
    import us_options_fetch

    _RUST_FETCH_AVAILABLE = True
except ImportError:  # pragma: no cover
    us_options_fetch = None
    _RUST_FETCH_AVAILABLE = False

# ── Constants ──────────────────────────────────────────────────────────────

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0 Safari/537.36"
)
CRUMB_URL = "https://query2.finance.yahoo.com/v1/test/getcrumb"
BASE_URL = "https://query2.finance.yahoo.com/v7/finance/options/"
CONSENT_URL = "https://fc.yahoo.com"
DEFAULT_TIMEOUT = 15.0
MAX_ATTEMPTS = 3
RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}

# Crumb cache (module-level, persists within a single process run)
_session: Optional[requests.Session] = None
_crumb: Optional[str] = None
_crumb_ts: float = 0

# ── Session & Crumb Management ─────────────────────────────────────────────


def _get_session() -> requests.Session:
    global _session
    if _session is None:
        _session = requests.Session()
        _session.headers.update({"User-Agent": UA})
    return _session


def _get_crumb(timeout: float = DEFAULT_TIMEOUT) -> Optional[str]:
    """Obtain a Yahoo Finance crumb token with retry logic."""
    global _crumb, _crumb_ts

    # Reuse cached crumb if fresh (< 25 min)
    if _crumb and (time.time() - _crumb_ts < 1500):
        return _crumb

    s = _get_session()
    for attempt in range(3):
        try:
            # Step 1: visit consent page to get cookies
            s.get(CONSENT_URL, timeout=timeout)
            # Step 2: fetch crumb
            resp = s.get(CRUMB_URL, timeout=timeout)
            if resp.status_code == 200 and resp.text.strip() and "<" not in resp.text:
                _crumb = resp.text.strip()
                _crumb_ts = time.time()
                return _crumb
        except Exception:
            pass
        time.sleep(1.0 * (attempt + 1))

    return None


def _invalidate_crumb():
    global _crumb, _crumb_ts
    _crumb = None
    _crumb_ts = 0


# ── Data Fetching ──────────────────────────────────────────────────────────


def _error(code: str, message: str, *, retryable: bool = False, detail: str = "") -> dict:
    result = {"error": message, "error_code": code, "retryable": retryable}
    if detail:
        result["detail"] = detail
    return result


def _retry_delay(attempt: int) -> float:
    """Return bounded exponential backoff with jitter."""
    return min(4.0, 0.5 * (2**attempt)) + random.uniform(0, 0.2)


def fetch_raw_options(
    symbol: str,
    expiry: Optional[int] = None,
    timeout: float = DEFAULT_TIMEOUT,
) -> dict:
    """Fetch raw options chain JSON from Yahoo Finance."""
    crumb = _get_crumb(timeout)
    if not crumb:
        return _error("auth_failed", "Failed to obtain Yahoo Finance crumb token", retryable=True)

    s = _get_session()
    params = {"crumb": crumb}
    if expiry:
        params["date"] = str(expiry)

    for attempt in range(MAX_ATTEMPTS):
        try:
            resp = s.get(BASE_URL + symbol.upper(), params=params, timeout=timeout)
            if resp.status_code == 401 and "Invalid Crumb" in resp.text:
                _invalidate_crumb()
                crumb = _get_crumb(timeout)
                if crumb:
                    params["crumb"] = crumb
                    continue
                return _error("auth_failed", "Crumb expired and refresh failed", retryable=True)
            if resp.status_code in RETRYABLE_STATUS_CODES:
                if attempt < MAX_ATTEMPTS - 1:
                    time.sleep(_retry_delay(attempt))
                    continue
                return _error(
                    "rate_limited" if resp.status_code == 429 else "upstream_unavailable",
                    f"Yahoo Finance returned HTTP {resp.status_code}",
                    retryable=True,
                    detail=resp.text[:300],
                )
            if resp.status_code != 200:
                return _error(
                    "http_error",
                    f"Yahoo Finance returned HTTP {resp.status_code}",
                    detail=resp.text[:300],
                )
            try:
                return resp.json()
            except requests.exceptions.JSONDecodeError:
                return _error(
                    "invalid_response",
                    "Yahoo Finance returned invalid JSON",
                    retryable=True,
                    detail=resp.text[:300],
                )
        except requests.exceptions.Timeout:
            if attempt < MAX_ATTEMPTS - 1:
                time.sleep(_retry_delay(attempt))
                continue
            return _error("timeout", "Request timed out", retryable=True)
        except requests.exceptions.RequestException as exc:
            if attempt < MAX_ATTEMPTS - 1:
                time.sleep(_retry_delay(attempt))
                continue
            return _error(
                "network_error", "Network request failed", retryable=True, detail=str(exc)
            )

    return _error("max_retries", "Maximum retries exceeded", retryable=True)


# ── Parsing & Summarization ────────────────────────────────────────────────


def _ts_to_date(ts: int) -> str:
    """Convert Unix timestamp to YYYY-MM-DD string."""
    try:
        return datetime.datetime.fromtimestamp(ts, tz=datetime.timezone.utc).strftime("%Y-%m-%d")
    except Exception:
        return str(ts)


def _ts_to_iso(ts: int) -> Optional[str]:
    try:
        return (
            datetime.datetime.fromtimestamp(ts, tz=datetime.timezone.utc)
            .isoformat()
            .replace("+00:00", "Z")
        )
    except (TypeError, ValueError, OSError):
        return None


def _parse_expiry(value: Optional[str]) -> Optional[int]:
    """Accept a Unix timestamp or an ISO date and return a UTC timestamp."""
    if value is None:
        return None
    value = value.strip()
    try:
        return int(value)
    except ValueError:
        try:
            parsed = datetime.date.fromisoformat(value)
        except ValueError as exc:
            raise argparse.ArgumentTypeError(
                "expiry must be YYYY-MM-DD or a Unix timestamp"
            ) from exc
        return int(
            datetime.datetime.combine(
                parsed, datetime.time(), tzinfo=datetime.timezone.utc
            ).timestamp()
        )


def _parse_contract(c: dict, ctype: str) -> dict:
    iv_raw = c.get("impliedVolatility", 0) or 0
    return {
        "type": ctype,
        "strike": c.get("strike", 0),
        "last_price": c.get("lastPrice", 0),
        "bid": c.get("bid", 0),
        "ask": c.get("ask", 0),
        "change": round(c.get("change", 0) or 0, 2),
        "pct_change": round(c.get("percentChange", 0) or 0, 2),
        "volume": c.get("volume", 0) or 0,
        "open_interest": c.get("openInterest", 0) or 0,
        "iv": round(iv_raw * 100, 1) if iv_raw else 0,
        "delta": round(c.get("delta", 0) or 0, 3),
        "gamma": round(c.get("gamma", 0) or 0, 4),
        "theta": round(c.get("theta", 0) or 0, 3),
        "vega": round(c.get("vega", 0) or 0, 3),
        "rho": round(c.get("rho", 0) or 0, 3),
        "itm": c.get("inTheMoney", False),
        "expiry": _ts_to_date(c.get("expiration", 0)),
    }


def _find_max(contracts: list, key: str) -> Optional[dict]:
    """Find the contract with the maximum value for a given key."""
    if not contracts:
        return None
    best = max(contracts, key=lambda c: c.get(key, 0) or 0)
    if not best.get(key, 0):
        return None
    return best


def parse_options(raw: dict) -> dict:
    """Parse raw Yahoo Finance options response into structured data."""
    if not raw:
        return _error("invalid_response", "Empty response")
    if "error" in raw:
        return raw
    if "optionChain" not in raw:
        return _error("invalid_response", "No optionChain in response")

    chains = raw["optionChain"].get("result", [])
    if not chains:
        upstream_error = raw["optionChain"].get("error") or {}
        message = upstream_error.get("description") or "No results in optionChain"
        return _error("symbol_or_expiry_not_found", message)

    chain = chains[0]
    quote = chain.get("quote", {})

    # All expiration dates
    all_expiries = chain.get("expirationDates", [])
    expiry_labels = [_ts_to_date(ts) for ts in all_expiries]

    # Current expiry's options
    options_map = chain.get("options", [])
    current_expiry_ts = chain.get("expirationDate", 0)
    if not current_expiry_ts and options_map:
        current_expiry_ts = options_map[0].get("expirationDate", 0)
        if not current_expiry_ts:
            contracts = options_map[0].get("calls", []) or options_map[0].get("puts", [])
            if contracts:
                current_expiry_ts = contracts[0].get("expiration", 0)
    current_expiry_label = _ts_to_date(current_expiry_ts) if current_expiry_ts else ""

    calls = []
    puts = []

    for opt in options_map:
        for c in opt.get("calls", []):
            calls.append(_parse_contract(c, "call"))
        for p in opt.get("puts", []):
            puts.append(_parse_contract(p, "put"))

    return {
        "underlying": {
            "symbol": quote.get("symbol", ""),
            "price": round(quote.get("regularMarketPrice", 0) or 0, 2),
            "change": round(quote.get("regularMarketChange", 0) or 0, 2),
            "change_pct": round(quote.get("regularMarketChangePercent", 0) or 0, 2),
            "volume": quote.get("regularMarketVolume", 0) or 0,
            "market_time_utc": _ts_to_iso(quote.get("regularMarketTime", 0)),
        },
        "current_expiry": current_expiry_label,
        "num_expiries": len(all_expiries),
        "all_expiries": expiry_labels[:10],  # first 10 for brevity
        "calls": calls,
        "puts": puts,
    }


def summarize_options(parsed: dict) -> dict:
    """Create a compact summary suitable for email/report consumption."""
    if "error" in parsed:
        return parsed

    calls = parsed.get("calls", [])
    puts = parsed.get("puts", [])
    underlying = parsed.get("underlying", {})

    total_call_vol = sum(c["volume"] for c in calls)
    total_put_vol = sum(p["volume"] for p in puts)
    total_call_oi = sum(c["open_interest"] for c in calls)
    total_put_oi = sum(p["open_interest"] for p in puts)

    # Average IV across contracts with a positive reported IV.
    all_ivs = [c["iv"] for c in calls + puts if c["iv"] > 0]
    if all_ivs:
        avg_iv = round(sum(all_ivs) / len(all_ivs), 1)
    else:
        avg_iv = 0

    # Put/Call ratio (by volume)
    pc_ratio = round(total_put_vol / total_call_vol, 3) if total_call_vol > 0 else None

    # Volume leaders
    vol_call = _find_max(calls, "volume")
    vol_put = _find_max(puts, "volume")

    # Open interest leaders
    oi_call = _find_max(calls, "open_interest")
    oi_put = _find_max(puts, "open_interest")

    # Highest IV contracts (filter out IV=0 which means no data)
    iv_call = _find_max([c for c in calls if c["iv"] > 0], "iv")
    iv_put = _find_max([p for p in puts if p["iv"] > 0], "iv")

    # Abnormal high IV detection: IV > 2x average
    abnormal_iv = []
    threshold = avg_iv * 2 if avg_iv > 0 else 200
    for c in calls + puts:
        if c["iv"] > threshold and c["iv"] > 0:
            abnormal_iv.append(
                {
                    "type": c["type"],
                    "strike": c["strike"],
                    "iv": c["iv"],
                    "volume": c["volume"],
                    "open_interest": c["open_interest"],
                    "expiry": c["expiry"],
                }
            )
    # Sort by IV descending, take top 5
    abnormal_iv.sort(key=lambda x: x["iv"], reverse=True)
    abnormal_iv = abnormal_iv[:5]

    def _fmt_contract(c):
        if not c:
            return None
        return {
            "type": c["type"],
            "strike": c["strike"],
            "expiry": c["expiry"],
            "volume": c["volume"],
            "open_interest": c["open_interest"],
            "iv": c["iv"],
            "last_price": c["last_price"],
        }

    return {
        "symbol": underlying.get("symbol", ""),
        "fetched_at_utc": datetime.datetime.now(datetime.timezone.utc)
        .isoformat()
        .replace("+00:00", "Z"),
        "underlying_market_time_utc": underlying.get("market_time_utc"),
        "data_source": "Yahoo Finance",
        "underlying_price": underlying.get("price", 0),
        "underlying_change_pct": underlying.get("change_pct", 0),
        "current_expiry": parsed.get("current_expiry", ""),
        "num_expiries": parsed.get("num_expiries", 0),
        "num_calls": len(calls),
        "num_puts": len(puts),
        "total_call_volume": total_call_vol,
        "total_put_volume": total_put_vol,
        "total_call_oi": total_call_oi,
        "total_put_oi": total_put_oi,
        "total_volume": total_call_vol + total_put_vol,
        "total_oi": total_call_oi + total_put_oi,
        "put_call_ratio": pc_ratio,
        "avg_iv": avg_iv,
        "volume_leader_call": _fmt_contract(vol_call),
        "volume_leader_put": _fmt_contract(vol_put),
        "oi_leader_call": _fmt_contract(oi_call),
        "oi_leader_put": _fmt_contract(oi_put),
        "highest_iv_call": _fmt_contract(iv_call),
        "highest_iv_put": _fmt_contract(iv_put),
        "abnormal_high_iv": abnormal_iv,
    }


# ── Public API ─────────────────────────────────────────────────────────────


def get_options_summary(
    symbol: str, expiry: Optional[int] = None, timeout: float = DEFAULT_TIMEOUT
) -> dict:
    """
    Fetch options data for a single symbol and return a summary.

    Args:
        symbol: Ticker symbol, e.g. "SPY", "AAPL"
        expiry: Optional Unix timestamp for a specific expiration date

    Returns:
        dict with structured options summary, or {"error": "..."} on failure.
    """
    raw = fetch_raw_options(symbol, expiry, timeout)
    if "error" in raw:
        return {"symbol": symbol.upper(), **raw}
    parsed = parse_options(raw)
    if "error" in parsed:
        return {"symbol": symbol.upper(), **parsed}
    return summarize_options(parsed)


def _summarize_raw(raw: dict, symbol: str) -> dict:
    """把单个标的的原始期权链 JSON 解析并汇总成 summary dict。

    与 get_options_summary 的后半段一致，供并发路径复用。
    """
    if "error" in raw:
        return {"symbol": symbol.upper(), **raw}
    parsed = parse_options(raw)
    if "error" in parsed:
        return {"symbol": symbol.upper(), **parsed}
    return summarize_options(parsed)


def _get_options_batch_concurrent(
    symbols: list, expiry: Optional[int], timeout: float, max_concurrency: int
) -> dict:
    """用 pyo3 扩展（tokio + reqwest）并发抓取原始期权链并汇总。"""
    raw_map = us_options_fetch.fetch_raw_options_batch(
        list(symbols), expiry=expiry, timeout=timeout, max_concurrency=max_concurrency
    )
    return {sym: _summarize_raw(raw_map[sym], sym) for sym in symbols if sym in raw_map}


def get_options_batch(
    symbols: list,
    expiry: Optional[int] = None,
    timeout: float = DEFAULT_TIMEOUT,
    delay: float = 0.8,
    max_concurrency: int = 5,
) -> dict:
    """
    Fetch options summaries for multiple symbols.

    优先使用 pyo3 并发扩展（tokio + reqwest）一次抓取全部标的；
    扩展不可用或整体失败时，回退到逐标的串行抓取。

    Args:
        symbols: List of ticker symbols
        expiry: Optional Unix timestamp for specific expiration
        max_concurrency: Max in-flight requests for the concurrent path

    Returns:
        dict mapping symbol -> summary dict
    """
    clean = [s.strip().upper() for s in symbols if s.strip()]
    if not clean:
        return {}

    # ── 优先：pyo3 并发 ──
    if _RUST_FETCH_AVAILABLE:
        try:
            results = _get_options_batch_concurrent(clean, expiry, timeout, max_concurrency)
            # 若并发结果全部失败（如 crumb 认证问题），回退串行重试一次
            if results and not all("error" in r for r in results.values()):
                return results
        except Exception:
            pass

    # ── 回退：串行 ──
    results = {}
    for i, sym in enumerate(clean):
        results[sym] = get_options_summary(sym, expiry, timeout)
        if i < len(clean) - 1:
            time.sleep(delay)
    return results


# ── CLI Entry Point ────────────────────────────────────────────────────────


def main():
    parser = argparse.ArgumentParser(description="Fetch US stock options data from Yahoo Finance")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--symbol", type=str, help="Single ticker symbol (e.g. SPY)")
    group.add_argument(
        "--symbols",
        type=str,
        help="Comma-separated ticker symbols (e.g. SPY,QQQ,AAPL)",
    )
    parser.add_argument(
        "--expiry",
        type=_parse_expiry,
        default=None,
        help="Specific expiration date as YYYY-MM-DD or Unix timestamp",
    )
    parser.add_argument(
        "--raw",
        action="store_true",
        help="Output raw parsed data (all contracts) instead of summary",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TIMEOUT,
        help=f"Per-request timeout in seconds (default: {DEFAULT_TIMEOUT:g})",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=0.8,
        help="Delay between batch symbols in seconds (default: 0.8)",
    )
    parser.add_argument(
        "--indent",
        type=int,
        default=2,
        help="JSON indent level (default: 2, use 0 for compact)",
    )

    args = parser.parse_args()

    if args.timeout <= 0 or args.delay < 0:
        parser.error("--timeout must be positive and --delay cannot be negative")

    indent = args.indent if args.indent > 0 else None

    if args.symbol:
        raw_data = fetch_raw_options(args.symbol, args.expiry, args.timeout)
        if "error" in raw_data:
            print(json.dumps({"symbol": args.symbol.upper(), **raw_data}, indent=indent))
            sys.exit(1)

        if args.raw:
            parsed = parse_options(raw_data)
            print(json.dumps(parsed, indent=indent, ensure_ascii=False))
        else:
            parsed = parse_options(raw_data)
            if "error" in parsed:
                print(
                    json.dumps(
                        {"symbol": args.symbol.upper(), "error": parsed["error"]}, indent=indent
                    )
                )
                sys.exit(1)
            summary = summarize_options(parsed)
            print(json.dumps(summary, indent=indent, ensure_ascii=False))
    else:
        symbols = [s.strip() for s in args.symbols.split(",") if s.strip()]
        if args.raw:
            results = {}
            for i, sym in enumerate(symbols):
                raw_data = fetch_raw_options(sym, args.expiry, args.timeout)
                if "error" in raw_data:
                    results[sym.upper()] = raw_data
                else:
                    results[sym.upper()] = parse_options(raw_data)
                if i < len(symbols) - 1:
                    time.sleep(args.delay)
            print(json.dumps(results, indent=indent, ensure_ascii=False))
        else:
            results = get_options_batch(symbols, args.expiry, args.timeout, args.delay)
            print(json.dumps(results, indent=indent, ensure_ascii=False))
        if results and all("error" in result for result in results.values()):
            sys.exit(1)


if __name__ == "__main__":
    main()
