"""
Unit tests for the Birds of a Feather Jazz Lounge scraper (Wix Events).

Fully offline: fetch_page/prefetch_pages are replaced with a hand-built copy of
the Wix home page (embedded events JSON). Dates are generated relative to today
in LA-local time. The fixtures reproduce the two quirks of this install: the
Wix location pin is in San Francisco, and external registration (type 3) comes
with ``soldOut: true`` on every event.
"""
import pytest

from src.scrapers.birds_of_a_feather import BirdsOfAFeatherScraper
from tests.unit.wix_helpers import event_page, future, home_page, raw_event, run, sitemap

HOME = BirdsOfAFeatherScraper.LISTING_URL
SITEMAP = BirdsOfAFeatherScraper.SITEMAP_URL
BASE = BirdsOfAFeatherScraper.BASE_URL


def _birds_event(slug, title, start, **kw):
    raw = raw_event(
        slug, title, start, lat=37.7749295, lng=-122.4194155, price=None, sold_out=True,
        venue='Birds of a Feather Jazz Lounge - Au Lac',
        address='710 W. 1st Street, Los Angeles, CA 90012', **kw,
    )
    raw['registration']['type'] = 3  # Wix "external" registration
    return raw


@pytest.mark.unit
def test_parses_event_with_fixed_venue_and_beyond_region(mock_geocoding_service):
    """The SF pin is ignored; the venue's own coordinates, region and URL path are used."""
    when = future(10, hour=19, minute=0)
    page = home_page([_birds_event('jkl-trio', 'JKL Trio', when)])

    events = run(BirdsOfAFeatherScraper(), {HOME: page})

    assert len(events) == 1
    e = events[0]
    assert e.title == 'JKL Trio'
    assert e.event_date == when and e.event_date.tzinfo is None
    assert e.url == 'https://www.birdsofafeatherjazzlounge.com/event-details/jkl-trio'
    assert e.category == 'Music'
    assert e.venue_name == 'Birds of a Feather Jazz Lounge'
    assert e.address == '710 W 1st St, Los Angeles, CA 90012'
    assert abs(e.latitude - 34.0564534) < 1e-6 and abs(e.longitude + 118.2500956) < 1e-6
    assert e.region == 'beyond'


@pytest.mark.unit
def test_external_registration_is_not_sold_out(mock_geocoding_service):
    """soldOut=true on an externally registered event must not become 'Sold out'."""
    page = home_page([_birds_event('quartet', 'Quartet Night', future(5))])

    (e,) = run(BirdsOfAFeatherScraper(), {HOME: page})

    assert e.price is None and e.price_note == '' and not e.is_free


@pytest.mark.unit
def test_wix_ticketed_sold_out_still_reported(mock_geocoding_service):
    """Real Wix ticketing (type 2) keeps its sold-out flag."""
    raw = raw_event('sold', 'Sold Show', future(5), sold_out=True, price=None)

    (e,) = run(BirdsOfAFeatherScraper(), {HOME: home_page([raw])})

    assert e.price_note == 'Sold out'


@pytest.mark.unit
def test_drops_past_and_undated_events(mock_geocoding_service):
    page = home_page([
        _birds_event('keep', 'Kept Show', future(3)),
        _birds_event('old', 'Old Show', future(-4)),
        _birds_event('tbd', 'Undated Show', future(6), tbd=True),
    ])

    events = run(BirdsOfAFeatherScraper(), {HOME: page})

    assert [e.title for e in events] == ['Kept Show']


@pytest.mark.unit
def test_empty_or_unrecognised_page_yields_nothing(mock_geocoding_service):
    assert run(BirdsOfAFeatherScraper(), {}) == []
    assert run(BirdsOfAFeatherScraper(), {HOME: '<html><body>Coming soon</body></html>'}) == []
    assert run(BirdsOfAFeatherScraper(), {HOME: home_page([])}) == []


@pytest.mark.unit
def test_has_more_reads_overflow_from_event_details_sitemap(mock_geocoding_service):
    """Birds' pages live under /event-details/, not /events/; the sitemap regex
    must follow EVENT_PATH or the overflow events are silently lost."""
    page = home_page([_birds_event('listed', 'Listed Show', future(20))], has_more=True)
    smap = sitemap(
        [('listed', '2026-10-26'), ('later-show', '2026-11-10'), ('old-show', '2024-01-01')],
        base=BASE, path='/event-details',
    )
    pages = {
        HOME: page,
        SITEMAP: smap,
        f'{BASE}/event-details/later-show': event_page('Later Show', future(40), low='28'),
        f'{BASE}/event-details/old-show': event_page('Old Show', future(50)),
    }

    events = run(BirdsOfAFeatherScraper(), pages)

    assert sorted(e.title for e in events) == ['Later Show', 'Listed Show']
    later = next(e for e in events if e.title == 'Later Show')
    assert later.url == f'{BASE}/event-details/later-show'
    assert later.event_date == future(40)
    assert abs(later.latitude - BirdsOfAFeatherScraper.VENUE_LAT) < 1e-6
