"""
Unit tests for the Georgian Room scraper.

Offline: fetch_page and prefetch_pages are replaced with trimmed copies of the
room's Happenings slider and of the series pages. Dates are relative to today.
"""
from datetime import datetime, timedelta

import pytest

from src.scrapers.georgian_room import GeorgianRoomScraper

ROOM_URL = 'https://www.thegeorgian.com/dining/the-georgian-room/'


def _long(days):
    d = datetime.now() + timedelta(days=days)
    return f'{d:%B} {d.day}, {d.year}'


def _full(days, hours='6:00 pm - 9:00 pm'):
    d = datetime.now() + timedelta(days=days)
    return f'{d:%A} {d:%B} {d.day}, {d.year}<br>{hours}'


def _card(slug, title, label, blurb, more=''):
    return f'''
<div class="uk-card"><div class="uk-position-relative"><picture>
<img class="uk-width-1-1" alt="x" uk-img loading="lazy" src="//cdn.example/{slug}.jpg"></picture></div>
<div class="uk-card-body"><a class="uk-link-reset" href="/events/{slug}/">
<p class="uk-margin-remove">{label}</p>{more}
<h3 class="uk-margin-small">  {title}  </h3><p>{blurb}</p></a></div></div>'''


def _room(*cards):
    return (f'<html><body><h2>Happenings</h2><div uk-slider>{"".join(cards)}</div>'
            '<a class="uk-link-reset" href="/events/"><h3>Event Calendar</h3></a></body></html>')


def _series_page(*dates):
    items = ''.join(f'<li>{d}</li>' for d in dates)
    return ('<html><body><ul><li><p>All upcoming dates:</p><div><ul>'
            f'{items}</ul></div></li></ul></body></html>')


def _one_off_page(day, hours='6:00 PM - 9:00 PM'):
    return (f'<html><body><h3>Event Info</h3><div><p>{_long(day)}</p>'
            f'<p>{hours}</p></div></body></html>')


def _run(room_html, pages=None):
    pages = pages or {}
    scraper = GeorgianRoomScraper()
    scraper.fetch_page = lambda url, retry=3: room_html if url == ROOM_URL else pages.get(url)
    scraper.prefetch_pages = lambda urls, max_concurrent=5: None
    return scraper.scrape()


def _url(slug):
    return f'https://www.thegeorgian.com/events/{slug}/'


@pytest.mark.unit
def test_series_expands_to_every_detail_page_date(mock_geocoding_service):
    room = _room(_card('adam-chester', 'Adam Chester Live', f'Upcoming: {_long(2)}',
                       'Join us Wednesday evenings in The Georgian Room with Adam Chester.',
                       '<p class="uk-text-small">+ 2 dates</p>'))
    pages = {_url('adam-chester'): _series_page(_full(2), _full(9), _full(16, '7:30 pm - 10 pm'))}

    events = _run(room, pages)

    assert len(events) == 3
    first, second, third = events
    assert first.title == 'Adam Chester Live'
    assert (first.event_date.hour, first.end_date.hour) == (18, 21)
    assert (third.event_date.hour, third.event_date.minute, third.end_date.hour) == (19, 30, 22)
    assert first.url == f'{_url("adam-chester")}#{first.event_date:%Y-%m-%d}'
    assert len({e.url for e in events}) == 3
    assert first.category == 'Music' and first.price is None and first.price_note == ''
    assert first.venue_name == 'The Georgian Room'
    assert first.address == '1415 Ocean Ave, Santa Monica, CA 90401'
    assert first.image_url == 'https://cdn.example/adam-chester.jpg'
    assert first.region == 'westside'


@pytest.mark.unit
def test_non_music_happenings_are_dropped(mock_geocoding_service):
    room = _room(
        _card('new-years-eve', 'Ring In The New Year', f'Upcoming: {_long(3)}',
              'Begin with a celebratory dinner at Sirena, then keep the party going.'),
        _card('spaghetti-sunday', 'Spaghetti Sunday', 'Daily on Sunday',
              'A brand-new experience coming to our beloved Georgian Room.'),
        _card('jav', 'Javier Santiago', _long(4), 'Pianist Javier Santiago brings modern soul.'),
    )
    pages = {_url('jav'): _one_off_page(4)}

    events = _run(room, pages)

    assert [e.title for e in events] == ['Javier Santiago']
    # A one-off page has no list: its Event Info date and hours are used.
    assert (events[0].event_date.hour, events[0].end_date.hour) == (18, 21)


@pytest.mark.unit
def test_past_dates_are_dropped(mock_geocoding_service):
    room = _room(_card('hunter', 'Hunter Elizabeth', f'Upcoming: {_long(1)}',
                       'Vocalist Hunter Elizabeth is our artist in residence.'))
    pages = {_url('hunter'): _series_page(_full(-7), _full(1))}

    events = _run(room, pages)

    assert len(events) == 1
    assert events[0].event_date.date() == (datetime.now() + timedelta(days=1)).date()


@pytest.mark.unit
def test_detail_page_failure_falls_back_to_the_cards_next_date(mock_geocoding_service):
    room = _room(_card('scott', 'Scott Tibbs', f'Upcoming: {_long(5)}',
                       'Live Music at The Georgian. Solo and unstoppable.'))

    events = _run(room)

    assert len(events) == 1
    assert events[0].event_date.date() == (datetime.now() + timedelta(days=5)).date()
    # Hours unknown without the detail page: stored as midnight, which cards hide.
    assert (events[0].event_date.hour, events[0].event_date.minute) == (0, 0)


@pytest.mark.unit
@pytest.mark.parametrize('html', [
    '<html><body><h2>Happenings</h2></body></html>',
    None,
])
def test_empty_or_unfetchable_page_returns_nothing(mock_geocoding_service, html):
    assert _run(html) == []
