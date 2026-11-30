"""
Unit tests for the SPARC scraper (shared Tribe Events Calendar parser).

Fully offline: fetch_json is replaced with a hand-built Tribe API page shaped
like the live payload (venue records without coordinates). Dates are relative
to today.
"""
from datetime import datetime, timedelta

import pytest

from src.scrapers.sparc import SparcScraper
from src.utils.geo_filter import is_in_coverage_area

HQ = {
    'venue': 'Social and Public Art Resource Center', 'address': '685 N. Venice Blvd.',
    'city': 'Venice', 'state': 'CA', 'stateprovince': 'CA', 'zip': '90291',
}
BERGAMOT = {
    'venue': 'SPARC at Bergamot Station', 'address': '2525 Michigan Ave Unit B1',
    'city': 'Santa Monica', 'zip': '90404',
}


def _day(offset, hour=14):
    return (datetime.now() + timedelta(days=offset)).replace(
        hour=hour, minute=0, second=0, microsecond=0)


def _event(eid, title, start, venue, cost='Free', categories=('Workshop',)):
    return {
        'id': eid,
        'title': title,
        'description': '<p>Open to all.</p>',
        'excerpt': '',
        'start_date': start.strftime('%Y-%m-%d %H:%M:%S'),
        'end_date': (start + timedelta(hours=3)).strftime('%Y-%m-%d %H:%M:%S'),
        'url': f'https://sparcinla.org/event/e{eid}/',
        'cost': cost,
        'image': False,
        'categories': [{'name': c} for c in categories],
        'venue': venue,
    }


def _run(events):
    scraper = SparcScraper()
    scraper.fetch_json = lambda url, method='GET', **kw: {'events': events, 'total_pages': 1}
    return scraper.scrape()


@pytest.mark.unit
def test_venues_map_to_fixed_addresses_without_geocoding(mock_geocoding_service):
    events = _run([
        _event(1, '[Workshop] Monoprinting', _day(5), HQ),
        _event(2, '2026 Holiday Sale &#038; Open House', _day(7), BERGAMOT, categories=('Opening',)),
    ])

    assert [e.title for e in events] == ['[Workshop] Monoprinting', '2026 Holiday Sale & Open House']
    hq, bergamot = events
    assert hq.address == '685 Venice Blvd, Venice, CA 90291'
    assert abs(hq.latitude - 33.9904838) < 1e-6
    assert bergamot.address == '2525 Michigan Ave Unit B1, Santa Monica, CA 90404'
    assert abs(bergamot.latitude - 34.0283044) < 1e-6
    for e in events:
        assert is_in_coverage_area(e.latitude, e.longitude)
        assert e.region == 'westside'


@pytest.mark.unit
def test_free_events_are_flagged_and_paid_ones_keep_their_price(mock_geocoding_service):
    events = _run([
        _event(1, 'Free Open House', _day(3), BERGAMOT, cost='Free'),
        _event(2, 'Paid Print Class', _day(4), HQ, cost='$45'),
        _event(3, 'Price Not Listed', _day(5), HQ, cost=''),
    ])

    free, paid, unknown = events
    assert free.is_free and free.price_note == 'Free'
    assert not paid.is_free and paid.price == 45.0
    assert not unknown.is_free and unknown.price_note == ''


@pytest.mark.unit
def test_categories_and_past_events(mock_geocoding_service):
    events = _run([
        _event(1, '[Workshop] Monoprinting', _day(5), HQ),
        _event(2, 'Community Altars Closing', _day(6), HQ, categories=('Exhibition',)),
        _event(3, 'Yesterday', _day(-2), HQ),
    ])

    assert [(e.title, e.category) for e in events] == [
        ('[Workshop] Monoprinting', 'Education'),
        ('Community Altars Closing', 'Art'),
    ]


@pytest.mark.unit
def test_empty_calendar_returns_nothing(mock_geocoding_service):
    assert _run([]) == []
