"""Unit tests for the date and time parsing shared by the museum scrapers."""
from datetime import date, datetime

import pytest

from src.scrapers.museum_common import MuseumScraper, next_occurrence, parse_dates, parse_times


@pytest.mark.unit
@pytest.mark.parametrize('text,expected', [
    ('December 04, 2026 (07:30 PM - 09:00 PM PT)', (date(2026, 12, 4), None)),
    ('Dec 7—13, 2026', (date(2026, 12, 7), date(2026, 12, 13))),
    ('Feb 25–Mar 7, 2027', (date(2027, 2, 25), date(2027, 3, 7))),
    ('Friday, Jan 15 - Wednesday, Jan 20, 2027', (date(2027, 1, 15), date(2027, 1, 20))),
    ('Dec 28 - Jan 3, 2027', (date(2026, 12, 28), date(2027, 1, 3))),
    ('Saturdays and Sundays, 11 a.m.', None),
    ('', None),
])
def test_parse_dates(text, expected):
    assert parse_dates(text) == expected


@pytest.mark.unit
@pytest.mark.parametrize('text,expected', [
    ('5:05pm', ((17, 5), None)),
    ('5pm–8pm', ((17, 0), (20, 0))),
    ('7:00 - 9:00 p.m.', ((19, 0), (21, 0))),
    ('10–11 a.m.', ((10, 0), (11, 0))),
    ('11:00 - 1:00 p.m.', ((11, 0), (13, 0))),     # start flips to the morning
    ('12:00 - 1:00 p.m.', ((12, 0), (13, 0))),     # noon stays noon
    ('9:00 am - 10:00 am', ((9, 0), (10, 0))),
    ('12:00 am', ((0, 0), None)),
    ('Open all day', (None, None)),
])
def test_parse_times(text, expected):
    assert parse_times(text) == expected


@pytest.mark.unit
def test_next_occurrence_rolls_year_and_rejects_far_dates():
    today = date(2026, 12, 2)
    assert next_occurrence(12, 1, today) == date(2026, 12, 1)    # yesterday still counts
    assert next_occurrence(1, 5, today) == date(2027, 1, 5)
    assert next_occurrence(12, 30, today) == date(2026, 12, 30)
    # Nov 30 next year is 11 months out: rejected rather than guessed.
    assert next_occurrence(11, 30, today) is None
    assert next_occurrence(2, 30, today) is None                 # not a real date


@pytest.mark.unit
def test_is_upcoming_rules():
    now = datetime(2026, 12, 2, 12, 0)
    up = MuseumScraper.is_upcoming
    # A timed event is over once it starts; a date-only one lasts all day.
    assert up(datetime(2026, 12, 2, 13, 0), now=now)
    assert not up(datetime(2026, 12, 2, 11, 0), now=now)
    assert up(datetime(2026, 12, 2), has_time=False, now=now)
    assert not up(datetime(2026, 12, 1), has_time=False, now=now)
    # A range stays until its last day.
    assert up(datetime(2026, 11, 20), end=datetime(2026, 12, 2), now=now)
    assert not up(datetime(2026, 11, 20), end=datetime(2026, 12, 1), now=now)


@pytest.mark.unit
@pytest.mark.parametrize('text, expected', [
    ('noon–4 p.m.', ((12, 0), (16, 0))),
    ('10 a.m.–noon', ((10, 0), (12, 0))),
    (' - 9:00 p.m.', (None, None)),          # an end alone is not a start
    ('10 p.m.–midnight', ((22, 0), None)),   # an end past midnight is dropped
])
def test_parse_times_noon_midnight_and_lone_end(text, expected):
    assert parse_times(text) == expected
