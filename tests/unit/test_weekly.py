"""Unit tests for the shared clock parser in weekly.py."""
import pytest

from src.scrapers.weekly import la_now, parse_clock


@pytest.mark.unit
@pytest.mark.parametrize('text,expected', [
    ('8pm', (20, 0)), ('Show at 8:30 PM', (20, 30)), ('12am', (0, 0)), ('12:15 p.m.', (12, 15)),
    ('doors 6 - show 8:75pm 9pm', (21, 0)),
])
def test_parse_clock_valid(text, expected):
    assert parse_clock(text) == expected


@pytest.mark.unit
@pytest.mark.parametrize('text', ['28 amazing nights', '8:75pm', '13pm', '0am', '', None])
def test_parse_clock_rejects_non_times(text):
    assert parse_clock(text) is None


@pytest.mark.unit
def test_la_now_is_naive():
    assert la_now().tzinfo is None
