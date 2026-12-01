"""
Unit tests for the Alva's Showroom scraper (Tribe Events API, jazz filter).

Offline: fetch_json is replaced with a crafted Tribe payload. Covers the jazz
keyword filter on title and description, cancelled and past events, the
HTML-escaped cost, and the fixed venue (the API record has no coordinates).
"""
from datetime import datetime, timedelta

import pytest

from src.scrapers.alvas_showroom import AlvasShowroomScraper


def _event(eid, title, days, description='', cost='&#036;30.00'):
    start = (datetime.now() + timedelta(days=days)).replace(hour=20, minute=0, second=0, microsecond=0)
    return {
        'id': eid,
        'title': title,
        'description': f'<div class="fusion-text"><p>{description}</p></div>',
        'excerpt': '',
        'start_date': start.strftime('%Y-%m-%d %H:%M:%S'),
        'end_date': start.strftime('%Y-%m-%d %H:%M:%S'),
        'url': f'https://alvasshowroom.com/event/{eid}/',
        'cost': cost,
        'venue': {'venue': 'Alvas Showroom', 'address': '1417 W 8th Street',
                  'city': 'San Pedro', 'state': 'CA'},
        'categories': [],
    }


def _scrape(events):
    scraper = AlvasShowroomScraper()
    scraper.fetch_json = lambda url, **kw: {'events': events, 'total_pages': 1}
    return scraper.scrape()


@pytest.mark.unit
def test_keeps_only_jazz_by_title_or_description(mock_geocoding_service):
    events = _scrape([
        _event('trio', 'Adam Hersh Trio ft. Gary Novak', 10),
        _event('desc', 'MOHINI DEY', 11, description='A bassist rooted in jazz fusion.'),
        _event('big', 'The Baker Brothers Jazz Orchestra', 12),
        _event('tribute', 'Shine On, The Live Pink Floyd Experience', 13,
               description='The sound of a stadium rock show.'),
        _event('celtic', 'A Celtic Christmas', 14),
    ])

    assert [e.title for e in events] == [
        'Adam Hersh Trio ft. Gary Novak', 'MOHINI DEY', 'The Baker Brothers Jazz Orchestra',
    ]


@pytest.mark.unit
def test_event_fields_cost_unescaped_and_region(mock_geocoding_service):
    (e,) = _scrape([_event('trio', 'Irving Flores Afro-Cuban Jazz Trio', 10)])

    assert e.price == 30.0 and e.price_note == '$30.00' and not e.is_free
    assert e.category == 'Music'
    assert e.venue_name == "Alva's Showroom"
    assert e.address == '1417 W 8th St, San Pedro, CA 90732'
    assert abs(e.latitude - 33.7369298) < 1e-6
    assert e.url == 'https://alvasshowroom.com/event/trio/'
    assert e.region == 'beyond'


@pytest.mark.unit
def test_drops_cancelled_and_past_events(mock_geocoding_service):
    events = _scrape([
        _event('canc', '**CANCELLED**THIS EVENT HAS BEEN CANCELLED ** Jazz Quartet', 8),
        _event('old', 'Old Jazz Trio', -5),
        _event('keep', 'Kept Quartet', 9),
    ])

    assert [e.title for e in events] == ['Kept Quartet']


@pytest.mark.unit
def test_empty_or_failed_api_yields_nothing(mock_geocoding_service):
    assert _scrape([]) == []
    scraper = AlvasShowroomScraper()
    scraper.fetch_json = lambda url, **kw: None
    assert scraper.scrape() == []
