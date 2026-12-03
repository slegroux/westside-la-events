"""
Unit tests for the Visit West Hollywood scraper and the per-event region
override on BaseScraper.create_event.

Fully offline: fetch_json is replaced with canned WordPress REST pages, and the
geocoder is a stub. Timestamps are built with zoneinfo relative to today, so
the tests don't depend on PST/PDT.
"""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from src.scrapers.base import BaseScraper
from src.scrapers.visit_weho import VisitWestHollywoodScraper

LA = ZoneInfo('America/Los_Angeles')


def _ts(days, hour=20):
    dt = (datetime.now(LA) + timedelta(days=days)).replace(
        hour=hour, minute=0, second=0, microsecond=0)
    return int(dt.timestamp())


def _venue(vid, name, address, lat='', lng='', city='West Hollywood'):
    return {'id': vid, 'name': name, 'meta': {
        'vwh_venue_address': address, 'vwh_venue_city': city,
        'vwh_venue_state': 'CA', 'vwh_venue_zip': '90069',
        'vwh_venue_lat': lat, 'vwh_venue_lng': lng}}


VENUES = [
    # Inside the Westside box (lat < 34.09).
    _venue(1, 'The London West Hollywood', '1020 N. San Vicente Blvd.', '34.0897641', '-118.3851819'),
    # North of the box edge: Beyond tab.
    _venue(2, 'Whisky A Go Go', '8901 W Sunset Blvd', '34.0908464', '-118.3857404'),
    # Venues with their own scraper.
    _venue(3, 'The Roxy Theatre', '9009 W. Sunset Blvd.', '34.0908645', '-118.3879663'),
    _venue(4, 'Troubadour', '9081 Santa Monica Boulevard', '34.0816229', '-118.3893577'),
    # Outside LA County.
    _venue(5, 'Faraway Hall', '1 Main St', '32.7157', '-117.1611', city='San Diego'),
    # No coordinates in the feed: geocoded once.
    _venue(6, 'The Peppermint Club', '8713 Beverly Blvd.'),
]

CATEGORIES = [
    {'id': 10, 'name': 'Comedic Events'},
    {'id': 11, 'name': 'Concert / Music Festival'},
    {'id': 12, 'name': 'Theatre &amp; Performing Arts'},
    {'id': 13, 'name': 'Cultural / Community'},
]


def _item(eid, title, venue, start, end=None, cats=(11,), **meta):
    m = {
        'vwh_event_start_ts': start,
        'vwh_event_end_ts': end if end is not None else start + 3 * 3600,
        'vwh_event_timezone': 'America/Los_Angeles',
        'vwh_event_status': 'scheduled',
        'vwh_event_ignored': False,
        'vwh_event_dates_tba': False,
        'vwh_event_price': '',
        'vwh_event_is_free': False,
        'vwh_event_sold_out': False,
        'vwh_event_image_url': f'https://img.example/{eid}.png',
    }
    m.update(meta)
    return {
        'id': eid,
        'link': f'https://www.visitwesthollywood.com/events/{eid}/',
        'title': {'rendered': title},
        'content': {'rendered': '<p>Doors at 7 &amp; show at 8.</p>'},
        'meta': m,
        'venue': [venue],
        'event_category': list(cats),
    }


class _Geocoder:
    def __init__(self):
        self.calls = []

    def geocode_with_fallback(self, address, venue_name=None):
        self.calls.append(venue_name)
        return (34.0768, -118.3870)  # Beverly Blvd, WeHo: inside the box


def _scraper(items, monkeypatch=None):
    scraper = VisitWestHollywoodScraper()
    scraper.geocoding_service = _Geocoder()

    def fetch_json(url, json_body=None, headers=None, method='POST', retry=2):
        assert method == 'GET'
        if '/venue?' in url:
            return VENUES
        if '/event_category?' in url:
            return CATEGORIES
        raise AssertionError(url)

    scraper.fetch_json = fetch_json
    # Event pages come with the feed's X-WP-TotalPages count.
    scraper._events_page = lambda page: (items, 1) if page == 1 else (None, None)
    return scraper


