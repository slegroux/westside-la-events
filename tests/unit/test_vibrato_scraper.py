"""
Unit tests for the Vibrato Grill Jazz scraper and its Squarespace events base.

Fully offline: fetch_page is replaced with a hand-built copy of the collection's
``?format=json`` feed. Dates are generated relative to today; start/end are
epoch milliseconds built with zoneinfo, so nothing depends on PST/PDT.
"""
import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from src.scrapers.vibrato import VibratoScraper

LA = ZoneInfo('America/Los_Angeles')


def _ms(dt):
    return int(dt.replace(tzinfo=LA).timestamp() * 1000)


def _day(days, hour=16, minute=30):
    return (datetime.now() + timedelta(days=days)).replace(
        hour=hour, minute=minute, second=0, microsecond=0)


def _item(title, start, slug, end=None, excerpt=None):
    end = end or start + timedelta(hours=7)
    return {
        'title': title,
        'startDate': _ms(start),
        'endDate': _ms(end),
        'fullUrl': f'/music/{slug}',
        'assetUrl': 'https://static1.squarespace.com/img/x.jpg',
        'excerpt': excerpt if excerpt is not None else (
            '<p>A swinging night.</p><p>Shows: 7pm &amp; 9:30pm</p>'
            '<p><a href="https://resy.com/x">Reserve Now</a></p>'),
    }


def _run(items, raw=None):
    s = VibratoScraper()
    urls = []

    def fetch_page(url, retry=3):
        urls.append(url)
        return raw if raw is not None else json.dumps({'upcoming': items})

    s.fetch_page = fetch_page
    return s.scrape(), urls


@pytest.mark.unit
def test_parses_item_and_uses_show_time(mock_geocoding_service):
    start = _day(5)
    events, urls = _run([_item('Kat Edmonson &amp; Friends', start, 'kat')])
    assert urls == ['https://www.vibratogrilljazz.com/music?format=json']
    (e,) = events
    assert e.title == 'Kat Edmonson & Friends'
    # Squarespace says 4:30pm (doors); the excerpt states the first show at 7pm.
    assert e.event_date == start.replace(hour=19, minute=0)
    assert e.end_date == start + timedelta(hours=7)
    assert e.description == 'A swinging night. Shows: 7pm & 9:30pm'
    assert e.url == 'https://www.vibratogrilljazz.com/music/kat'
    assert e.category == 'Music'
    assert e.region == 'beyond'
    assert (e.latitude, e.longitude) == (VibratoScraper.VENUE_LAT, VibratoScraper.VENUE_LNG)
    assert e.price is None and e.price_note == '' and not e.is_free
    assert e.image_url.endswith('x.jpg')


@pytest.mark.unit
def test_start_time_kept_when_excerpt_has_no_show_time(mock_geocoding_service):
    start = _day(5, hour=17, minute=0)
    events, _ = _run([_item('Bee Gees Gold', start, 'bee',
                            excerpt='<p>Hits.</p><p>6:30pm &amp; 9pm</p>')])
    assert events[0].event_date == start


@pytest.mark.unit
def test_drops_closed_and_private_items(mock_geocoding_service):
    events, _ = _run([
        _item('Closed - Private Event', _day(3), 'a'),
        _item('Closed', _day(4), 'b'),
        _item('Trio Closed Doors', _day(6), 'c'),
    ])
    assert [e.title for e in events] == ['Trio Closed Doors']


@pytest.mark.unit
def test_drops_past_and_undated_items(mock_geocoding_service):
    past = _item('Old Show', _day(-3), 'old')
    undated = _item('No Date', _day(3), 'nodate')
    del undated['startDate']
    tonight = _item('Tonight', datetime.now() - timedelta(hours=1), 'tonight',
                    end=datetime.now() + timedelta(hours=3), excerpt='')
    events, _ = _run([past, undated, tonight, _item('Future', _day(9), 'fut')])
    assert [e.title for e in events] == ['Tonight', 'Future']


@pytest.mark.unit
def test_empty_or_unrecognised_feed_returns_nothing(mock_geocoding_service):
    assert _run([])[0] == []
    assert _run(None, raw='<html>not json</html>')[0] == []
    assert _run(None, raw='[1, 2]')[0] == []
    s = VibratoScraper()
    s.fetch_page = lambda url, retry=3: None
    assert s.scrape() == []
