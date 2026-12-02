"""
Unit tests for the Kidspace Children's Museum scraper (shared Tribe parser,
Pasadena).

Fully offline: fetch_json is replaced with a hand-built Tribe API page shaped
like the live payload. Dates are generated relative to today.
"""
from datetime import datetime, timedelta

import pytest

from src.scrapers.kidspace import KidspaceScraper

VENUE = {
    'venue': 'Kidspace Children&#8217;s Museum', 'address': '480 N. Arroyo Blvd.',
    'city': 'Pasadena', 'state': 'CA', 'stateprovince': 'CA',
    'geo_lat': 34.1550385, 'geo_lng': -118.1642131,
}


def _stamp(dt):
    return dt.strftime('%Y-%m-%d %H:%M:%S')


def _day(offset, hour=10):
    return (datetime.now() + timedelta(days=offset)).replace(
        hour=hour, minute=0, second=0, microsecond=0)


def _event(slug, title, start, categories=('Museum Program',), cost='', all_day=False):
    return {
        'id': slug,
        'title': title,
        'description': '<p>Play &amp; learn.</p>',
        'excerpt': '',
        'start_date': _stamp(start),
        'end_date': _stamp(start + timedelta(hours=2)),
        'url': f'https://kidspacemuseum.org/event/{slug}/',
        'cost': cost,
        'all_day': all_day,
        'is_virtual': False,
        'venue': VENUE,
        'image': {'url': f'https://kidspacemuseum.org/img/{slug}.jpg'},
        'categories': [{'name': c} for c in categories],
    }


def _scraper(monkeypatch, events):
    monkeypatch.setenv('SCRAPER_DISABLE_LOGOS', 'true')
    s = KidspaceScraper()
    s.fetch_json = lambda *a, **k: {'total_pages': 1, 'events': events}
    return s


@pytest.mark.unit
def test_parses_a_program_into_the_beyond_region(monkeypatch, mock_geocoding_service):
    when = _day(3)
    [e] = _scraper(monkeypatch, [_event('toddler-tuesday', 'Toddler Tuesday', when,
                                        categories=('Toddler', 'Museum Program'))]).scrape()
    assert e.title == 'Toddler Tuesday'
    assert e.event_date == when and e.end_date == when + timedelta(hours=2)
    assert e.venue_name == 'Kidspace Children’s Museum'
    assert (e.latitude, e.longitude) == (34.1550385, -118.1642131)
    assert e.region == 'beyond'
    assert e.url == 'https://kidspacemuseum.org/event/toddler-tuesday/'
    assert e.price is None and not e.is_free and e.price_note == ''


@pytest.mark.unit
def test_free_day_and_included_with_admission_prices(monkeypatch, mock_geocoding_service):
    events = _scraper(monkeypatch, [
        _event('free-first-friday', 'Free First Friday', _day(2, 14),
               categories=('Free Days / Free Nights',), cost='Free'),
        _event('noon-year', 'Happy Noon Year', _day(4, 9), cost='Included with Admission'),
    ]).scrape()
    free, noon = events
    assert free.is_free and free.price_note == 'Free'
    assert not noon.is_free and noon.price_note == 'Included with Admission'


@pytest.mark.unit
def test_closure_and_all_day_notices_are_dropped(monkeypatch, mock_geocoding_service):
    events = _scraper(monkeypatch, [
        _event('closed-1', 'Museum Closed', _day(2, 0), categories=('Museum Closed',), all_day=True),
        _event('closed-2', 'Holiday Hours', _day(3), categories=('Museum Closed',)),
        _event('giving', 'Giving Tuesday', _day(4, 0), all_day=True),
        _event('story', 'Story Time', _day(5)),
    ]).scrape()
    assert [e.title for e in events] == ['Story Time']


@pytest.mark.unit
def test_repeated_permalink_gets_a_unique_fragment(monkeypatch, mock_geocoding_service):
    a, b = _event('series', 'Mobile Library', _day(2)), _event('series', 'Mobile Library', _day(9))
    events = _scraper(monkeypatch, [a, b]).scrape()
    assert len({e.url for e in events}) == 2


@pytest.mark.unit
def test_past_events_are_dropped(monkeypatch, mock_geocoding_service):
    assert _scraper(monkeypatch, [_event('old', 'Old Day', _day(-4))]).scrape() == []


@pytest.mark.unit
def test_empty_api_response_returns_nothing(monkeypatch, mock_geocoding_service):
    assert _scraper(monkeypatch, []).scrape() == []