@pytest.mark.unit
def test_parses_item_and_decides_region_per_venue():
    items = [
        _item(100, 'Jazz at the London', 1, _ts(5), cats=(11,), vwh_event_is_free=True),
        _item(101, 'Rock Night', 2, _ts(6, hour=21), cats=(11,)),
    ]
    events = {e.title: e for e in _scraper(items).scrape()}
    london, whisky = events['Jazz at the London'], events['Rock Night']
    assert (london.region, whisky.region) == ('westside', 'beyond')
    assert london.category == 'Music'
    assert london.is_free is True and london.price_note == ''
    assert london.event_date.hour == 20 and london.event_date.tzinfo is None
    assert london.end_date == london.event_date + timedelta(hours=3)
    assert london.description == 'Doors at 7 & show at 8.'
    assert london.url == 'https://www.visitwesthollywood.com/events/100/'
    assert (london.latitude, london.longitude) == (34.0897641, -118.3851819)
    assert whisky.event_date.hour == 21


@pytest.mark.unit
def test_skips_venues_with_their_own_scraper(caplog):
    items = [
        _item(100, 'Roxy Show', 3, _ts(5)),
        _item(101, 'Troubadour Show', 4, _ts(5)),
        _item(102, 'Whisky Show', 2, _ts(5)),
    ]
    with caplog.at_level('INFO'):
        events = _scraper(items).scrape()
    assert [e.title for e in events] == ['Whisky Show']
    assert "'venue': 2" in caplog.text


@pytest.mark.unit
def test_drops_past_cancelled_and_undated_items():
    items = [
        _item(100, 'Yesterday', 1, _ts(-2)),
        _item(101, 'Cancelled', 1, _ts(5), vwh_event_status='cancelled'),
        _item(102, 'TBA', 1, _ts(5), vwh_event_dates_tba=True),
        _item(103, 'No timestamp', 1, 0),
        _item(104, 'Kept', 1, _ts(5)),
    ]
    assert [e.title for e in _scraper(items).scrape()] == ['Kept']


@pytest.mark.unit
def test_drops_venues_outside_la_county():
    items = [_item(100, 'San Diego Show', 5, _ts(5)), _item(101, 'Kept', 1, _ts(5))]
    assert [e.title for e in _scraper(items).scrape()] == ['Kept']


@pytest.mark.unit
def test_geocodes_venue_without_coordinates_once():
    items = [_item(100 + i, f'Show {i}', 6, _ts(5 + i)) for i in range(3)]
    scraper = _scraper(items)
    events = scraper.scrape()
    assert len(events) == 3
    assert {e.region for e in events} == {'westside'}
    assert scraper.geocoding_service.calls == ['The Peppermint Club']


@pytest.mark.unit
def test_end_date_rules_and_price_flags():
    items = [
        _item(100, 'Weekend Market', 1, _ts(5), end=_ts(7)),
        _item(101, 'Bogus Span', 1, _ts(5), end=_ts(50)),
        _item(102, 'No End', 1, _ts(5), end=0),
        _item(103, 'Sold Out', 1, _ts(6), vwh_event_sold_out=True),
        _item(104, 'Priced', 1, _ts(6), vwh_event_price='$25'),
    ]
    events = {e.title: e for e in _scraper(items).scrape()}
    assert events['Weekend Market'].end_date == events['Weekend Market'].event_date + timedelta(days=2)
    assert events['Bogus Span'].end_date is None
    assert events['No End'].end_date is None
    assert events['Sold Out'].price is None and events['Sold Out'].price_note == 'Sold out'
    assert events['Priced'].price == 25.0


