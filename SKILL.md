---
name: us-options-data
description: Fetch current US equity and ETF options chains from Yahoo Finance and return structured JSON summaries or contract-level data. Use when Codex needs option volume, open interest, put/call ratios, implied volatility, expiration selection, liquidity checks, or options-market context for one or more US tickers. Do not present the unofficial Yahoo Finance feed as guaranteed real-time or use it as the sole source for trading decisions.
---

# US Options Data

Use the bundled `options_cli.py` script. Resolve its path relative to this file and invoke it with the active Python interpreter; never assume a user-specific Python or skill-installation path.

## Workflow

1. Confirm the requested ticker symbols and expiration. If no expiration is given, use the nearest expiration returned by Yahoo Finance.
2. Run one command:

   ```bash
   python options_cli.py --symbol SPY
   python options_cli.py --symbols SPY,QQQ,AAPL --delay 1
   python options_cli.py --symbol SPY --expiry 2026-09-18
   python options_cli.py --symbol SPY --raw
   ```

3. Inspect the JSON for `error`, `error_code`, and `retryable` before analyzing it. Retry a retryable error once with a larger `--timeout`; do not loop indefinitely.
4. Check `fetched_at_utc`, the requested `current_expiry`, and whether volume/open-interest values are nonzero before drawing conclusions.
5. State the expiration and retrieval time in the answer. Label Yahoo Finance as the source and note that it is an unofficial, best-effort feed.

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

Read [references/output-fields.md](references/output-fields.md) only when exact field definitions or schema details are needed.
