import pytest

pytest.importorskip("flask")

from dashboard import app  # noqa: E402


def test_dashboard_page_and_health():
    with app.test_client() as client:
        assert client.get("/").status_code == 200
        assert client.get("/api/health").get_json() == {"status": "ok"}
        assert client.get("/api/options?symbol=bad/path").status_code == 400
        assert client.get("/api/options?expiry=invalid").status_code == 400


def test_dashboard_chain(monkeypatch):
    raw = {
        "optionChain": {
            "result": [
                {
                    "quote": {"symbol": "SPY"},
                    "expirationDates": [1735689600, 1736294400],
                    "expirationDate": 1735689600,
                    "options": [{"calls": [], "puts": []}],
                }
            ]
        }
    }
    monkeypatch.setattr("options_cli.fetch_raw_options", lambda symbol, expiry: raw)
    with app.test_client() as client:
        response = client.get("/api/options?symbol=spy&expiry=2025-01-01")
        assert response.status_code == 200
        assert len(response.get_json()["expiries"]) == 2
        assert response.get_json()["current_expiry"] == "2025-01-01"


def test_dashboard_upstream_error(monkeypatch):
    monkeypatch.setattr(
        "options_cli.fetch_raw_options", lambda symbol, expiry: {"error": "Unavailable"}
    )
    with app.test_client() as client:
        response = client.get("/api/options")
        assert response.status_code == 502
        assert response.get_json()["error"] == "Unavailable"
