from __future__ import annotations

from datetime import datetime

import pandas as pd

from trading_system.data.incremental import compute_fetch_window


def test_compute_fetch_window_already_ingested() -> None:
    start, end, mode = compute_fetch_window(
        min_existing=pd.Timestamp("2026-01-01 09:15"),
        max_existing=pd.Timestamp("2026-01-31 15:30"),
        from_dt=datetime(2026, 1, 1, 9, 15),
        to_dt=datetime(2026, 1, 31, 15, 30),
        interval="5min",
    )
    assert start is None
    assert end is None
    assert mode == "already_ingested"


def test_compute_fetch_window_tail_only() -> None:
    start, end, mode = compute_fetch_window(
        min_existing=pd.Timestamp("2026-01-01 09:15"),
        max_existing=pd.Timestamp("2026-01-10 15:25"),
        from_dt=datetime(2026, 1, 1, 9, 15),
        to_dt=datetime(2026, 1, 10, 15, 35),
        interval="5min",
    )
    assert start == datetime(2026, 1, 10, 15, 30)
    assert end == datetime(2026, 1, 10, 15, 35)
    assert mode == "tail_only"


def test_compute_fetch_window_head_only() -> None:
    start, end, mode = compute_fetch_window(
        min_existing=pd.Timestamp("2026-01-02 09:20"),
        max_existing=pd.Timestamp("2026-01-10 15:30"),
        from_dt=datetime(2026, 1, 2, 9, 15),
        to_dt=datetime(2026, 1, 10, 15, 30),
        interval="5min",
    )
    assert start == datetime(2026, 1, 2, 9, 15)
    assert end == datetime(2026, 1, 2, 9, 15)
    assert mode == "head_only"
