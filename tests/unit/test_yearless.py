"""Unit tests for the shared year-less date/time helper (src/scrapers/yearless.py)."""
from datetime import date, time

import pytest

from src.scrapers.yearless import parse_time_range, parse_yearless_date, resolve_yearless

TODAY = date(2026, 12, 1)  # a Tuesday


@pytest.mark.unit
def test_resolves_to_next_occurrence_including_yesterday():
    assert resolve_yearless(12, 4, TODAY) == date(2026, 12, 4)
    assert resolve_yearless(1, 15, TODAY) == date(2027, 1, 15)  # rolls into next year
    assert resolve_yearless(11, 30, TODAY) == date(2026, 11, 30)  # yesterday still counts
    assert resolve_yearless(12, 1, TODAY) == date(2026, 12, 1)


@pytest.mark.unit
def test_rejects_dates_more_than_ten_months_ahead():
    assert resolve_yearless(9, 30, TODAY) == date(2027, 9, 30)  # 303 days: kept
    assert resolve_yearless(10, 5, TODAY) is None  # 308 days
    assert resolve_yearless(11, 29, TODAY) is None  # two days ago -> next year


@pytest.mark.unit
def test_rejects_impossible_dates_and_handles_leap_day():
    assert resolve_yearless(2, 30, TODAY) is None
    assert resolve_yearless(2, 29, TODAY) is None  # Feb 29 2027 does not exist; 2028 is too far
    assert resolve_yearless(2, 29, date(2027, 12, 1)) == date(2028, 2, 29)


@pytest.mark.unit
def test_weekday_must_match_when_given():
    assert resolve_yearless(12, 4, TODAY, weekday=4) == date(2026, 12, 4)  # Friday
    assert resolve_yearless(12, 4, TODAY, weekday=5) is None
    # Jan 7 2027 is a Thursday: a venue typo of "Saturday" is refused, not moved.
    assert resolve_yearless(1, 7, TODAY, weekday=5) is None


@pytest.mark.unit
@pytest.mark.parametrize('text, expected', [
    ('Fri. Dec 04', date(2026, 12, 4)),
    ('Fri, December 4', date(2026, 12, 4)),
    ('Wednesday, December 2nd', date(2026, 12, 2)),
    ('Friday 12/4', date(2026, 12, 4)),
    ('Friday 12/11*', date(2026, 12, 11)),
    ('Sat, Jan 02', date(2027, 1, 2)),
    ('Dec 4', date(2026, 12, 4)),  # no weekday: nothing to cross-check
])
def test_parse_yearless_date_formats(text, expected):
    assert parse_yearless_date(text, TODAY) == expected


@pytest.mark.unit
@pytest.mark.parametrize('text', [
    'Saturday, January 7th',  # weekday does not match
    'Fri. Dec 5',  # Dec 5 2026 is a Saturday
    'Available',
    '',
    'Friday 13/4',
])
def test_parse_yearless_date_rejects(text):
    assert parse_yearless_date(text, TODAY) is None


@pytest.mark.unit
@pytest.mark.parametrize('text, default_pm, expected', [
    ('8pm', True, (time(20), None)),
    ('7:00 PM', False, (time(19), None)),
    ('9 pm', False, (time(21), None)),
    ('8 – 10pm', True, (time(20), time(22))),
    ('12-8PM', True, (time(12), time(20))),
    ('11-8PM', True, (time(11), time(20))),
    ('9:30', True, (time(21, 30), None)),
    ('7:30 pm', False, (time(19, 30), None)),
    ('12am', True, (time(0), None)),
    # An "am" end with a bare start crosses midnight; the end is dropped.
    ('10-2am', True, (time(22), None)),
    ('9 - 1am', True, (time(21), None)),
    ('10-12am', True, (time(22), None)),
    ('11:30-12:30am', True, (time(23, 30), None)),
    ('9-11am', True, (time(9), time(11))),
])
def test_parse_time_range(text, default_pm, expected):
    assert parse_time_range(text, default_pm=default_pm) == expected


@pytest.mark.unit
@pytest.mark.parametrize('text, default_pm', [
    ('9:30', False),  # no meridiem and not allowed to guess
    ('available', True),
    ('(hold)', True),
    ('', True),
    ('25pm', True),
    ('13:00', True),
])
def test_parse_time_range_rejects(text, default_pm):
    assert parse_time_range(text, default_pm=default_pm) is None


@pytest.mark.unit
def test_end_time_not_after_start_is_dropped():
    assert parse_time_range('10pm - 1am') == (time(22), None)
