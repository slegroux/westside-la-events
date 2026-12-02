"""
Unit tests for the RUNWAY Playa Vista scraper (Squarespace events collection).

Offline: fetch_page is replaced with a hand-built copy of the ``/events2``
``?format=json`` feed. Dates are relative to today and built with zoneinfo.
"""
import json
from datetime import timedelta
from zoneinfo import ZoneInfo

import pytest

from src.scrapers.runway_playa_vista import RunwayPlayaVistaScraper
from src.scrapers.weekly import la_now

LA = ZoneInfo('America/Los_Angeles')
URL = 'https://www.runwayplayavista.com/events2?format=json'


def _ms(dt):
    return int(dt.replace(tzinfo=LA).timestamp() * 1000)


def _day(days, hour=15):
    return (la_now() + timedelta(days=days)).replace(hour=hour, minute=0, second=0, microsecond=0)


def _item(title, start, end, body='', slug='x'):
    return {'title': title, 'startDate': _ms(start), 'endDate': _ms(end),
            'fullUrl': f'/events2/{slug}', 'assetUrl': '', 'excerpt': '', 'body': body}


def _run(items, raw=None):
    s = RunwayPlayaVistaScraper()

    def fetch_page(url, retry=3):
        assert url == URL
        return raw if raw is not None else json.dumps({'upcoming': items})

    s.fetch_page = fetch_page
    return s.scrape()


@pytest.mark.unit
def test_single_day_keeps_its_time_and_gets_a_description_from_the_body():
    start = _day(5)
    events = _run([_item('Hanukkah Celebration', start, start.replace(hour=17),
                         '<p>Join us for <b>latkes</b>.</p>', 'hanukkah')])
    assert len(events) == 1
    e = events[0]
    assert (e.event_date, e.end_date) == (start, start.replace(hour=17))
    assert e.description == 'Join us for latkes.'
    assert e.url == 'https://www.runwayplayavista.com/events2/hanukkah'
    assert e.region == 'westside'
    assert (e.latitude, e.longitude) == (33.9761, -118.4168)


@pytest.mark.unit
def test_multi_day_run_is_date_only():
    start, end = _day(2, hour=22), _day(9, hour=14)
    events = _run([_item('Toy Drive', start, end, '<p>Bring a toy.</p>', 'toys')])
    assert events[0].event_date == start.replace(hour=0)
    assert events[0].end_date == end.replace(hour=23, minute=59)


@pytest.mark.unit
def test_multi_day_run_with_no_description_is_dropped_but_a_single_day_is_not():
    events = _run([
        _item('December at Joliet', _day(1, 19), _day(20, 23), '', 'joliet'),
        _item('Night Market', _day(3), _day(3, 19), '', 'market'),
    ])
    assert [e.title for e in events] == ['Night Market']


@pytest.mark.unit
def test_long_body_is_shortened_and_past_items_dropped():
    start = _day(4)
    events = _run([
        _item('Long', start, start.replace(hour=17), '<p>' + 'word ' * 300 + '</p>', 'long'),
        _item('Gone', _day(-6), _day(-6, 17), '<p>x</p>', 'gone'),
    ])
    assert [e.title for e in events] == ['Long']
    assert len(events[0].description) <= 505 and events[0].description.endswith('...')


@pytest.mark.unit
def test_empty_and_unrecognised_responses_return_nothing():
    assert _run([]) == []
    assert _run(None, raw='<html>nope</html>') == []
