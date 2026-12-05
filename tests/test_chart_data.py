from unittest.mock import MagicMock, Mock

import pytest
import requests

from daily_report import chart_data


def payload():
    return {"chart": {"result": [{"meta": {"symbol": "SPY"}}]}}


def test_native_batch_deduplicates_and_retains_partial_failures(monkeypatch):
    expected = {"SPY": {"1d": payload(), "ytd": {"error": "rate limited"}}}
    native = Mock(return_value=expected)
    monkeypatch.setattr(chart_data, "_native_batch", native)
    python_session = Mock()
    monkeypatch.setattr(chart_data.requests, "Session", python_session)
    assert chart_data.fetch_chart_batch(["spy", " SPY "], ["1d", "ytd", "1d"]) == expected
    native.assert_called_once_with(
        ["SPY"], ["1d", "ytd"], interval="1d", timeout=20.0, max_concurrency=5
    )
    python_session.assert_not_called()
    with pytest.raises(RuntimeError, match="rate limited"):
        chart_data.chart_result(expected, "SPY", "ytd")


@pytest.mark.parametrize("native", [None, Mock(side_effect=RuntimeError("native failed"))])
def test_python_fallback_keeps_per_request_results(monkeypatch, native):
    monkeypatch.setattr(chart_data, "_native_batch", native)
    session = MagicMock()
    response = Mock()
    response.json.return_value = payload()
    session.__enter__.return_value.get.side_effect = [
        response,
        requests.Timeout("timed out"),
    ]
    monkeypatch.setattr(chart_data.requests, "Session", Mock(return_value=session))
    result = chart_data.fetch_chart_batch(["^VIX"], ["1d", "ytd"], delay=0)
    assert result["^VIX"]["1d"] == payload()
    assert "timed out" in result["^VIX"]["ytd"]["error"]
    first = session.__enter__.return_value.get.call_args_list[0]
    assert first.args[0].endswith("%5EVIX")
    assert first.kwargs.get("verify", True) is True


def test_invalid_parameters_do_not_fall_back(monkeypatch):
    native = Mock()
    monkeypatch.setattr(chart_data, "_native_batch", native)
    with pytest.raises(ValueError):
        chart_data.fetch_chart_batch(["SPY"], ["1d"], max_concurrency=0)
    native.assert_not_called()
