from unittest.mock import Mock

import fetch_vix


def chart():
    return {
        "chart": {
            "result": [
                {
                    "meta": {"regularMarketPrice": 21.5, "regularMarketTime": 1735689600},
                    "timestamp": [1735603200, 1735689600],
                    "indicators": {"quote": [{"close": [20.0, 21.5]}]},
                }
            ]
        }
    }


def test_rust_chart_preferred(monkeypatch):
    rust = Mock(return_value=chart())
    http = Mock()
    monkeypatch.setattr(fetch_vix, "_rust_fetch_chart", rust)
    monkeypatch.setattr(fetch_vix.requests, "get", http)
    result = fetch_vix.fetch_vix()
    rust.assert_called_once_with("^VIX", range="10d", interval="1d", timeout=20.0)
    http.assert_not_called()
    assert result["price"] == 21.5
    assert result["change_pct"] == 7.5


def test_python_fallback(monkeypatch):
    monkeypatch.setattr(fetch_vix, "_rust_fetch_chart", Mock(return_value={"error": "timeout"}))
    response = Mock()
    response.json.return_value = chart()
    http = Mock(return_value=response)
    monkeypatch.setattr(fetch_vix.requests, "get", http)
    assert fetch_vix.fetch_vix()["price"] == 21.5
    response.raise_for_status.assert_called_once()
    assert http.call_args.kwargs.get("verify", True) is True


def test_missing_extension(monkeypatch):
    monkeypatch.setattr(fetch_vix, "_rust_fetch_chart", None)
    response = Mock()
    response.json.return_value = chart()
    monkeypatch.setattr(fetch_vix.requests, "get", Mock(return_value=response))
    assert fetch_vix.fetch_vix()["prev_close"] == 20.0
