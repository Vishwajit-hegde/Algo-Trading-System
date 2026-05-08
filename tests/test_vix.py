from datetime import date

from trading_system.data.vix import NSEIndiaVIXClient, classify_vix_regime


def test_classify_vix_regime_boundaries() -> None:
    assert classify_vix_regime(12.99) == "low"
    assert classify_vix_regime(13.0) == "normal"
    assert classify_vix_regime(17.99) == "normal"
    assert classify_vix_regime(18.0) == "elevated"
    assert classify_vix_regime(24.99) == "elevated"
    assert classify_vix_regime(25.0) == "extreme"


def test_vix_payload_normalization() -> None:
    client = NSEIndiaVIXClient()
    payload = {
        "data": [
            {
                "CH_TIMESTAMP": "01-01-2026",
                "CH_OPENING_VALUE": "12.0",
                "CH_HIGH_VALUE": "14.0",
                "CH_LOW_VALUE": "11.8",
                "CH_CLOSING_VALUE": "13.2",
            }
        ]
    }
    out = client._normalize(payload)
    assert len(out) == 1
    assert out.iloc[0]["regime"] == "normal"


def test_vix_fetch_retries_on_503_and_succeeds() -> None:
    class _FakeResponse:
        def __init__(self, status_code: int, payload: dict | None = None, text: str = "") -> None:
            self.status_code = status_code
            self._payload = payload or {}
            self.text = text

        def json(self) -> dict:
            return self._payload

    class _FakeSession:
        def __init__(self) -> None:
            self.headers = {}
            self.api_calls = 0

        def get(self, url: str, params=None, timeout: int = 30):  # noqa: ANN001
            if "nseindia.com/" in url and "api/" not in url:
                return _FakeResponse(200, {})
            self.api_calls += 1
            if self.api_calls == 1:
                return _FakeResponse(503, text="service unavailable")
            return _FakeResponse(
                200,
                {
                    "data": [
                        {
                            "CH_TIMESTAMP": "02-01-2026",
                            "CH_OPENING_VALUE": "14.0",
                            "CH_HIGH_VALUE": "15.0",
                            "CH_LOW_VALUE": "13.5",
                            "CH_CLOSING_VALUE": "14.2",
                        }
                    ]
                },
            )

    client = NSEIndiaVIXClient(max_attempts=2, retry_delay_seconds=0)
    client.session = _FakeSession()

    out = client.fetch(date(2026, 1, 2), date(2026, 1, 2))
    assert len(out) == 1
    assert out.iloc[0]["vix_close"] == 14.2
