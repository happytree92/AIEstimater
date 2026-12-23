"""The stateless internal endpoint takes explicit manual inputs only."""

from fastapi.testclient import TestClient

from tests.conftest import auth_headers, make_app

URL = "/v1/estimates/preview"
LINE = {
    "line_id": "L1",
    "description": "Synthetic",
    "quantity": "2",
    "taxable": True,
    "kind": "part",
}


def test_preview() -> None:
    with TestClient(make_app()) as client:
        body = {"tax_percent": "7.5", "lines": [LINE]}
        assert client.post(URL, json=body).status_code == 401
        result = client.post(URL, json=body, headers=auth_headers())
        assert result.status_code == 200
        assert result.json()["totals"] is None
        priced = client.post(
            URL, headers=auth_headers(), json=body | {"lines": [LINE | {"unit_price": "5"}]}
        )
        assert priced.json()["totals"]["total"] == "10.75"
        assert priced.json()["engine_version"] == "manual-3"


def test_refuse_invalid_rates_and_amount_overflow() -> None:
    with TestClient(make_app()) as client:
        for rate in ["-1", "101", "not-a-rate", 1.2]:
            response = client.post(
                URL, headers=auth_headers(), json={"tax_percent": rate, "lines": [LINE]}
            )
            assert response.status_code == 400
            assert "not-a-rate" not in response.text
        big = {"tax_percent": "0", "lines": [LINE | {"unit_price": "9000000000"}]}
        response = client.post(URL, headers=auth_headers(), json=big)
        assert response.status_code == 400
        assert response.json()["error"]["code"] == "amount_range"
