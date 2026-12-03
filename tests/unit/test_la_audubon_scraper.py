"""
Unit tests for the LA Audubon scraper (Squarespace calendar-view collection).

Offline: fetch_page is replaced with hand-built month feeds keyed by the
``month=`` parameter. Dates are relative to today, built with zoneinfo.
"""
import json
from datetime import timedelta
from zoneinfo import ZoneInfo

import pytest

from src.scrapers.la_audubon import LAAudubonScraper
from src.scrapers.weekly import la_now

LA = ZoneInfo('America/Los_Angeles')
NY = {'markerLat': 40.7207559, 'markerLng': -74.0007613, 'addressTitle': '', 'addressLine1': '', 'addressLine2': ''}


def _ms(dt):
    return int(dt.replace(tzinfo=LA).timestamp() * 1000)


def _day(days, hour=9):
    return (la_now() + timedelta(days=days)).replace(hour=hour, minute=0, second=0, microsecond=0)


def _item(iid, title, start, location, slug='x'):
    return {'id': iid, 'title': title, 'startDate': _ms(start),
            'endDate': _ms(start + timedelta(hours=3)), 'fullUrl': f'/calendar/{slug}',
            'assetUrl': '', 'excerpt': '<p>Bring binoculars.</p>', 'location': location}


BALLONA = {'addressTitle': 'Ballona Wetlands Ecological Reserve', 'addressLine1': '', 'addressLine2': '',
           'markerLat': 33.9655675, 'markerLng': -118.4450779}
HAHN = {'addressTitle': 'Kenneth Hahn State Recreation Area', 'addressLine1': '4100 South La Cienega Boulevard',
        'addressLine2': 'Los Angeles, CA, 90056', 'markerLat': 34.0101627, 'markerLng': -118.372281}
PASADENA = {'addressTitle': 'Eaton Canyon', 'addressLine1': '1750 N Altadena Dr', 'addressLine2': 'Pasadena, CA',
            'markerLat': 34.1827, 'markerLng': -118.0975}


def _run(months):
    """months: {} month-name -> list of items; returns (events, requested URLs)."""
    s = LAAudubonScraper()
    requested = []

    def fetch_page(url, retry=3):
        requested.append(url)
        for name, items in months.items():
            if f'month={name}-' in url:
                return json.dumps({'items': items})
        return json.dumps({'items': []})

    s.fetch_page = fetch_page
    return s.scrape(), requested


@pytest.mark.unit
def test_each_outing_is_placed_from_its_own_marker_and_the_geo_filter_decides():
    now = la_now()
    month = now.strftime('%B').lower()
    items = [
        _item('a', 'Ballona Open Wetlands', _day(2), BALLONA, 'ballona'),
        _item('b', 'Kenneth Hahn Bird Walk', _day(3), HAHN, 'hahn'),
        _item('c', 'Eaton Canyon Walk', _day(4), PASADENA, 'eaton'),
    ]
    # Put every item in the current month's feed whatever today's date is.
    events, requested = _run({month: items})
    by_title = {e.title: e for e in events}
    ballona = by_title['Ballona Open Wetlands']
    assert (ballona.venue_name, ballona.latitude, ballona.longitude) == (
        'Ballona Wetlands Ecological Reserve', 33.9655675, -118.4450779)
    assert ballona.url == 'https://www.laaudubon.org/calendar/ballona'
    assert ballona.description == 'Bring binoculars.'
    hahn = by_title['Kenneth Hahn Bird Walk']
    assert hahn.address == '4100 South La Cienega Boulevard, Los Angeles, CA, 90056'
    assert 'Eaton Canyon Walk' not in by_title  # Pasadena: outside the Westside
    # The current month and the two after it are asked for, with format=json.
    assert len(requested) == 3 and all('format=json' in u and 'month=' in u for u in requested)


@pytest.mark.unit
def test_item_with_the_default_new_york_pin_and_no_street_is_skipped():
    month = la_now().strftime('%B').lower()
    events, _ = _run({month: [
        _item('n', 'Malibu CBC', _day(5), NY, 'cbc'),
        _item('o', 'No location at all', _day(5), {}, 'none'),
    ]})
    assert events == []


@pytest.mark.unit
def test_street_address_without_a_marker_is_kept_for_geocoding(mock_geocoding_service):
    month = la_now().strftime('%B').lower()
    loc = {'addressTitle': 'Santa Monica Pier', 'addressLine1': '200 Santa Monica Pier',
           'addressLine2': 'Santa Monica, CA', 'markerLat': 40.7207559, 'markerLng': -74.0007613}
    events, _ = _run({month: [_item('p', 'Pier Walk', _day(5), loc, 'pier')]})
    assert [e.title for e in events] == ['Pier Walk']
    assert events[0].address == '200 Santa Monica Pier, Santa Monica, CA'


@pytest.mark.unit
def test_past_items_and_repeats_across_months_are_dropped_once():
    month = la_now().strftime('%B').lower()
    same = _item('dup', 'Walk', _day(6), BALLONA, 'walk')
    events, _ = _run({month: [_item('old', 'Old Walk', _day(-3), BALLONA, 'old'), same],
                      'zzz': []})
    assert [e.title for e in events] == ['Walk']


@pytest.mark.unit
def test_unrecognised_or_empty_responses_return_nothing():
    s = LAAudubonScraper()
    s.fetch_page = lambda url, retry=3: '<html>not json</html>'
    assert s.scrape() == []
    s.fetch_page = lambda url, retry=3: None
    assert s.scrape() == []
