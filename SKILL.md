---
name: us-options-data
description: Fetch and summarize US equity and ETF options chains, VIX, indices and daily market quotes from Yahoo Finance. Use for option volume, open interest, put/call ratios, implied volatility, expiration and liquidity checks, daily US market reports, or sector ETF heatmaps. Prefer the bundled tools and their optional Rust acceleration; do not present Yahoo's unofficial feed as guaranteed real-time.
license: MIT
metadata:
  slug: "us-options-data"
  display_name: "美股期权数据查询"
  display_name_en: "US Options Data Fetcher"
  summary: "US options, VIX and daily market data with optional Rust acceleration"
  version: "1.1.0"
  tags: "美股, 期权, VIX, Yahoo Finance, 数据分析"
  homepage: "https://github.com/chenyuan99/us-options-data"
  repository: "https://github.com/chenyuan99/us-options-data"
  agent_created: "true"
---

# US Options Data

Run the bundled tools from this skill's repository root with the active Python interpreter. Resolve paths relative to this file; do not assume an absolute WorkBuddy, Codex, or Python installation path.

## Select the data workflow

| Need | Command or entry point |
|---|---|
| Options summary for one ticker | `python options_cli.py --symbol SPY` |
| Options summaries for several tickers | `python options_cli.py --symbols SPY,QQQ,AAPL,NVDA,TSLA` |
| Specific expiry | Add `--expiry YYYY-MM-DD` (Unix timestamp also accepted); omit for nearest returned expiry |
| Contract-level options data | Add `--raw` only if needed |
| VIX quote and recent closes | `python fetch_vix.py` (add `--compact` for a one-line summary) |
| Daily report: four major indices | `python daily_report/fetch_indices_1d.py` |
| Daily report: predefined index, tech and sector universe | `python daily_report/fetch_yf_quotes_v3.py` |
| Sector ETF heatmap | `python daily_report/build_yf_sector_heatmap.py` |

For custom chart symbols or ranges, use `daily_report.chart_data.fetch_chart_batch`, which returns `{symbol: {range: raw_chart_or_error}}` and automatically selects the available backend. Use `chart_result(batch, symbol, range)` from the same module to extract the first chart result or surface an error. Do not use the options endpoint if only quotes are needed.

For interactive contract exploration, use the optional local browser dashboard (`python -m dashboard` after installing `.[dashboard]`). For static daily report archives and heatmap reuse, see [daily_report/README.md](daily_report/README.md). Read [references/output-fields.md](references/output-fields.md) when exact option summary fields are needed.

## Prefer the automatic Rust fast path

- Batch options summaries (`--symbols`, without `--raw`) automatically use `us_options_fetch.fetch_raw_options_batch` when the extension is installed. The default native maximum is five concurrent requests. Single-symbol and raw options CLI calls remain Python paths.
- VIX prefers native `fetch_chart`. Index, quote and heatmap scripts prefer native `fetch_chart_batch` with five concurrent requests. Do not start one Python process per ticker or independently refetch data already obtained for the report.
- Native fetching is optional. Older wheels, missing imports or native failures can trigger Python fallback; do not claim a native backend actually ran solely because an import succeeded. `--delay` on the options CLI controls the sequential path, not native concurrency; programmatic `get_options_batch(..., max_concurrency=5)` allows tuning it.
- If acceleration or installation is relevant, check the **same interpreter** used for the task:

  ```bash
  python -c "import us_options_fetch as m; print({n: hasattr(m,n) for n in ('fetch_raw_options_batch','fetch_chart','fetch_chart_batch')})"
  ```

  Missing functions are expected with older wheels; continue using the Python fallback. If the user wants the native extension installed or upgraded, follow [rust_fetch/README.md](rust_fetch/README.md), using the same supported Python interpreter. Do not install or rebuild just to complete routine data retrieval.

## Check the result before interpreting

- For options, inspect each symbol's `error` and optional `error_code` / `retryable`. Check `current_expiry`, `fetched_at_utc`, `underlying_market_time_utc`, and missing/zero volume or open interest. Retrieval time is not market quote time.
- For VIX, inspect `market_time` (UTC), `price`, `prev_close`, `change_pct` and `recent_closes`. A missing market timestamp is unknown freshness. VIX is an index of expected volatility, not a buy/sell signal.
- For daily quotes, inspect each symbol's errors, `last_date` and `fresh` where supplied. The freshness comparison uses the current New York date, not an exchange holiday calendar. A non-fresh result may be expected outside trading days; report its actual session date rather than relabeling it as today's close.
- Preserve successful symbols and report missing ones separately; never treat failed fetches as zero or flat movement. The heatmap intentionally fails on incomplete ETF quotes. Avoid retrying a whole successful batch to recover one failure.
- For transient errors, retry only the needed data once after a reasonable delay if appropriate; respect HTTP 429 and do not increase concurrency to work around rate limiting. If auth or repeated upstream failures persist, explain the unavailable data instead of fabricating or silently substituting values.

## Interpretation guardrails

- Treat `put_call_ratio` as the selected expiry's volume ratio, not a universal sentiment signal. Compare with the symbol's own history if available.
- Treat `avg_iv` as a simple cross-contract average, not ATM IV, a volatility index, or a term-structure measure. Illiquid or far-out-of-the-money contracts can distort it.
- Treat `abnormal_high_iv` as a screening list, not proof of informed activity. Check liquidity, bid/ask spread, moneyness and events.
- Do not infer Greeks are available: zero values may mean unavailable. Label Yahoo Finance as an unofficial, best-effort source, state the applicable expiry/session and timestamps, and do not use it as the sole trading-decision source.

The optional Polars summary implementation (`summarize_polars.py`) is a comparison/learning aid; the default aggregation remains in `options_cli.py`.
