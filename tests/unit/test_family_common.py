"""Unit tests for the shared family / outdoors helpers (offline, no fixtures)."""
from datetime import date, datetime

import pytest

from src.scrapers.family_common import (
    PROMO_RE, la_naive_from_iso, span, too_long,
)


@pytest.mark.unit
def test_multi_day_run_is_date_only_through_its_last_day():
    start, end = span(date(2026, 12, 5), date(2026, 12, 13), (10, 0), (14, 0))
    assert start == datetime(2026, 12, 5, 0, 0)
    assert end == datetime(2026, 12, 13, 23, 59)


@pytest.mark.unit
def test_single_day_keeps_its_clock_or_is_date_only():
    assert span(date(2026, 12, 5), None, (10, 0), (12, 30)) == (
        datetime(2026, 12, 5, 10, 0), datetime(2026, 12, 5, 12, 30))
    assert span(date(2026, 12, 5), date(2026, 12, 5)) == (datetime(2026, 12, 5), None)
    # An end clock before the start is not an end.
    assert span(date(2026, 12, 5), None, (22, 0), (1, 0))[1] is None


@pytest.mark.unit
def test_iso_instant_converts_to_naive_la_time_across_dst():
    assert la_naive_from_iso('2026-12-12T05:00:00.000Z') == datetime(2026, 12, 11, 21, 0)
    assert la_naive_from_iso('2026-07-12T05:00:00.000Z') == datetime(2026, 7, 11, 22, 0)
    assert la_naive_from_iso('not a date') is None


@pytest.mark.unit
def test_too_long_and_promo():
    assert too_long(date(2026, 1, 1), date(2026, 12, 1))
    assert not too_long(date(2026, 11, 1), date(2026, 12, 1))
    assert not too_long(date(2026, 11, 1), None)
    for title in ("Dr. Martens' Grand Re-opening Celebration", 'Holiday Hours', 'Black Friday Sale'):
        assert PROMO_RE.search(title)
    assert not PROMO_RE.search('Christmas Tree Lighting')
