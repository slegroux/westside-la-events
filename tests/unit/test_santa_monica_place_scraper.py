"""
Unit tests for the Santa Monica Place scraper (Squarespace events collection).

Offline: fetch_page is replaced with a hand-built copy of the collection's
``?format=json`` feed. The site's Squarespace clock is two hours early, so the
fixtures store the printed time minus two hours, as the live feed does. Dates
are relative to today and built with zoneinfo.
"""
import json
from datetime import timedelta
from zoneinfo import ZoneInfo

import pytest

from src.scrapers.santa_monica_place import SantaMonicaPlaceScraper
from src.scrapers.weekly import la_now

LA = ZoneInfo('America/Los_Angeles')
URL = 'https://www.santamonicaplace.com/events?format=json'


def _ms(dt):
    return int(dt.replace(tzinfo=LA).timestamp() * 1000)


def _day(days, hour=0):
    return (la_now() + timedelta(days=days)).replace(hour=hour, minute=0, second=0, microsecond=0)


def _item(title, start, end, header, slug='x'):
    return {
        'title': title, 'startDate': _ms(start), 'endDate': _ms(end),
        'fullUrl': f'/events/{slug}', 'assetUrl': '',
        'excerpt': f'<p><strong>{header}</strong></p><p>Come along.</p>',
    }


def _run(items, raw=None):
    s = SantaMonicaPlaceScraper()

    def fetch_page(url, retry=3):
        assert url == URL
        return raw if raw is not None else json.dumps({'upcoming': items})

    s.fetch_page = fetch_page
    return s.scrape()


@pytest.mark.unit
def test_printed_clock_replaces_the_two_hour_early_stored_time():
    day = _day(10)
    # Printed "4 - 7 p.m."; the feed stores 2 - 5 p.m.
    items = [_item('Pet Photos', day.replace(hour=14), day.replace(hour=17),
                   'December 7th | 4 – 7 p.m.', 'pets'),
             _item('Sounds', day.replace(hour=10), day.replace(hour=13),
                   'December 18th, 12pm - 3pm | Center Plaza', 'sounds'),
             _item('Sensory Santa', day.replace(hour=7, minute=0), day.replace(hour=8),
                   'December 6th | 9:30 – 10:30 a.m.', 'sensory')]
    by_title = {e.title: e for e in _run(items)}
    assert by_title['Pet Photos'].event_date == day.replace(hour=16)
    assert by_title['Pet Photos'].end_date == day.replace(hour=19)
    assert by_title['Sounds'].event_date == day.replace(hour=12)
    assert by_title['Sensory Santa'].event_date == day.replace(hour=9, minute=30)
    assert by_title['Sensory Santa'].end_date == day.replace(hour=10, minute=30)
    assert by_title['Pet Photos'].url == 'https://www.santamonicaplace.com/events/pets'
    assert by_title['Pet Photos'].region == 'westside'
    assert by_title['Pet Photos'].category == 'Family'
    assert (by_title['Pet Photos'].latitude, by_title['Pet Photos'].longitude) == (34.0147, -118.4948)


@pytest.mark.unit
def test_run_with_no_clock_is_date_only_and_listed_through_its_last_day():
    start, end = _day(-5, hour=7), _day(4, hour=18)
    events = _run([_item('Photos with Santa', start, end,
                         'November 20th - December 24th | Hours vary', 'santa')])
    assert len(events) == 1
    assert events[0].event_date == start.replace(hour=0)
    assert events[0].end_date == end.replace(hour=23, minute=59)


@pytest.mark.unit
def test_run_that_ended_and_past_single_day_are_dropped():
    events = _run([
        _item('Old run', _day(-20, 7), _day(-2, 18), 'Hours vary', 'old'),
        _item('Old day', _day(-3, 14), _day(-3, 17), 'December 7th | 4 – 7 p.m.', 'oldday'),
    ])
    assert events == []


@pytest.mark.unit
def test_empty_and_unrecognised_responses_return_nothing():
    assert _run([]) == []
    assert _run(None, raw='<html>not json</html>') == []
    assert _run(None, raw=json.dumps({'items': [{'title': 'calendar view'}]})) == []
