"""
Location handling in the UCLA community-calendar scraper (offline).

Cards with no location, an online location, or a bare building name must land
on the Westwood campus; "Los Angeles, CA 90095" geocodes to downtown LA and
used to drop them all as outside the Westside.
"""
from bs4 import BeautifulSoup

from src.scrapers.ucla import UCLAScraper, UCLA_CAMPUS


def _card(location=None, virtual=False):
    loc = f'<div class="event-card-location">{location}</div>' if location is not None else ''
    virt = '<div class="event-card-virtuallocation">Zoom</div>' if virtual else ''
    html = (
        '<div class="event-card">'
        '<div class="event-card-summary"><a href="/event/123">Test Talk</a></div>'
        '<div class="event-card-time" data-event-start="2099-03-01T18:00:00"></div>'
        f'{loc}{virt}'
        '</div>'
    )
    return BeautifulSoup(html, 'html.parser').select_one('.event-card')


class _Recorder:
    """Geocoder stub that records lookups and places everything downtown."""

    def __init__(self, coords=(34.0537, -118.2428)):
        self.cache = {}
        self.calls = []
        self.coords = coords

    def geocode_with_fallback(self, address, venue_name=None):
        self.calls.append(address)
        return self.coords


def _scraper(geocoder):
    scraper = UCLAScraper()
    scraper.geocoding_service = geocoder
    return scraper


def test_card_without_location_is_placed_on_campus():
    geo = _Recorder()
    event = _scraper(geo)._parse_card(_card())
    assert event is not None
    assert (event.latitude, event.longitude) == UCLA_CAMPUS
    assert geo.calls == []


def test_online_card_is_placed_on_campus():
    event = _scraper(_Recorder())._parse_card(_card('Zoom', virtual=True))
    assert event is not None
    assert (event.latitude, event.longitude) == UCLA_CAMPUS


def test_bare_building_name_is_placed_on_campus():
    geo = _Recorder()
    event = _scraper(geo)._parse_card(_card('Powell 186'))
    assert event is not None
    assert event.venue_name == 'Powell 186'
    assert (event.latitude, event.longitude) == UCLA_CAMPUS
    assert geo.calls == []


def test_off_campus_city_listing_is_still_geocoded_and_dropped():
    geo = _Recorder(coords=(38.5816, -121.4944))  # Sacramento
    event = _scraper(geo)._parse_card(_card('Touchstone Brewery • Sacramento California'))
    assert event is None
    assert geo.calls == ['Touchstone Brewery • Sacramento California']


def test_known_off_campus_venue_is_geocoded_from_its_address():
    geo = _Recorder(coords=(34.0597, -118.4434))  # Westwood Village
    event = _scraper(geo)._parse_card(_card('Hammer Museum'))
    assert event is not None
    assert geo.calls and '10899 Wilshire Blvd' in geo.calls[0]
    assert (event.latitude, event.longitude) == (34.0597, -118.4434)


def test_hybrid_card_follows_its_physical_location():
    geo = _Recorder(coords=(33.7701, -118.1937))  # Long Beach
    event = _scraper(geo)._parse_card(_card('Watch Me! Sports Bar • Long Beach', virtual=True))
    assert event is None
    assert geo.calls == ['Watch Me! Sports Bar • Long Beach']


def test_bare_stadium_name_is_geocoded_in_los_angeles():
    geo = _Recorder(coords=(34.1613, -118.1677))  # Pasadena
    event = _scraper(geo)._parse_card(_card('Rose Bowl'))
    assert event is None
    assert geo.calls == ['Rose Bowl, Los Angeles, CA']


def test_comma_location_is_geocoded_verbatim():
    geo = _Recorder(coords=(34.2700, -118.7800))  # Simi Valley
    event = _scraper(geo)._parse_card(_card('Iceoplex, Simi Valley'))
    assert event is None
    assert geo.calls == ['Iceoplex, Simi Valley']
