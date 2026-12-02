"""
Unit tests for The Smell scraper.

Fully offline: fetch_page is replaced with a hand-built Squarespace
``?format=json`` response. The base parsing is covered by Squarespace's own
tests; these cover what is specific to The Smell: the date-only titles, the
lineup/price/time lines in the excerpt, and the per-date URL fragment. Dates
are generated relative to today, in LA local time.
"""
import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from src.scrapers.the_smell import TheSmellScraper

LA = ZoneInfo('America/Los_Angeles')


def _future(days=10, hour=20):
    now = datetime.now(LA).replace(tzinfo=None)
    return (now + timedelta(days=days)).replace(hour=hour, minute=0, second=0, microsecond=0)


def _ms(dt):
    """Epoch milliseconds, with the sub-minute noise Squarespace adds."""
    return int(dt.replace(tzinfo=LA).timestamp() * 1000) + 927


def _excerpt(*lines):
    return ''.join(
        f'<p style="white-space:pre-wrap;">{ln}</p>' if ln else '<p style="white-space:pre-wrap;"></p>'
        for ln in lines)


def _item(when, lines, slug='show', title=None):
    return {
        'title': title or f'{when:%A}, {when:%B} {when.day}, {when.year}',
        'startDate': _ms(when),
        'endDate': _ms(when + timedelta(hours=2)),
        'fullUrl': f'/events/{slug}',
        'assetUrl': f'https://img.example/{slug}.jpg',
        'excerpt': _excerpt(*lines),
    }


def _run(items):
    scraper = TheSmellScraper()
    payload = items if isinstance(items, str) else json.dumps({'upcoming': items})
    scraper.fetch_page = lambda url, retry=3: payload
    return scraper.scrape()


FULL_LINEUP = [
    '<em>So Cal Emo and Pablo House present…</em>',
    '',
    '<a href="https://x.example">Lágrimas</a>',
    'Abbeys Garden‍  ‍<em>(Las Vegas, NV)</em>',
    'My Heart Is Yours',
    '',
    '<em>8:30 pm</em>',
    '<em>$10 in advance, $15 at the door</em>',
    '<em>Advance tickets available </em><a href="https://t.example"><em>here</em></a><em>.</em>',
]


@pytest.mark.unit
def test_lineup_title_description_and_price(mock_geocoding_service):
    when = _future(hour=20)
    when_item = when.replace(hour=20, minute=30)

    events = _run([_item(when_item, FULL_LINEUP, slug='friday-x')])

    assert len(events) == 1
    e = events[0]
    assert e.title == 'Lágrimas'
    assert 'Pablo House present' in e.description
    assert 'With Abbeys Garden (Las Vegas, NV), My Heart Is Yours.' in e.description
    assert 'tickets' not in e.description.lower() and '$' not in e.description
    assert e.event_date == when_item and e.event_date.tzinfo is None
    assert e.price == 10.0 and e.price_note == '$10–$15' and not e.is_free
    assert e.url == f'https://www.thesmell.org/events/friday-x#{when_item:%Y-%m-%d}'
    assert e.image_url == 'https://img.example/friday-x.jpg'
    assert e.category == 'Music'
    assert e.venue_name == 'The Smell'
    assert e.address == '247 S Main St, Los Angeles, CA 90012'
    # Downtown LA is outside the Westside box: kept via the beyond tab.
    assert e.region == 'beyond'


@pytest.mark.unit
def test_single_price_and_free_and_sold_out(mock_geocoding_service):
    items = [
        _item(_future(days=10), ['Band A', 'Band B', '<em>8:00 pm</em>', '<em>$10</em>'], slug='a'),
        _item(_future(days=11), ['Band C', '<em>8:00 pm</em>', '<em>Free</em>'], slug='b'),
        _item(_future(days=12), ['Band D', '<em>8:00 pm</em>', '<em>SOLD OUT</em>'], slug='c'),
        _item(_future(days=13), ['Band E', '<em>8:00 pm</em>'], slug='d'),
    ]

    a, b, c, d = _run(items)

    assert a.price == 10.0 and a.price_note == '' and not a.is_free
    assert a.description == 'With Band B.'
    assert b.is_free and b.price is None
    assert c.price is None and c.price_note == 'Sold out'
    assert d.price is None and d.price_note == '' and not d.is_free


@pytest.mark.unit
def test_unlabelled_show_time_moves_doors_start_later(mock_geocoding_service):
    doors = _future(hour=19)

    events = _run([_item(doors, ['Band A', '<em>8:00 pm</em>', '<em>$10</em>'])])

    assert events[0].event_date == doors.replace(hour=20)


@pytest.mark.unit
def test_past_item_and_item_without_lineup_are_dropped(mock_geocoding_service):
    items = [
        _item(_future(days=-3), ['Old Band', '<em>8:00 pm</em>'], slug='old'),
        _item(_future(days=10), ['', '<em>8:00 pm</em>', '<em>$10</em>'], slug='empty'),
        _item(_future(days=11), ['Good Band', '<em>8:00 pm</em>'], slug='good'),
    ]

    events = _run(items)

    assert [e.title for e in events] == ['Good Band']


@pytest.mark.unit
def test_shared_slug_on_two_dates_keeps_both(mock_geocoding_service):
    first, second = _future(days=10), _future(days=17)
    items = [_item(first, ['Band A'], slug='thursday-december-3-2026'),
             _item(second, ['Band B'], slug='thursday-december-3-2026')]

    events = _run(items)

    assert [e.title for e in events] == ['Band A', 'Band B']
    assert len({e.url for e in events}) == 2


@pytest.mark.unit
def test_empty_or_unrecognised_response_returns_nothing(mock_geocoding_service):
    assert _run([]) == []
    assert _run('<html>not json</html>') == []
    assert _run(json.dumps({'collection': {}})) == []
