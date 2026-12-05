import pytest

import options_cli

polars = pytest.importorskip("polars")

from summarize_polars import summarize_options_polars  # noqa: E402


def _rich_sample():
    """构造一个含多合约、含异常 IV、含 IV=0 的样本，覆盖关键边界。"""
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
                                },
                                {
                                    "strike": 510,
                                    "expiration": 1735689600,
                                    "volume": 30,
                                    "openInterest": 40,
                                    "impliedVolatility": 0.8,
                                    "lastPrice": 1,
                                },
                                {
                                    "strike": 520,
                                    "expiration": 1735689600,
                                    "volume": 10,
                                    "openInterest": 5,
                                    "impliedVolatility": 0.0,
                                    "lastPrice": 0.1,
                                },
                            ],
                            "puts": [
                                {
                                    "strike": 495,
                                    "expiration": 1735689600,
                                    "volume": 50,
                                    "openInterest": 150,
                                    "impliedVolatility": 0.3,
                                    "lastPrice": 3,
                                },
                                {
                                    "strike": 490,
                                    "expiration": 1735689600,
                                    "volume": 20,
                                    "openInterest": 30,
                                    "impliedVolatility": 1.2,
                                    "lastPrice": 0.5,
                                },
                            ],
                        }
                    ],
                }
            ],
            "error": None,
        }
    }


def _strip_freshness(d):
    return {k: v for k, v in d.items() if k != "fetched_at_utc"}


def test_polars_summary_matches_original():
    parsed = options_cli.parse_options(_rich_sample())
    orig = options_cli.summarize_options(parsed)
    polars_result = summarize_options_polars(parsed)

    assert _strip_freshness(orig) == _strip_freshness(polars_result)


def test_polars_summary_field_values():
    parsed = options_cli.parse_options(_rich_sample())
    result = summarize_options_polars(parsed)

    assert result["put_call_ratio"] == 0.5
    assert result["avg_iv"] == 62.5
    assert result["total_volume"] == 210
    assert result["total_oi"] == 425
    assert result["volume_leader_call"]["strike"] == 500
    assert result["highest_iv_put"]["strike"] == 490


def test_polars_summary_handles_error_passthrough():
    err = {"error": "boom", "error_code": "x", "retryable": False}
    assert summarize_options_polars(err) == err


def test_polars_summary_handles_empty_contracts():
    parsed = options_cli.parse_options(_rich_sample())
    parsed["calls"] = []
    parsed["puts"] = []
    result = summarize_options_polars(parsed)

    assert result["total_volume"] == 0
    assert result["total_oi"] == 0
    assert result["put_call_ratio"] is None
    assert result["avg_iv"] == 0
    assert result["volume_leader_call"] is None
    assert result["abnormal_high_iv"] == []
