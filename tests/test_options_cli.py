import argparse

import pytest

import options_cli


def sample_response():
    return {
        "optionChain": {
            "result": [
                {
                    "expirationDates": [1735689600],
                    "expirationDate": 1735689600,
                    "quote": {
                        "symbol": "SPY",
                        "regularMarketPrice": 500.25,
                        "regularMarketChangePercent": 0.5,
                        "regularMarketTime": 1735689600,
                    },
                    "options": [
                        {
                            "calls": [
                                {
                                    "strike": 500,
                                    "expiration": 1735689600,
                                    "volume": 100,
                                    "openInterest": 200,
                                    "impliedVolatility": 0.2,
                                    "lastPrice": 5,
                                }
                            ],
                            "puts": [
                                {
                                    "strike": 495,
                                    "expiration": 1735689600,
                                    "volume": 50,
                                    "openInterest": 150,
                                    "impliedVolatility": 0.3,
                                    "lastPrice": 3,
                                }
                            ],
                        }
                    ],
                }
            ],
            "error": None,
        }
    }


def test_parse_and_summarize_preserves_existing_fields_and_adds_freshness():
    result = options_cli.summarize_options(options_cli.parse_options(sample_response()))
    assert result["symbol"] == "SPY"
    assert result["put_call_ratio"] == 0.5
    assert result["avg_iv"] == 25.0
    assert result["total_oi"] == 350
    assert result["data_source"] == "Yahoo Finance"
    assert result["fetched_at_utc"].endswith("Z")
    assert result["underlying_market_time_utc"] == "2025-01-01T00:00:00Z"


@pytest.mark.parametrize(
    ("value", "expected"),
    [("1735689600", 1735689600), ("2025-01-01", 1735689600)],
)
def test_parse_expiry_accepts_timestamp_and_iso_date(value, expected):
    assert options_cli._parse_expiry(value) == expected


def test_parse_expiry_rejects_invalid_value():
    with pytest.raises(argparse.ArgumentTypeError):
        options_cli._parse_expiry("next-friday")


def test_upstream_error_is_preserved():
    raw = {
        "optionChain": {
            "result": [],
            "error": {"description": "No options found for the given symbol"},
        }
    }
    result = options_cli.parse_options(raw)
    assert result["error_code"] == "symbol_or_expiry_not_found"
    assert result["error"] == "No options found for the given symbol"


def test_empty_response_is_classified():
    assert options_cli.parse_options({})["error_code"] == "invalid_response"


def test_current_expiry_falls_back_to_contract_timestamp():
    raw = sample_response()
    del raw["optionChain"]["result"][0]["expirationDate"]
    assert options_cli.parse_options(raw)["current_expiry"] == "2025-01-01"


def test_batch_normalizes_symbols_without_sleep(monkeypatch):
    monkeypatch.setattr(
        options_cli, "get_options_summary", lambda symbol, expiry, timeout: {"symbol": symbol}
    )
    assert options_cli.get_options_batch([" spy ", "aapl"], delay=0) == {
        "SPY": {"symbol": "SPY"},
        "AAPL": {"symbol": "AAPL"},
    }
