from datetime import datetime, timedelta

import pandas as pd

from trading_system.data.auditor import DataQualityAuditor


def _build_day(day: datetime, bars: int = 75, start_price: float = 100.0) -> pd.DataFrame:
    rows = []
    ts = datetime(day.year, day.month, day.day, 9, 15)
    price = start_price
    for _ in range(bars):
        rows.append(
            {
                "ts": ts,
                "open": price,
                "high": price + 0.5,
                "low": price - 0.5,
                "close": price + 0.1,
                "volume": 1000,
            }
        )
        price += 0.1
        ts += timedelta(minutes=5)
    return pd.DataFrame(rows)


def test_audit_passes_clean_data() -> None:
    auditor = DataQualityAuditor()
    day1 = _build_day(datetime(2026, 1, 1))
    day2 = _build_day(datetime(2026, 1, 2), start_price=108.0)
    df = pd.concat([day1, day2], ignore_index=True)

    report = auditor.audit(df, symbol="RELIANCE")

    assert report.excluded is False
    assert report.session_completeness_pct == 100.0
    assert report.checks["no_outside_hours_bars"] is True
    assert report.checks["no_flat_runs"] is True


def test_audit_excludes_incomplete_sessions() -> None:
    auditor = DataQualityAuditor()
    day1 = _build_day(datetime(2026, 1, 1))
    day2 = _build_day(datetime(2026, 1, 2), bars=30, start_price=105.0)
    df = pd.concat([day1, day2], ignore_index=True)

    report = auditor.audit(df, symbol="TCS")

    assert report.excluded is True
    assert "session_completeness_below_95" in report.exclusion_reasons


def test_audit_flags_possible_unadjusted_jump() -> None:
    auditor = DataQualityAuditor()
    day1 = _build_day(datetime(2026, 1, 1), start_price=100.0)
    day2 = _build_day(datetime(2026, 1, 2), start_price=140.0)
    df = pd.concat([day1, day2], ignore_index=True)

    report = auditor.audit(df, symbol="INFY")

    assert report.has_unadjusted_jump is True
    assert "possible_unadjusted_corporate_action" in report.exclusion_reasons


def test_audit_bhavcopy_reconciliation() -> None:
    auditor = DataQualityAuditor()
    day = _build_day(datetime(2026, 1, 1), start_price=100.0)
    day_close = float(day.iloc[-1]["close"])
    bhavcopy = pd.DataFrame(
        [
            {
                "symbol": "SBIN",
                "date": datetime(2026, 1, 1),
                "official_close": day_close,
            }
        ]
    )

    report = auditor.audit(day, symbol="SBIN", bhavcopy=bhavcopy)
    assert report.checks["bhavcopy_close_match"] is True


def test_audit_15min_completeness_uses_interval_expectation() -> None:
    auditor = DataQualityAuditor()
    rows = []
    ts = datetime(2026, 1, 1, 9, 15)
    price = 100.0
    for _ in range(25):
        rows.append(
            {
                "ts": ts,
                "open": price,
                "high": price + 0.5,
                "low": price - 0.5,
                "close": price + 0.1,
                "volume": 1000,
            }
        )
        price += 0.1
        ts += timedelta(minutes=15)
    df = pd.DataFrame(rows)

    report = auditor.audit(df, symbol="RELIANCE", interval="15min")
    assert report.excluded is False
    assert report.session_completeness_pct == 100.0
