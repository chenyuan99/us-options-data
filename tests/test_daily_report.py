import importlib.util
import json
import os
import subprocess
import sys
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
REPORT_DIR = ROOT / "daily_report"


def load_script(name):
    spec = importlib.util.spec_from_file_location(
        "daily_report." + name, REPORT_DIR / (name + ".py")
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_heatmap_resolves_checkout_cli_and_preserves_flat_quote(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    heatmap = load_script("build_yf_sector_heatmap")
    assert Path(heatmap.OPTIONS_CLI) == ROOT / "options_cli.py"
    raw = {
        code: {"underlying_price": 100, "underlying_change_pct": 0} for _, code in heatmap.ETF_LIST
    }
    assert heatmap.extract_quotes(raw)["XLK"]["change_pct"] == 0


@pytest.mark.parametrize("bad_quote", [{"error": "timeout"}, {}, {"underlying_price": 100}, None])
def test_heatmap_rejects_unavailable_quote(bad_quote):
    heatmap = load_script("build_yf_sector_heatmap")
    raw = {
        code: {"underlying_price": 100, "underlying_change_pct": 1} for _, code in heatmap.ETF_LIST
    }
    raw["XLK"] = bad_quote
    with pytest.raises(ValueError, match="XLK"):
        heatmap.extract_quotes(raw)


def test_quote_freshness_uses_market_date_at_runtime(monkeypatch, capsys):
    quotes = load_script("fetch_yf_quotes_v3")
    stamp = datetime(2026, 12, 4, 1, tzinfo=timezone.utc).timestamp()
    previous = datetime(2026, 12, 2, 21, tzinfo=timezone.utc).timestamp()
    assert quotes.market_date(stamp) == date(2026, 12, 3)
    actual_market_date = quotes.market_date
    monkeypatch.setattr(
        quotes,
        "market_date",
        lambda ts=None: date(2026, 12, 3) if ts is None else actual_market_date(ts),
    )
    monkeypatch.setattr(quotes, "SYMBOLS", [("SPY", "SPY", "sector")])
    payload = {
        "timestamp": [previous, stamp],
        "indicators": {"quote": [{"close": [100, 101]}]},
    }
    response = {"chart": {"result": [payload]}}
    monkeypatch.setattr(
        quotes,
        "fetch_chart_batch",
        lambda *args, **kwargs: {"SPY": {"5d": response, "ytd": response}},
    )
    quotes.main()
    result = json.loads(capsys.readouterr().out)
    assert result["SPY"]["fresh"] is True
    assert result["SPY"]["last_date"] == "2026-12-03"


def test_index_batch_preserves_individual_errors(monkeypatch, capsys):
    indices = load_script("fetch_indices_1d")
    monkeypatch.setattr(indices, "SYMBOLS", [("SPY", "SPY"), ("QQQ", "QQQ")])
    response = {
        "chart": {
            "result": [
                {
                    "meta": {"regularMarketPrice": 101, "previousClose": 100},
                    "indicators": {"quote": [{"close": [100, 101]}]},
                }
            ]
        }
    }

    def batch(symbols, ranges, **kwargs):
        assert symbols == ["SPY", "QQQ"]
        assert ranges == ["1d", "ytd"]
        return {
            "SPY": {"1d": response, "ytd": response},
            "QQQ": {"1d": {"error": "timeout"}, "ytd": response},
        }

    monkeypatch.setattr(indices, "fetch_chart_batch", batch)
    indices.main()
    result = json.loads(capsys.readouterr().out)
    assert result["SPY"]["change_pct"] == 1
    assert "timeout" in result["QQQ"]["error"]


def test_heatmap_uses_chart_quotes(monkeypatch):
    heatmap = load_script("build_yf_sector_heatmap")
    monkeypatch.setattr(heatmap, "ETF_LIST", [("科技", "XLK")])
    response = {
        "chart": {
            "result": [
                {
                    "meta": {
                        "regularMarketPrice": 105,
                        "previousClose": 100,
                        "regularMarketTime": 1735689600,
                    }
                }
            ]
        }
    }

    def batch(symbols, ranges, **kwargs):
        assert (symbols, ranges) == (["XLK"], ["1d"])
        return {"XLK": {"1d": response}}

    monkeypatch.setattr(heatmap, "fetch_chart_batch", batch)
    assert heatmap.extract_quotes(heatmap.fetch_via_chart())["XLK"]["change_pct"] == 5


def test_daily_vix_delegates_to_canonical_fetcher(monkeypatch):
    vix = load_script("fetch_vix")

    def run(path, **kwargs):
        assert Path(path) == ROOT / "fetch_vix.py"
        return {"fetch_vix": lambda: {"symbol": "^VIX"}}

    monkeypatch.setattr(vix.runpy, "run_path", run)
    assert vix.fetch_vix() == {"symbol": "^VIX"}


@pytest.mark.parametrize(("record_count", "vix_count"), [(2, 0), (2, 1), (1, 1), (2, 2)])
def test_dashboard_renders_sparse_vix(tmp_path, record_count, vix_count):
    records = []
    for i in range(record_count):
        day = f"2026-12-0{i + 1}"
        idx = {key: {"price": 100 + i, "pct": 1} for key in ("spx", "dji", "ixic", "ndx")}
        if i < vix_count:
            idx["vix"] = {"price": 21.0 + i, "pct": 0}
        records.append(
            {
                "date": day,
                "date_num": day.replace("-", ""),
                "file": f"report-{i}.html",
                "headline": "Daily report",
                "idx": idx,
                "tech": {},
                "etf": {},
            }
        )
    (tmp_path / "dashboard_data.json").write_text(json.dumps(records), encoding="utf-8")
    archive = tmp_path / "email_archive"
    archive.mkdir()
    subprocess.run(
        [sys.executable, str(REPORT_DIR / "build_dashboard.py")],
        env={**os.environ, "REPORT_WS": str(tmp_path), "PYTHONIOENCODING": "utf-8"},
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    html = (archive / "index.html").read_text(encoding="utf-8")
    if vix_count == 0:
        assert "暂无 VIX 数据" in html
    else:
        assert "VIX 21.00</title>" in html
