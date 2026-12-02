"""
Unit tests for the Columbia Memorial Space Center scraper (Squarespace events
collection, Downey).

Fully offline: fetch_page is replaced with a hand-built copy of the collection's
``?format=json`` feed. Dates are relative to today, built with zoneinfo.
"""
import json
from datetime import timedelta
from zoneinfo import ZoneInfo

import pytest

from src.scrapers.columbia_space_center import ColumbiaSpaceCenterScraper
from src.scrapers.weekly import la_now

LA = ZoneInfo('America/Los_Angeles')


def _ms(dt):
    return int(dt.replace(tzinfo=LA).timestamp() * 1000)


def _day(days, hour=17):
    return (la_now() + timedelta(days=days)).replace(
        hour=hour, minute=0, second=0, microsecond=0)


def _item(title, start, slug):
    return {
        'title': title,
        'startDate': _ms(start),
        'endDate': _ms(start + timedelta(hours=2)),
        'fullUrl': f'/calendar/{slug}',
        'assetUrl': '',
        'excerpt': '',
    }


def _run(items, raw=None):
    s = ColumbiaSpaceCenterScraper()

    def fetch_page(url, retry=3):
        assert url == 'https://www.columbiaspacescience.org/calendar?format=json'
        return raw if raw is not None else json.dumps({'upcoming': items})

    s.fetch_page = fetch_page
    return s.scrape()


@pytest.mark.unit
def test_parses_an_event_into_the_beyond_region(mock_geocoding_service):
    start = _day(8)
    (e,) = _run([_item('Maker Math Circle', start, 'maker-math-circle')])
    assert e.title == 'Maker Math Circle'
    assert e.event_date == start
    assert e.url == 'https://www.columbiaspacescience.org/calendar/maker-math-circle'
    assert e.address == '12400 Columbia Way, Downey, CA 90242'
    assert (e.latitude, e.longitude) == (ColumbiaSpaceCenterScraper.VENUE_LAT,
                                         ColumbiaSpaceCenterScraper.VENUE_LNG)
    assert e.category == 'Education'
    assert e.region == 'beyond'


@pytest.mark.unit
def test_closure_rows_are_dropped(mock_geocoding_service):
    events = _run([
        _item('Closed', _day(3), 'closed-1'),
        _item('Early Closure', _day(4), 'early'),
        _item('Closed for the holiday', _day(5), 'closed-2'),
        _item('Robot Competition', _day(6), 'robots'),
        _item('Disclosure Night', _day(7), 'night'),
    ])
    assert [e.title for e in events] == ['Robot Competition', 'Disclosure Night']


@pytest.mark.unit
def test_past_events_are_dropped(mock_geocoding_service):
    assert _run([_item('Old Night', _day(-3), 'old')]) == []


@pytest.mark.unit
def test_empty_or_unrecognised_feed_returns_nothing(mock_geocoding_service):
    assert _run([]) == []
    assert _run([], raw='not json') == []
