---
name: us-options-data
slug: us-options-data
display_name: "美股期权数据查询"
display_name_en: "US Options Data Fetcher"
description: Fetch current US equity and ETF options chains and the fresh VIX index from Yahoo Finance and return structured JSON summaries or contract-level data. Use when the agent needs option volume, open interest, put/call ratios, implied volatility, expiration selection, liquidity checks, the VIX fear index, or options-market context for one or more US tickers. Do not present the unofficial Yahoo Finance feed as guaranteed real-time or use it as the sole source for trading decisions.
summary: Fetch US options chains and fresh VIX from Yahoo Finance as structured JSON (put/call ratio, volume/OI, avg IV, abnormal-IV contracts, VIX quote).
version: 1.1.0
tags: [美股, 期权, VIX, Yahoo Finance, 数据分析]
license: MIT
homepage: https://github.com/chenyuan99/us-options-data
repository: https://github.com/chenyuan99/us-options-data
agent_created: true
---

# US Options Data

Use the bundled `options_cli.py` script for option chains and `fetch_vix.py` for the fresh VIX index. Resolve script paths relative to this file and invoke them with the active Python interpreter; never assume a user-specific Python or skill-installation path.

## Workflow

1. Confirm the requested ticker symbols and expiration. If no expiration is given, use the nearest expiration returned by Yahoo Finance.
2. Run one command:

   ```bash
   python options_cli.py --symbol SPY
   python options_cli.py --symbols SPY,QQQ,AAPL --delay 1
   python options_cli.py --symbol SPY --expiry 2026-09-18
   python options_cli.py --symbol SPY --raw
   python fetch_vix.py            # JSON output
   python fetch_vix.py --compact # single-line summary
   ```

3. Inspect the JSON for `error`, `error_code`, and `retryable` before analyzing it. Retry a retryable error once with a larger `--timeout`; do not loop indefinitely.
4. Check `fetched_at_utc`, the requested `current_expiry`, and whether volume/open-interest values are nonzero before drawing conclusions.
5. State the expiration and retrieval time in the answer. Label Yahoo Finance as the source and note that it is an unofficial, best-effort feed.

## fetch_vix.py — fresh VIX index

Fetches real-time `^VIX` (price, prev close, change, change %, market time, and the last 6 daily closes) via the Yahoo Finance chart API. Pure stdlib (`urllib`/`ssl`/`json`); no third-party dependencies.

Output fields:

| Field | Type | Description |
|-------|------|-------------|
| `price` | float | Latest VIX value |
| `prev_close` | float | Previous close (from the daily series) |
| `change` / `change_pct` | float | Change / change percent |
| `market_time` | string | Data timestamp (UTC) |
| `recent_closes` | array | Last 6 daily closes |

Interpretation reference:

- **< 15**: calm market, high risk appetite
- **15–20**: normal range
- **20–30**: elevated volatility, watch for pullbacks
- **> 30**: panic territory, often accompanies sharp selloffs

> Prefer this script over quote-MCP `usVIX` codes (e.g. Tencent westock's VIX feed has long returned stale timestamps in practice).

## Interpretation guardrails

- Treat `put_call_ratio` as same-chain volume ratio, not a universal sentiment signal. Compare it with the symbol's own history when available.
- Treat `avg_iv` as a simple cross-contract average. It is not an index-like volatility measure and can be distorted by illiquid or far-out-of-the-money contracts.
- Treat `abnormal_high_iv` as a screening list, not proof of unusual informed activity. Check volume, open interest, bid/ask spread, moneyness, and corporate events.
- Do not claim data is live. Yahoo may return delayed or stale quote and contract fields, especially outside market hours.
- Do not infer Greeks are available: Yahoo usually omits them, so zero values can mean unavailable rather than true zero.

## Failure handling

- For `rate_limited`, `upstream_unavailable`, `timeout`, or `network_error`, retry once after a short delay and increase `--timeout` if appropriate.
- For `symbol_or_expiry_not_found`, verify the ticker and ensure the expiration is one Yahoo lists for that symbol.
- For `auth_failed` or repeated upstream failures, report that the source is unavailable; do not fabricate or silently substitute values.
- In batch mode, preserve successful symbols and identify failed symbols separately.
- If `fetch_vix.py` fails, skip the VIX section and continue with the rest of the task rather than blocking on it.

Read [references/output-fields.md](references/output-fields.md) only when exact field definitions or schema details are needed.

## polars 对照实现（可选）

仓库另提供 `summarize_polars.py`，用 polars 向量化重写了 `summarize_options` 的聚合逻辑，输出字段完全一致，仅作为学习 polars 的对照参考。它不是默认路径：默认仍走 `options_cli.py`（仅依赖 `requests`）。需要时安装 `pip install -e ".[polars]"` 后，`from summarize_polars import summarize_options_polars` 即可调用。
