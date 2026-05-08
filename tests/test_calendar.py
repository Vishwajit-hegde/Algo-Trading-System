from datetime import date

from trading_system.data.calendar import (
    CalendarConfig,
    build_date_tags,
    is_last_thursday,
    load_calendar_config,
)


def test_is_last_thursday() -> None:
    assert is_last_thursday(date(2026, 1, 29))
    assert not is_last_thursday(date(2026, 1, 22))
    assert not is_last_thursday(date(2026, 1, 28))


def test_build_date_tags_sets_regime_flags() -> None:
    dates = [date(2026, 2, 5), date(2026, 2, 12), date(2026, 2, 26)]
    config = CalendarConfig(
        rbi_mpc_days={date(2026, 2, 5)},
        budget_days=set(),
        election_result_days=set(),
    )
    tags = build_date_tags(dates, config)

    first = tags.iloc[0]
    second = tags.iloc[1]
    third = tags.iloc[2]

    assert bool(first["is_rbi_mpc_day"]) is True
    assert first["market_regime"] == "event"

    assert bool(second["is_fo_weekly_expiry"]) is True
    assert bool(second["is_fo_monthly_expiry"]) is False
    assert second["market_regime"] == "expiry"

    assert bool(third["is_fo_monthly_expiry"]) is True


def test_load_calendar_config(tmp_path) -> None:
    cfg_path = tmp_path / "event_calendar.yaml"
    cfg_path.write_text(
        "\n".join(
            [
                "rbi_mpc_days:",
                '  - "2026-01-01"',
                "budget_days:",
                '  - "2026-02-01"',
                "election_result_days:",
                '  - "2026-05-15"',
            ]
        ),
        encoding="utf-8",
    )
    cfg = load_calendar_config(cfg_path)
    assert date(2026, 1, 1) in cfg.rbi_mpc_days
    assert date(2026, 2, 1) in cfg.budget_days
    assert date(2026, 5, 15) in cfg.election_result_days
