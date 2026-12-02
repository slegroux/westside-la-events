"""
Unit tests for the MOLAA scraper (Squarespace events collection, Long Beach).

Fully offline: fetch_page is replaced with a hand-built copy of the collection's
``?format=json`` feed. Dates are relative to today; epoch milliseconds are built
with zoneinfo, so nothing depends on PST/PDT.
"""
import json
from datetime import timedelta
from zoneinfo import ZoneInfo

import pytest

from src.scrapers.molaa import MOLAAScraper
from src.scrapers.weekly import la_now

LA = ZoneInfo('America/Los_Angeles')


def _ms(dt):
    return int(dt.replace(tzinfo=LA).timestamp() * 1000)


def _day(days, hour=14):
    return (la_now() + timedelta(days=days)).replace(
        hour=hour, minute=0, second=0, microsecond=0)


def _item(title, start, slug, categories=('Free', 'Onsite'), end=None):
    return {
        'title': title,
        'startDate': _ms(start),
        'endDate': _ms(end or start + timedelta(hours=1)),
        'fullUrl': f'/events/{slug}',
        'assetUrl': 'https://images.squarespace-cdn.com/m.jpg',
        'excerpt': '<p>Fifty-minute tour.</p>',
        'categories': list(categories),
        'location': {'addressTitle': 'Museum of Latin American Art',
                     'addressLine1': '628 Alamitos Avenue'},
    }


def _run(items, raw=None):
    s = MOLAAScraper()

    def fetch_page(url, retry=3):
        assert url == 'https://molaa.org/events?format=json'
        return raw if raw is not None else json.dumps({'upcoming': items, 'past': []})

    s.fetch_page = fetch_page
    return s.scrape()


@pytest.mark.unit
def test_parses_a_tour_into_the_beyond_region(mock_geocoding_service):
    start = _day(5)
    (e,) = _run([_item('Docent led Saturday Tour - December', start, 'saturday-december')])
    assert e.title == 'Docent led Saturday Tour - December'
    assert e.event_date == start and e.end_date == start + timedelta(hours=1)
    assert e.url == 'https://molaa.org/events/saturday-december'
    assert e.venue_name == 'Museum of Latin American Art'
    assert e.address == '628 Alamitos Ave, Long Beach, CA 90802'
    assert (e.latitude, e.longitude) == (MOLAAScraper.VENUE_LAT, MOLAAScraper.VENUE_LNG)
    assert e.region == 'beyond'
    assert e.price is None and not e.is_free and e.price_note == ''


@pytest.mark.unit
def test_members_only_items_are_dropped(mock_geocoding_service):
    events = _run([
        _item('MOLAA Members Book Club', _day(6), 'book-club',
              categories=('Community Event', 'Free', 'Members only event')),
        _item('Corner Garden Workshop', _day(7), 'garden', categories=('Community Workshop',)),
    ])
    assert [e.title for e in events] == ['Corner Garden Workshop']


@pytest.mark.unit
def test_two_day_expo_keeps_its_end_date(mock_geocoding_service):
    start = _day(4, hour=11)
    end = start + timedelta(days=1, hours=7)
    (e,) = _run([_item('Latino Comics Expo', start, 'expo', end=end)])
    assert e.event_date == start and e.end_date == end


@pytest.mark.unit
def test_past_events_are_dropped(mock_geocoding_service):
    assert _run([_item('Old Tour', _day(-5), 'old')]) == []


@pytest.mark.unit
def test_empty_or_unrecognised_feed_returns_nothing(mock_geocoding_service):
    assert _run([]) == []
    assert _run([], raw='<html>blocked</html>') == []
