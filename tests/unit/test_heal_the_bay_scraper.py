"""
Unit tests for the Heal the Bay scraper (shared Tribe Events parser).

Offline: fetch_json is replaced with a hand-built Tribe API page. Dates are
generated relative to today.
"""
from datetime import datetime, timedelta

import pytest

from src.scrapers.heal_the_bay import HealTheBayScraper
from src.scrapers.tribe_events import TribeEventsScraper

AQUARIUM = {'venue': 'Santa Monica Pier Aquarium', 'address': '1600 Ocean Front Walk',
            'city': 'Santa Monica', 'state': 'CA'}
BEACH = {'venue': 'Santa Monica State Beach', 'address': '1550 Pacific Coast Hwy',
         'city': 'Santa Monica', 'state': 'CA'}
FAR = {'venue': 'Cabrillo Beach', 'address': '3720 Stephen M White Dr',
       'city': 'San Pedro', 'state': 'CA', 'geo_lat': '33.7075', 'geo_lng': '-118.2822'}


def _day(offset, hour=10):
    return (datetime.now() + timedelta(days=offset)).replace(hour=hour, minute=0, second=0, microsecond=0)


def _event(eid, title, start, venue, categories=('Special Events',), cost=''):
    return {
        'id': eid, 'title': title, 'description': '<p>About.</p>', 'excerpt': '',
        'start_date': start.strftime('%Y-%m-%d %H:%M:%S'),
        'end_date': (start + timedelta(hours=1)).strftime('%Y-%m-%d %H:%M:%S'),
        'url': f'https://healthebay.org/event/{eid}/', 'cost': cost, 'all_day': False,
        'venue': venue, 'image': False,
        'categories': [{'name': c} for c in categories],
    }


def _scraper(events):
    s = HealTheBayScraper()
    s.fetch_json = lambda *a, **k: {'total_pages': 1, 'events': events}
    return s


@pytest.mark.unit
def test_aquarium_event_uses_pinned_coordinates(mock_geocoding_service):
    when = _day(6)
    [e] = _scraper([_event('touch-tank', 'Touch Tank Day', when, AQUARIUM, cost='Free')]).scrape()

    assert issubclass(HealTheBayScraper, TribeEventsScraper)
    assert e.event_date == when
    assert e.venue_name == 'Santa Monica Pier Aquarium'
    assert e.address == '1600 Ocean Front Walk, Santa Monica, CA 90401'
    assert (e.latitude, e.longitude) == (34.010345, -118.4960034)
    assert e.is_free and e.region == 'westside'
    assert e.url == 'https://healthebay.org/event/touch-tank/'


@pytest.mark.unit
def test_drops_venueless_events_but_keeps_hybrids(mock_geocoding_service):
    events = [
        _event('webinar', 'From Site to System Webinar', _day(2), [], categories=('Virtual Event', 'Workshop')),
        _event('virtual-with-venue', 'Hybrid Talk', _day(3), AQUARIUM, categories=('Virtual Event',)),
        _event('nowhere', 'Mystery Event', _day(4), []),
        _event('real', 'Aquarium Tour', _day(5), AQUARIUM),
    ]

    # A "Virtual" tag on an event at the aquarium is a hybrid: it is in person too.
    assert [e.title for e in _scraper(events).scrape()] == ['Hybrid Talk', 'Aquarium Tour']


@pytest.mark.unit
def test_offsite_event_geocoded_and_geo_filtered(mock_geocoding_service):
    """A Santa Monica beach cleanup is kept (geocoded from its address); San Pedro is not."""
    events = [
        _event('beach', 'Santa Monica Beach Cleanup', _day(5), BEACH),
        _event('cabrillo', 'Cabrillo Beach Cleanup', _day(6), FAR),
    ]
    [e] = _scraper(events).scrape()

    assert e.title == 'Santa Monica Beach Cleanup'
    assert e.latitude is not None  # geocoded off its address, not the aquarium's pin


@pytest.mark.unit
def test_empty_api_yields_nothing(mock_geocoding_service):
    assert _scraper([]).scrape() == []
