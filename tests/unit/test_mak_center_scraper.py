"""
Unit tests for the MAK Center scraper (Squarespace events collection) and the
multi-place hook it adds to the shared SquarespaceEventsScraper.

Fully offline: fetch_page is replaced with a hand-built copy of the collection's
``?format=json`` feed. Dates are generated relative to today; start/end are
epoch milliseconds built with zoneinfo, so nothing depends on PST/PDT.
"""
import json
from datetime import timedelta
from zoneinfo import ZoneInfo

import pytest

from src.scrapers.mak_center import MakCenterScraper
from src.scrapers.weekly import la_now

LA = ZoneInfo('America/Los_Angeles')

SCHINDLER = {
    'addressTitle': 'Schindler House', 'addressLine1': '835 Kings Road',
    'addressLine2': 'West Hollywood, CA, 90069',
    'markerLat': 34.0864119, 'markerLng': -118.3721517,
}
MACKEY = {
    'addressTitle': 'Mackey Apartments', 'addressLine1': '1137 S. Cochran Ave',
    'addressLine2': 'Los Angeles, CA, 90019',
    # Squarespace pins every item's marker to the same default point.
    'markerLat': 34.0864119, 'markerLng': -118.3721517,
}
NO_STREET = {
    'addressTitle': 'Fitzpatrick-Leland House', 'addressLine1': '',
    'addressLine2': 'Los Angeles, California, 90046',
}


def _ms(dt):
    return int(dt.replace(tzinfo=LA).timestamp() * 1000)


def _day(days, hour=18):
    return (la_now() + timedelta(days=days)).replace(
        hour=hour, minute=0, second=0, microsecond=0)


def _item(title, start, slug, location=SCHINDLER):
    return {
        'title': title,
        'startDate': _ms(start),
        'endDate': _ms(start + timedelta(hours=2)),
        'fullUrl': f'/events/{slug}',
        'assetUrl': 'https://images.squarespace-cdn.com/x.jpg',
        'excerpt': '<p>A panel discussion.</p>',
        'location': location,
    }


def _run(items, raw=None):
    s = MakCenterScraper()
    urls = []

    def fetch_page(url, retry=3):
        urls.append(url)
        return raw if raw is not None else json.dumps({'upcoming': items})

    s.fetch_page = fetch_page
    return s.scrape(), urls


@pytest.mark.unit
def test_parses_a_schindler_house_event(mock_geocoding_service):
    start = _day(9)
    events, urls = _run([_item('What is Social Housing?', start, 'social-housing')])
    assert urls == ['https://www.makcenter.org/events?format=json']
    (e,) = events
    assert e.title == 'What is Social Housing?'
    assert e.event_date == start and e.end_date == start + timedelta(hours=2)
    assert e.url == 'https://www.makcenter.org/events/social-housing'
    assert e.category == 'Art'
    assert e.description == 'A panel discussion.'
    # Home venue: constants, so nothing is geocoded; WeHo Schindler House is in coverage.
    assert (e.latitude, e.longitude) == (MakCenterScraper.VENUE_LAT, MakCenterScraper.VENUE_LNG)
    assert e.venue_name == MakCenterScraper.VENUE_NAME
    assert e.region == 'westside'
    assert e.price is None and e.price_note == ''


@pytest.mark.unit
def test_other_site_is_listed_under_its_own_address_without_coordinates():
    s = MakCenterScraper()
    assert s._item_venue({'location': SCHINDLER}) == (
        s.VENUE_NAME, s.VENUE_ADDRESS, s.VENUE_LAT, s.VENUE_LNG)
    # The marker is Squarespace's default point, so it is not carried over.
    assert s._item_venue({'location': MACKEY}) == (
        'Mackey Apartments', '1137 S. Cochran Ave, Los Angeles, CA, 90019', None, None)
    # Held elsewhere with no street address: nothing to locate it by.
    assert s._item_venue({'location': NO_STREET}) is None
    # No location at all: the home venue.
    assert s._item_venue({}) == (s.VENUE_NAME, s.VENUE_ADDRESS, s.VENUE_LAT, s.VENUE_LNG)


@pytest.mark.unit
def test_item_without_a_street_address_elsewhere_is_dropped(mock_geocoding_service):
    start = _day(4)
    events, _ = _run([
        _item('Open House', start, 'open-house', location=NO_STREET),
        _item('Talk', start + timedelta(days=1), 'talk'),
    ])
    assert [e.title for e in events] == ['Talk']


@pytest.mark.unit
def test_drops_past_and_undated_items(mock_geocoding_service):
    past = _item('Old Panel', _day(-3), 'old')
    undated = {**_item('No Date', _day(5), 'nodate'), 'startDate': None}
    events, _ = _run([past, undated, _item('Next Panel', _day(6), 'next')])
    assert [e.title for e in events] == ['Next Panel']


@pytest.mark.unit
def test_empty_or_unrecognised_feed_returns_nothing(mock_geocoding_service):
    assert _run([])[0] == []
    assert _run([], raw='<html>not json</html>')[0] == []
    assert _run([], raw=json.dumps({'something': 'else'}))[0] == []
