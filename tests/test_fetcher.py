from datetime import datetime

import pytest

from trading_system.data.fetcher import SmartAPIDataFetcher, normalize_smartapi_interval


class _FakeSmartConnect:
    def getCandleData(self, payload):
        assert payload["exchange"] == "NSE"
        return {
            "data": [
                ["2026-01-01 09:20", "100", "102", "99", "101", "1500"],
                ["2026-01-01 09:15", "99", "101", "98", "100", "1000"],
            ]
        }


def test_normalize_smartapi_interval_aliases() -> None:
    assert normalize_smartapi_interval("5min") == "FIVE_MINUTE"
    assert normalize_smartapi_interval("FIVE_MINUTE") == "FIVE_MINUTE"
    assert normalize_smartapi_interval("1d") == "ONE_DAY"


def test_normalize_smartapi_interval_unknown() -> None:
    with pytest.raises(ValueError, match="Unsupported candle interval"):
        normalize_smartapi_interval("2h")


def test_get_historical_candles_maps_interval_alias() -> None:
    captured: dict = {}

    class _Capture(_FakeSmartConnect):
        def getCandleData(self, payload):
            captured.update(payload)
            return {"data": []}

    SmartAPIDataFetcher(_Capture()).get_historical_candles(
        exchange="NSE",
        symboltoken=2885,
        interval="5min",
        from_dt=datetime(2026, 1, 1, 9, 15),
        to_dt=datetime(2026, 1, 1, 15, 30),
    )
    assert captured["interval"] == "FIVE_MINUTE"
    assert captured["symboltoken"] == "2885"


def test_get_historical_candles_sorts_and_casts() -> None:
    fetcher = SmartAPIDataFetcher(_FakeSmartConnect())
    out = fetcher.get_historical_candles(
        exchange="NSE",
        symboltoken="12345",
        interval="FIVE_MINUTE",
        from_dt=datetime(2026, 1, 1, 9, 15),
        to_dt=datetime(2026, 1, 1, 15, 30),
    )
    assert len(out) == 2
    assert float(out.iloc[0]["open"]) == 99.0
    assert int(out.iloc[1]["volume"]) == 1500
