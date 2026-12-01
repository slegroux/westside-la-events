"""
Unit tests for The Session Room scraper.

Fully offline: fetch_page is replaced with a stub that serves a trimmed copy of
the home page (the srEvents JSON plus the year-less "jazz-dates" list). Dates
are generated relative to today.
"""
import json
from datetime import datetime, timedelta

import pytest

from src.scrapers.session_room import SessionRoomScraper
from src.scrapers.weekly import la_now

FINE = '<p class="jazz-fine">Doors 6:45 · Dinner 7:00 · Sets 7:30 &amp; 9:00 · 21+</p>'


def _li(when, who, price='$75'):
    return (
        f'<li><strong>{when:%b} {when.day}</strong>'
        f'<span><span class="who">{who}</span><br><span class="muted">Catered dinner</span></span>'
        f'<span class="seat">{price}</span></li>'
    )


def _page(items=None, lis=(), fine=FINE):
    script = (
        f'<script id="srEvents" type="application/json">{json.dumps(items)}</script>'
        if items is not None else ''
    )
    return f'<html><body>{script}<ul class="jazz-dates">{"".join(lis)}</ul>{fine}</body></html>'


def _item(when, who, time='6:45pm–11pm'):
    return {
        'date': f'{when:%Y-%m-%d}',
        'title': f'Jazz Supper Club — {who}',
        'time': time,
        'desc': f'{who}. 21+, by reservation.',
        'href': f'https://sessionroom.co/jazz#night-{when:%b%-d}'.replace('Dec', 'dec'),
    }


def _run(html):
    scraper = SessionRoomScraper()
    scraper.fetch_page = lambda url, retry=3: html
    return scraper.scrape()


def _future(days=10):
    return (la_now() + timedelta(days=days)).replace(hour=0, minute=0, second=0, microsecond=0)


@pytest.mark.unit
def test_json_event_with_price_from_list(mock_geocoding_service):
    when = _future()
    events = _run(_page([_item(when, 'Dave Tull Duo')], [_li(when, 'Dave Tull Duo')]))

    assert len(events) == 1
    e = events[0]
    assert e.title == 'Jazz Supper Club — Dave Tull Duo'
    assert e.event_date == when.replace(hour=18, minute=45)
    assert e.price == 75.0
    assert 'Doors 6:45 - Dinner 7:00 - Sets 7:30 & 9:00' in e.description
    assert e.url.startswith('https://sessionroom.co/jazz#night-')
    assert e.category == 'Music'
    assert e.venue_name == 'The Session Room'
    assert e.region == 'beyond'


@pytest.mark.unit
def test_past_events_dropped(mock_geocoding_service):
    past, future = _future(-20), _future()
    events = _run(_page(
        [_item(past, 'Old Duo'), _item(future, 'New Duo')],
        [_li(past, 'Old Duo'), _li(future, 'New Duo')],
    ))

    assert [e.title for e in events] == ['Jazz Supper Club — New Duo']


def _at(monkeypatch, year, month, day):
    """Pin the scraper's LA clock (noon) so year-boundary cases are deterministic."""
    monkeypatch.setattr('src.scrapers.session_room.la_now',
                        lambda: datetime(year, month, day, 12, 0))


def _md(month, day, who):
    return (f'<li><strong>{datetime(2000, month, day):%b} {day}</strong>'
            f'<span><span class="who">{who}</span></span><span class="seat">$75</span></li>')


@pytest.mark.unit
def test_list_fallback_keeps_upcoming_and_drops_stale_dates(mock_geocoding_service):
    """Without the JSON, a past year-less date is stale: it is never moved forward a year."""
    soon = _future(10)
    yesterday = _future(-1)
    earlier = _future(-30)
    events = _run(_page(None, [
        _li(soon, 'Soon Duo'), _li(yesterday, 'Yesterday Duo'), _li(earlier, 'Earlier Duo'),
    ]))

    titles = {e.title: e.event_date for e in events}
    assert titles['Jazz Supper Club — Soon Duo'] == soon.replace(hour=18, minute=45)
    # Yesterday's start (doors 6:45 pm) has passed; a month ago is stale.
    assert 'Jazz Supper Club — Yesterday Duo' not in titles
    assert 'Jazz Supper Club — Earlier Duo' not in titles
    # Fallback URLs are unique per night.
    assert len({e.url for e in events}) == len(events)


@pytest.mark.unit
def test_list_fallback_never_invents_a_date_a_year_ahead(mock_geocoding_service, monkeypatch):
    """Regression: 'Nov 14' on a Dec 1 page became 2027-11-14."""
    _at(monkeypatch, 2026, 12, 1)
    events = _run(_page(None, [
        _md(11, 14, 'Aimee Nolte Duo'), _md(3, 3, 'Far Duo'), _md(12, 5, 'Dave Tull Duo'),
    ]))

    assert [e.event_date.date() for e in events] == [datetime(2026, 12, 5).date()]


@pytest.mark.unit
def test_list_fallback_rolls_into_next_year_only_across_dec_jan(mock_geocoding_service, monkeypatch):
    _at(monkeypatch, 2026, 12, 20)
    events = _run(_page(None, [_md(1, 9, 'Jan Duo'), _md(2, 13, 'Feb Duo'), _md(6, 5, 'June Duo'),
                               _md(12, 3, 'Gone Duo')]))

    assert sorted(e.event_date.date() for e in events) == [
        datetime(2027, 1, 9).date(), datetime(2027, 2, 13).date()]
    # A stale December entry on a January page is dropped too, not read as next December.
    _at(monkeypatch, 2027, 1, 5)
    assert _run(_page(None, [_md(12, 6, 'Old Duo')])) == []


@pytest.mark.unit
def test_list_fallback_checks_a_printed_weekday(mock_geocoding_service, monkeypatch):
    _at(monkeypatch, 2026, 12, 1)
    right = '<li><strong>Sat Dec 5</strong><span class="who">Right Duo</span></li>'
    wrong = '<li><strong>Fri Dec 12</strong><span class="who">Wrong Duo</span></li>'
    events = _run(_page(None, [right, wrong]))

    assert [e.title for e in events] == ['Jazz Supper Club — Right Duo']


@pytest.mark.unit
def test_json_urls_are_absolute_and_unique_per_night(mock_geocoding_service):
    first, second = _future(10), _future(11)
    shared = {**_item(first, 'A'), 'href': '#reserve'}
    relative = {**_item(second, 'B'), 'href': '/jazz/#reserve'}
    events = _run(_page([shared, relative]))

    assert len(events) == 2
    assert all(e.url.startswith('https://sessionroom.co/') for e in events)
    assert events[0].url == f'https://sessionroom.co/#reserve-{first:%Y-%m-%d}'
    assert events[1].url == f'https://sessionroom.co/jazz/#reserve-{second:%Y-%m-%d}'


@pytest.mark.unit
def test_item_without_time_or_date_is_skipped(mock_geocoding_service):
    when = _future()
    bad_date = {**_item(when, 'A'), 'date': 'someday'}
    no_time = {**_item(when, 'B'), 'time': ''}
    events = _run(_page([bad_date, no_time], fine='<p class="jazz-fine">Free parking</p>'))

    assert events == []


@pytest.mark.unit
def test_unrecognised_page_malformed_json_and_failed_fetch(mock_geocoding_service):
    assert _run('<html><body><p>Coming soon</p></body></html>') == []
    assert _run('<html><body><script id="srEvents" type="application/json">[oops</script></body></html>') == []
    assert _run(None) == []
