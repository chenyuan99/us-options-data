"""Local browser dashboard for US options data."""

import argparse
import re
from datetime import datetime, timezone
from threading import Lock

from flask import Flask, jsonify, render_template, request

import options_cli

app = Flask(__name__)
_fetch_lock = Lock()


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/api/health")
def health():
    return jsonify(status="ok")


@app.get("/api/options")
def api_options():
    symbol = request.args.get("symbol", "AAPL").strip().upper()
    if not re.fullmatch(r"[A-Z0-9^][A-Z0-9.\-=^]{0,19}", symbol):
        return jsonify(error="Invalid ticker symbol"), 400
    try:
        expiry = options_cli._parse_expiry(request.args.get("expiry") or None)
    except argparse.ArgumentTypeError as exc:
        return jsonify(error=str(exc)), 400
    # The CLI shares its Yahoo session and crumb within a process.
    with _fetch_lock:
        raw = options_cli.fetch_raw_options(symbol, expiry)
    parsed = options_cli.parse_options(raw)
    if "error" in parsed:
        return jsonify(parsed), 502
    dates = raw["optionChain"]["result"][0].get("expirationDates", [])
    parsed["expiries"] = [{"ts": ts, "label": options_cli._ts_to_date(ts)} for ts in dates]
    parsed["fetched_at_utc"] = datetime.now(timezone.utc).isoformat()
    return jsonify(parsed)


def main():
    parser = argparse.ArgumentParser(description="Launch the local options dashboard")
    parser.add_argument("--port", type=int, default=5917)
    args = parser.parse_args()
    app.run(host="127.0.0.1", port=args.port, debug=False)
