"""
Unit tests for the Holocaust Museum LA scraper (shared Wix Events parser).

The parser's edge cases are covered in test_sam_first_scraper.py; these tests
cover what is specific here: the venue, the /event-details/ URL path and the
classified (not forced) category.
"""
import pytest

from src.scrapers.wix_events import WixEventsScraper
from src.scrapers.holocaust_museum_la import HolocaustMuseumLAScraper
from tests.unit.wix_helpers import future, home_page, raw_event, run

LISTING = HolocaustMuseumLAScraper.LISTING_URL
GOLDRICH = dict(venue='The Goldrich Cultural Center', address='100 The Grove Dr, Los Angeles, CA 90036, USA',
                lat=34.0746644, lng=-118.3553872)


@pytest.mark.unit
def test_parses_goldrich_event(mock_geocoding_service):
    when = future(8, hour=19, minute=0)
    page = home_page([raw_event('lola-evening', 'LOLA Evening Performance', when, hours=2,
                                price=None, **GOLDRICH)])

    [e] = run(HolocaustMuseumLAScraper(), {LISTING: page})

    assert issubclass(HolocaustMuseumLAScraper, WixEventsScraper)
    assert e.event_date == when
    assert e.url == 'https://www.holocaustmuseumla.org/event-details/lola-evening'
    assert e.venue_name == 'The Goldrich Cultural Center'
    assert (e.latitude, e.longitude) == (34.0746644, -118.3553872)
    assert e.price is None and e.price_note == '' and not e.is_free
    assert e.category  # classified by create_event, not forced
    assert e.region == 'westside'


@pytest.mark.unit
def test_drops_past_and_undated_events(mock_geocoding_service):
    page = home_page([
        raw_event('old', 'Old Talk', future(-5), **GOLDRICH),
        raw_event('tbd', 'Date TBD', future(5), tbd=True, **GOLDRICH),
        raw_event('ok', 'Film Screening', future(6), **GOLDRICH),
    ])

    assert [e.title for e in run(HolocaustMuseumLAScraper(), {LISTING: page})] == ['Film Screening']


@pytest.mark.unit
def test_empty_page_yields_nothing(mock_geocoding_service):
    assert run(HolocaustMuseumLAScraper(), {LISTING: '<html></html>'}) == []
