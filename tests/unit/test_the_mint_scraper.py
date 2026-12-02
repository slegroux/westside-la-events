"""
Unit tests for The Mint scraper.

Fully offline: fetch_page and prefetch_pages are replaced with a hand-built
homepage (links to /listing/<slug>/) and listing pages carrying Event JSON-LD,
a lineup panel and a tickets table. Dates are generated relative to today; the
JSON-LD startDate is written with the real LA UTC offset via zoneinfo, so the
tests do not depend on PST/PDT.
"""
import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from src.scrapers.the_mint import TheMintScraper

LA = ZoneInfo('America/Los_Angeles')
HOME = 'https://themintla.com/'


def _future(days=10, hour=19, minute=45):
    return (datetime.now() + timedelta(days=days)).replace(
        hour=hour, minute=minute, second=0, microsecond=0
    )


def _url(slug):
    return f'https://themintla.com/listing/{slug}/'


def _listing(name, doors, lineup=(), tickets=(), ld=True, slug=None, **ld_extra):
    """A listing page. lineup: [(label, 'H:MM PM')]; tickets: [(label, '$15.00')]."""
    obj = {
        '@context': 'https://schema.org',
        '@type': 'Event',
        'name': name,
        'startDate': doors.replace(tzinfo=LA).isoformat(),
        # The site's endDate can precede startDate; it must be ignored.
        'endDate': (doors - timedelta(hours=18)).replace(tzinfo=LA).isoformat(),
        'url': _url(slug or name.lower().replace(' ', '-')),
        'description': 'A great night of music...',
        'image': 'https://themintla.com/wp-content/uploads/poster.jpg',
    }
    obj.update(ld_extra)
    items = ''.join(
        f'<div class="singleListing__lineupListItem">\n   {label}   \n  - {time}  </div>'
        for label, time in lineup
    )
    rows = ''.join(
        '<div class="ticketsTable__row"><div>'
        f'<span class="plotDisplayBlock">{label}</span>'
        f'<span class="plotDisplayBlock ticketsTable__price">\n  {price}  </span>'
        '</div></div>'
        for label, price in tickets
    )
    head = f'<script type="application/ld+json">{json.dumps(obj)}</script>' if ld else ''
    return (
        f'<html><head>{head}</head><body>'
        f'<div class="singleListing__panel singleListing__lineup">'
        f'<div class="singleListing__lineupList"><div class="singleListing__lineupListItem">'
        f'Decoy Headliner</div></div></div>'
        f'<div class="singleListing__panel singleListing__lineup">{items}</div>'
        f'<div class="ticketsTable"><h4>Tickets</h4>{rows}</div>'
        f'</body></html>'
    )


def _home(*slugs):
    links = ''.join(f'<a href="{_url(s)}">x</a><a href="{_url(s)}">y</a>' for s in slugs)
    return f'<html><body>{links}<a href="https://themintla.com/about/">About</a></body></html>'


def _run(home, pages):
    scraper = TheMintScraper()
    fetched = []

    def fetch_page(url, retry=3):
        fetched.append(url)
        return home if url == HOME else pages.get(url)

    scraper.fetch_page = fetch_page
    scraper.prefetch_pages = lambda urls, max_concurrent=5: None
    events = scraper.scrape()
    return events, fetched


@pytest.mark.unit
def test_parse_show_time_description_price_and_fields(mock_geocoding_service):
    doors = _future(hour=19, minute=45)
    page = _listing(
        'Sqwerv w Shaky Feelin', doors,
        lineup=[('Doors open', '7:45 PM'), ('Shaky Feelin', '8:30 PM'), ('Sqwerv', '9:30 PM')],
        tickets=[('General Admission', '$15.00'), ('GA Presale WITH CODE', '$12.00')],
        slug='sqwerv',
    )

    events, _ = _run(_home('sqwerv'), {_url('sqwerv'): page})

    assert len(events) == 1
    e = events[0]
    assert e.title == 'Sqwerv w Shaky Feelin'
    # startDate is the doors time; the first set time is the show time.
    assert e.event_date == doors.replace(hour=20, minute=30) and e.event_date.tzinfo is None
    assert e.end_date is None
    assert e.description.startswith(
        'Doors 7:45 PM. Sets: Shaky Feelin 8:30 PM, Sqwerv 9:30 PM\nA great night of music'
    )
    assert e.price == 12.0 and e.price_note == '$12–$15' and not e.is_free
    assert e.url == _url('sqwerv')
    assert e.image_url.endswith('poster.jpg')
    assert e.category == 'Music'
    assert e.venue_name == 'The Mint'
    assert e.address == '6010 W Pico Blvd, Los Angeles, CA 90035'
    assert e.region == 'westside'  # Pico/Mid-City is inside the Westside box


