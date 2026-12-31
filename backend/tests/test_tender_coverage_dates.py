from datetime import date, datetime, timedelta, timezone

import pytest
from app.services.delivery.market_intelligence import (
    _date_in_window,
    _extract_date,
    _window,
)


@pytest.mark.parametrize(
    "raw,label,included",
    [
        ("2024年中标成交", "2024", True),
        ("2023年中标", "2023", True),
        ("2022年中标", "2022", False),
        ("2023年12月", "2023-12", True),
        ("2023-11", "2023-11", False),
        ("2023年12月30日", "2023-12-30", False),
        ("2023/12/31", "2023-12-31", True),
        ("20240229", "2024-02-29", True),
        ("2026.12.31", "2026-12-31", True),
        ("2027-01-01", "2027-01-01", False),
        ("2025年2月29日", "", True),
        ("编号12024022913", "", True),
    ],
)
def test_partial_tender_date_intersects_report_window(raw, label, included):
    start, end = _window(datetime(2026, 12, 31, 15, tzinfo=timezone.utc))
    assert (start, end) == (date(2023, 12, 31), date(2026, 12, 31))
    assert _extract_date(raw) == label
    assert _date_in_window(raw, start=start, end=end) is included


def test_market_window_uses_calendar_years_and_utc_for_archived_reports():
    earlier = datetime(2024, 3, 1, 1, tzinfo=timezone(timedelta(hours=8)))
    assert _window(earlier) == (date(2021, 2, 28), date(2024, 2, 29))
    naive = datetime(2024, 2, 29)  # noqa: DTZ001 - legacy archive had no offset
    assert _window(naive) == _window(earlier)
