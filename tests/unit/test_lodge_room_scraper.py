"""
Unit tests for the Lodge Room scraper.

Fully offline: fetch_page is replaced with a hand-built copy of the Tessera
home page (inline ``eventObjects.push({...})`` scripts). Dates are generated
relative to today, in LA local time.
"""
import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from src.scrapers.lodge_room import LodgeRoomScraper


def _la_now():
    return datetime.now(ZoneInfo('America/Los_Angeles')).replace(tzinfo=None)


def _future(days=10, hour=20):
    return (_la_now() + timedelta(days=days)).replace(
        hour=hour, minute=0, second=0, microsecond=0)


def _stamp(dt):
    """The way Tessera writes it: 'MM/DD/YYYY h:mm am' (hour not padded)."""
    return f"{dt:%m/%d/%Y} {dt.hour % 12 or 12}:{dt:%M} {'am' if dt.hour < 12 else 'pm'}"


def _push(show_id, when, main, extra=None, link=None, **fields):
    show = {
        'id': show_id,
        'eventDate': _stamp(when) if isinstance(when, datetime) else when,
        'additionalInformation': '',
        'mainArtist': main,
        'additionalArtists': extra or [],
        'venue': 'Lodge Room',
        'image': f'https://img.example/{show_id}.jpg',
        'link': link or f'https://www.lodgeroomhlp.com/shows/show-{show_id}/',
        'doors': '7:00 pm',
        'buyNowButtonText': '',
        'tags': [],
        'isTesseraProduct': True,
        **fields,
    }
    body = json.dumps(show, indent=12)
    return f'<script>\n        eventObjects.push({body});\n    </script>\n<div class="tessera-show-card"></div>'


def _page(*pushes):
    return ('<html><body><div class="tessera-card-deck">'
            '<script>var eventObjects = [];</script>' + '\n'.join(pushes)
            + '</div><script>var other = {"CartSettings": {}};</script></body></html>')


def _run(html):
    scraper = LodgeRoomScraper()
    scraper.fetch_page = lambda url, retry=3: html
    return scraper.scrape()


@pytest.mark.unit
def test_parses_show_from_event_objects(mock_geocoding_service):
    when = _future()
    page = _page(_push(101, when, ['Wishy'], ['Natures Pill', 'DJ Foo'], doors='6:30 pm'))

    events = _run(page)

    assert len(events) == 1
    e = events[0]
    assert e.title == 'Wishy'
    assert e.event_date == when and e.event_date.tzinfo is None
    assert e.description == 'With Natures Pill, DJ Foo. Doors 6:30 pm.'
    assert e.url == 'https://www.lodgeroomhlp.com/shows/show-101/'
    assert e.image_url == 'https://img.example/101.jpg'
    assert e.category == 'Music'
    assert e.venue_name == 'Lodge Room'
    assert e.address == '104 N Avenue 56, Los Angeles, CA 90042'
    assert abs(e.latitude - 34.1091277) < 1e-6
    assert e.price is None and e.price_note == '' and not e.is_free
    # Highland Park is outside the Westside box: kept via the beyond tab.
    assert e.region == 'beyond'


@pytest.mark.unit
def test_decodes_entities_and_joins_headliners(mock_geocoding_service):
    page = _page(_push(102, _future(), ['Kyle &amp; Friends', 'UNKLE &#8211; Live']))

    events = _run(page)

    assert [e.title for e in events] == ['Kyle & Friends + UNKLE – Live']


@pytest.mark.unit
def test_drops_past_cancelled_and_undated_shows(mock_geocoding_service):
    page = _page(
        _push(1, _future(days=-3), ['Already Happened']),
        _push(2, _future(), ['Off Book &#8211; CANCELLED']),
        _push(3, _future(), ['Moved Show (Postponed)']),
        _push(4, 'TBA', ['No Date Yet']),
        _push(5, '', ['Blank Date']),
        _push(6, _future(days=12), ['Good Show']),
    )

    events = _run(page)

    assert [e.title for e in events] == ['Good Show']


@pytest.mark.unit
def test_same_link_on_two_dates_gets_distinct_urls(mock_geocoding_service):
    first, second = _future(days=10), _future(days=11)
    link = 'https://www.lodgeroomhlp.com/shows/residency/'
    page = _page(_push(1, first, ['Residency'], link=link),
                 _push(2, second, ['Residency'], link=link))

    events = _run(page)

    assert len(events) == 2
    assert events[0].url == link
    assert events[1].url == f'{link}#{second:%Y-%m-%dT%H:%M}'


@pytest.mark.unit
def test_unrecognised_or_failed_page_returns_nothing(mock_geocoding_service):
    assert _run('<html><body><p>Site down for maintenance</p></body></html>') == []
    assert _run(_page()) == []
    assert _run(None) == []