@pytest.mark.unit
def test_addons_are_left_out_of_the_price_and_single_price_has_no_note(mock_geocoding_service):
    doors = _future(hour=19, minute=30)
    page = _listing(
        'Rebirth Brass Band', doors,
        lineup=[('Doors open', '7:30 PM'), ('Rebirth Brass Band', '10:30 PM')],
        tickets=[
            ('General Admission', '$30.00'),
            ('Table for 2 - Add ON', '$60.00'),
            ('VIP BOOTH FOR UP TO 6', '$150.00'),
        ],
        slug='rebirth',
    )

    events, _ = _run(_home('rebirth'), {_url('rebirth'): page})

    e = events[0]
    assert e.price == 30.0 and e.price_note == ''
    assert e.event_date == doors.replace(hour=22, minute=30)


@pytest.mark.unit
def test_free_show_and_no_ticket_table(mock_geocoding_service):
    free = _listing('Free Night', _future(5), tickets=[('General Admission', '$0.00')], slug='free')
    none = _listing('Door Only', _future(6), slug='door')

    events, _ = _run(_home('free', 'door'), {_url('free'): free, _url('door'): none})
    by_title = {e.title: e for e in events}

    assert by_title['Free Night'].is_free and by_title['Free Night'].price is None
    assert by_title['Door Only'].price is None and by_title['Door Only'].price_note == ''
    assert not by_title['Door Only'].is_free


@pytest.mark.unit
def test_no_lineup_or_set_before_doors_keeps_the_start_date(mock_geocoding_service):
    doors = _future(hour=20, minute=0)
    bare = _listing('Bare Show', doors, slug='bare')
    odd = _listing('Odd Show', doors, lineup=[('Opener', '6:00 PM')], slug='odd')

    events, _ = _run(_home('bare', 'odd'), {_url('bare'): bare, _url('odd'): odd})

    assert [e.event_date for e in events] == [doors, doors]
    assert events[0].description == 'A great night of music...'


@pytest.mark.unit
def test_past_event_unreachable_page_and_missing_jsonld_are_dropped(mock_geocoding_service):
    pages = {
        _url('old'): _listing('Old Show', _future(-4), slug='old'),
        _url('nold'): _listing('No LD', _future(8), ld=False, slug='nold'),
        _url('ok'): _listing('Good Show', _future(9), slug='ok'),
    }

    events, _ = _run(_home('old', 'nold', 'gone', 'ok'), pages)

    assert [e.title for e in events] == ['Good Show']


@pytest.mark.unit
def test_listing_links_are_deduplicated_and_capped(mock_geocoding_service):
    slugs = [f'show-{i}' for i in range(TheMintScraper.MAX_LISTINGS + 5)]
    pages = {_url(s): _listing(f'Show {s}', _future(3), slug=s) for s in slugs}

    events, fetched = _run(_home(*slugs), pages)

    listing_fetches = [u for u in fetched if '/listing/' in u]
    assert len(listing_fetches) == TheMintScraper.MAX_LISTINGS
    assert len(set(listing_fetches)) == len(listing_fetches)


@pytest.mark.unit
@pytest.mark.parametrize('home', [None, '', '<html><body>No shows linked</body></html>'])
def test_unrecognised_or_empty_homepage_returns_nothing(mock_geocoding_service, home):
    events, _ = _run(home, {})

    assert events == []
