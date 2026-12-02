"""
Unit tests for the Griffith Observatory scraper (shared Tribe parser).

Fully offline: fetch_json is replaced with a hand-built Tribe API page shaped
like the live payload. Dates are generated relative to today.
"""
from datetime import datetime, timedelta

import pytest

from src.scrapers.griffith_observatory import GriffithObservatoryScraper

# The live venue record is only a name: no address, no coordinates.
VENUE = {'venue': 'Griffith Observatory', 'slug': 'griffith-observatory'}


def _stamp(dt):
    return dt.strftime('%Y-%m-%d %H:%M:%S')


def _day(offset, hour=14):
    return (datetime.now() + timedelta(days=offset)).replace(
        hour=hour, minute=0, second=0, microsecond=0)


def _event(slug, title, start, categories=('Star Parties',)):
    return {
        'id': slug,
        'title': title,
        'description': '',
        'excerpt': '',
        'start_date': _stamp(start),
        'end_date': _stamp(start + timedelta(hours=7)),
        'url': f'https://griffithobservatory.lacity.gov/event/{slug}/',
        'cost': '',
        'all_day': False,
        'is_virtual': False,
        'venue': VENUE,
        'image': False,
        'categories': [{'name': c} for c in categories],
    }


def _scraper(monkeypatch, events):
    monkeypatch.setenv('SCRAPER_DISABLE_LOGOS', 'true')
    s = GriffithObservatoryScraper()
    s.fetch_json = lambda *a, **k: {'total_pages': 1, 'events': events}
    return s


@pytest.mark.unit
def test_parses_event_with_fixed_venue_and_unescaped_title(monkeypatch, mock_geocoding_service):
    when = _day(6)
    [e] = _scraper(monkeypatch, [_event('star-party', 'Public Star Party &#8211; December 19', when)]).scrape()
    assert e.title == 'Public Star Party – December 19'
    assert e.event_date == when
    assert e.venue_name == 'Griffith Observatory'
    assert e.address == '2800 E Observatory Rd, Los Angeles, CA 90027'
    assert (e.latitude, e.longitude) == (GriffithObservatoryScraper.VENUE_LAT,
                                         GriffithObservatoryScraper.VENUE_LNG)
    assert e.region == 'beyond'
    assert e.category == 'Education'
    assert e.price is None and not e.is_free and e.price_note == ''
    assert e.image_url == ''


@pytest.mark.unit
def test_foundation_donor_events_are_dropped(monkeypatch, mock_geocoding_service):
    events = _scraper(monkeypatch, [
        _event('luncheon', 'Infinity Society Luncheon', _day(3, 12),
               categories=('Griffith Observatory Foundation',)),
        _event('hike', 'Winter Solstice Hike', _day(4), categories=('Sunset Walk-and-Talk',)),
    ]).scrape()
    assert [e.title for e in events] == ['Winter Solstice Hike']


@pytest.mark.unit
def test_past_events_are_dropped(monkeypatch, mock_geocoding_service):
    assert _scraper(monkeypatch, [_event('old', 'Old Party', _day(-3))]).scrape() == []


@pytest.mark.unit
def test_empty_api_response_returns_nothing(monkeypatch, mock_geocoding_service):
    assert _scraper(monkeypatch, []).scrape() == []
