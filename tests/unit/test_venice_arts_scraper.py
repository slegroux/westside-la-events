"""
Unit tests for the Venice Arts scraper (Squarespace events collection).

Fully offline: fetch_page is replaced with a hand-built copy of the collection's
``?format=json`` feed. Dates are generated relative to today; start/end are
epoch milliseconds built with zoneinfo, so nothing depends on PST/PDT.
"""
import json
from datetime import timedelta
from zoneinfo import ZoneInfo

import pytest

from src.scrapers.venice_arts import VeniceArtsScraper
from src.scrapers.weekly import la_now

LA = ZoneInfo('America/Los_Angeles')

HOME = {'addressTitle': 'Venice Arts', 'addressLine1': '13445 Beach Avenue',
        'addressLine2': 'Venice, CA, 90292', 'markerLat': 33.99, 'markerLng': -118.44}
CAFE = {'addressTitle': 'Albion Cafe', 'addressLine1': '1043 Abbott Kinney Blvd',
        'addressLine2': 'Venice, CA, 90291', 'markerLat': 33.99, 'markerLng': -118.44}
# Same name, but not at the home address.
PRIVATE = {'addressTitle': 'Venice Arts', 'addressLine1': 'Private Venue in Venice',
           'addressLine2': ''}


def _ms(dt):
    return int(dt.replace(tzinfo=LA).timestamp() * 1000)


def _day(days, hour=18):
    return (la_now() + timedelta(days=days)).replace(
        hour=hour, minute=0, second=0, microsecond=0)


def _item(title, start, slug, location=HOME):
    return {
        'title': title,
        'startDate': _ms(start),
        'endDate': _ms(start + timedelta(hours=2)),
        'fullUrl': f'/events/{slug}',
        'assetUrl': 'https://images.squarespace-cdn.com/y.jpg',
        'excerpt': '<p>Photographs by teens.</p>',
        'location': location,
    }


def _run(items, raw=None):
    s = VeniceArtsScraper()

    def fetch_page(url, retry=3):
        assert url == 'https://www.venicearts.org/events?format=json'
        return raw if raw is not None else json.dumps({'upcoming': items, 'past': [{'title': 'x'}]})

    s.fetch_page = fetch_page
    return s.scrape()


@pytest.mark.unit
def test_parses_an_event_at_the_home_address(mock_geocoding_service):
    start = _day(12)
    (e,) = _run([_item('Student Showcase', start, 'showcase')])
    assert e.title == 'Student Showcase'
    assert e.event_date == start
    assert e.url == 'https://www.venicearts.org/events/showcase'
    assert e.category == 'Art'
    assert e.venue_name == 'Venice Arts'
    assert (e.latitude, e.longitude) == (VeniceArtsScraper.VENUE_LAT, VeniceArtsScraper.VENUE_LNG)
    assert e.region == 'westside'


@pytest.mark.unit
def test_no_upcoming_items_returns_empty_list_cleanly(mock_geocoding_service):
    # Past items are present in the feed but never read.
    assert _run([]) == []


@pytest.mark.unit
def test_unrecognised_feed_returns_nothing(mock_geocoding_service):
    assert _run([], raw='<html>blocked</html>') == []
    assert _run([], raw=json.dumps(['not', 'a', 'dict'])) == []


@pytest.mark.unit
def test_other_places_keep_their_own_name_and_address():
    s = VeniceArtsScraper()
    home = (s.VENUE_NAME, s.VENUE_ADDRESS, s.VENUE_LAT, s.VENUE_LNG)
    assert s._item_venue({'location': HOME}) == home
    assert s._item_venue({'location': CAFE}) == (
        'Albion Cafe', '1043 Abbott Kinney Blvd, Venice, CA, 90291', None, None)
    # Called "Venice Arts" but not at 13445 Beach Ave: its coordinates are not trusted.
    assert s._item_venue({'location': PRIVATE}) == (
        'Venice Arts', 'Private Venue in Venice', None, None)


@pytest.mark.unit
def test_past_events_are_dropped(mock_geocoding_service):
    assert _run([_item('Old Show', _day(-5), 'old')]) == []