@pytest.mark.unit
def test_feed_categories_map_to_ours():
    items = [
        _item(100, 'Stand-up', 1, _ts(5), cats=(10,)),
        _item(101, 'A Play', 1, _ts(5), cats=(12,)),
        _item(102, 'Block Party', 1, _ts(5), cats=(13,)),
        _item(103, 'Both', 1, _ts(5), cats=(11, 10)),
    ]
    got = {e.title: e.category for e in _scraper(items).scrape()}
    assert got == {'Stand-up': 'Comedy', 'A Play': 'Theater',
                   'Block Party': 'Community', 'Both': 'Comedy'}


@pytest.mark.unit
def test_empty_or_unreachable_feed_returns_nothing():
    scraper = _scraper([])
    assert scraper.scrape() == []
    scraper.fetch_json = lambda *a, **k: None
    scraper._events_page = lambda page: (None, None)
    assert scraper.scrape() == []


@pytest.mark.unit
def test_a_failed_later_page_returns_nothing_so_stored_events_are_kept():
    # The runner deletes stored upcoming events a run doesn't return, so a
    # partial feed must not come back as a (short) list.
    scraper = _scraper([])
    good = [_item(1, 'Page One Show', 1, _ts(5))]
    scraper._events_page = lambda page: (good, 3) if page == 1 else (None, None)
    assert scraper.scrape() == []


# --- BaseScraper.create_event region override ---------------------------------

class _Plain(BaseScraper):
    def scrape(self):
        return []


def _make(scraper, lat, lng, **kw):
    return scraper.create_event(
        title='Show', venue_name='V', address='1 St', latitude=lat, longitude=lng,
        event_date=datetime.now() + timedelta(days=3), **kw)


@pytest.mark.unit
def test_create_event_region_defaults_to_class_region():
    plain = _Plain('T1')
    assert _make(plain, 34.0897, -118.3851).region == 'westside'
    assert _make(plain, 34.1016, -118.3410) is None  # Hollywood: outside the box

    class Beyond(_Plain):
        REGION = 'beyond'
    assert _make(Beyond('T2'), 34.1016, -118.3410).region == 'beyond'


@pytest.mark.unit
def test_create_event_region_override():
    westside_default = _Plain('T3')
    event = _make(westside_default, 34.1016, -118.3410, region='beyond')
    assert event is not None and event.region == 'beyond'
    # Beyond validation still rejects points outside LA County.
    assert _make(westside_default, 32.7157, -117.1611, region='beyond') is None

    class Beyond(_Plain):
        REGION = 'beyond'
    # An explicit 'westside' applies the Westside fence even to a beyond scraper.
    forced = Beyond('T4')
    assert _make(forced, 34.1016, -118.3410, region='westside') is None
    assert _make(forced, 34.0897, -118.3851, region='westside').region == 'westside'


@pytest.mark.unit
def test_placeholder_titles_are_dropped():
    items = [_item(110, 'Artist & Date to be Announced', 1, _ts(5)), _item(111, 'Real Show', 1, _ts(6))]
    assert [e.title for e in _scraper(items).scrape()] == ['Real Show']


@pytest.mark.unit
def test_weho_street_venue_geocoded_elsewhere_is_placed_at_the_city_centre():
    """The geocoder resolves "Santa Monica Boulevard" to Santa Monica (seen live)."""
    from src.scrapers.visit_weho import WEHO_CENTER
    street = _venue(7, 'Santa Monica Boulevard', 'Santa Monica Blvd., Doheny Dr. to La Cienega Blvd.')
    scraper = _scraper([_item(120, 'Halloween Carnaval', 7, _ts(5))])
    base_fetch = scraper.fetch_json
    scraper.fetch_json = lambda url, **k: (VENUES + [street]) if '/venue?' in url else base_fetch(url, **k)

    class _ToSantaMonica:
        def geocode_with_fallback(self, address, venue_name=None):
            return (34.0377, -118.4689)
    scraper.geocoding_service = _ToSantaMonica()

    (e,) = scraper.scrape()
    assert (e.latitude, e.longitude) == WEHO_CENTER
    assert e.region == 'westside'
