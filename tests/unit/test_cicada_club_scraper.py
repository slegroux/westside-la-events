"""
Unit tests for the Cicada Club scraper (Wix rich-text repeater, browser-rendered).

Offline: fetch_page_js is replaced with hand-built markup that reproduces the
page's structure: one repeater item per show, whose rich-text elements share an
id suffix (``comp-xxxx__<uuid>``), in the order title, date, doors time,
"Doors Open", "Showtime", show time, description, price, zero-width space,
subtitle. Dates are generated relative to today.
"""
import uuid
from datetime import datetime, timedelta

import pytest

from src.scrapers.cicada_club import CicadaClubScraper


def _date_line(days):
    d = datetime.now() + timedelta(days=days)
    return f'{d:%A}, {d:%B} {d.day}, {d:%Y}'


def _item(lines):
    item_id = uuid.uuid4()
    return ''.join(
        f'<div id="comp-k{i}__{item_id}" data-testid="richTextElement"><h2><span>{t}</span></h2></div>'
        for i, t in enumerate(lines)
    )


def _show(title, days, doors='6:30 PM', show='8:00 PM', description='Swing and jazz.',
          price='Show cover charge: $25 Diners, it will be added to the dinner bill',
          subtitle='​'):
    lines = [title, _date_line(days)]
    if doors:
        lines.append(doors)
    lines.append('Doors Open')
    lines.append('Showtime')
    if show:
        lines.append(show)
    lines += [description, price, '​', subtitle]
    return _item(lines)


def _scrape(*items, html=None):
    scraper = CicadaClubScraper()
    page = html if html is not None else f'<html><body>{"".join(items)}</body></html>'
    plain_fetches = []
    scraper.fetch_page = lambda url, retry=3: plain_fetches.append(url)
    scraper.fetch_page_js = lambda url, **kw: page
    events = scraper.scrape()
    # The server-rendered HTML has shifted times; it must never be consulted.
    assert plain_fetches == []
    return events


@pytest.mark.unit
def test_parses_show_with_subtitle_price_and_region(mock_geocoding_service):
    (e,) = _scrape(_show('Esquires', 9, subtitle='Small Band', description='Classic swing and jazz.'))

    start = (datetime.now() + timedelta(days=9)).replace(hour=20, minute=0, second=0, microsecond=0)
    assert e.title == 'Esquires Small Band'
    assert e.event_date == start and e.event_date.tzinfo is None  # showtime, not doors
    assert e.description == 'Classic swing and jazz.'
    assert e.price == 25.0 and e.price_note == 'Show cover charge: $25'
    assert e.category == 'Music'
    assert e.venue_name == 'Cicada Club'
    assert e.address == '617 S Olive St, Los Angeles, CA 90014'
    assert abs(e.latitude - 34.0478442) < 1e-6
    assert e.url == f'https://www.cicadarestaurant.com/calendar#{start:%Y-%m-%dT%H:%M}'
    assert e.region == 'beyond'


@pytest.mark.unit
def test_evening_pm_and_noon_clock_conversion(mock_geocoding_service):
    events = _scrape(
        _show('Late Show', 5, doors='7:00 PM', show='12:15 AM'),
        _show('Noon Show', 6, doors='11:00 AM', show='12:00 PM'),
    )

    assert [(e.event_date.hour, e.event_date.minute) for e in events] == [(0, 15), (12, 0)]


@pytest.mark.unit
def test_doors_only_uses_doors_and_says_so(mock_geocoding_service):
    (e,) = _scrape(_show('Doors Night', 7, doors='7:00 PM', show=None, description='A big night.'))

    assert (e.event_date.hour, e.event_date.minute) == (19, 0)
    assert e.description == 'A big night. Doors open at 7:00 PM; showtime not listed.'


@pytest.mark.unit
def test_no_time_at_all_is_skipped(mock_geocoding_service):
    assert _scrape(_show('Timeless Show', 7, doors=None, show=None)) == []


@pytest.mark.unit
def test_two_prices_use_lowest_and_past_items_are_dropped(mock_geocoding_service):
    events = _scrape(
        _show('Old Show', -3),
        _show('Orchestra Night', 8, price='Admission tickets: $40 Discount Price: $35'),
        _show('Free Night', 9, price=''),
    )

    assert [e.title for e in events] == ['Orchestra Night', 'Free Night']
    assert events[0].price == 35.0 and events[0].price_note == 'Admission tickets: $40 Discount Price: $35'
    assert events[1].price is None and events[1].price_note == ''


@pytest.mark.unit
def test_empty_unrecognised_or_failed_page_yields_nothing(mock_geocoding_service):
    assert _scrape(html='<html><body>Coming soon</body></html>') == []
    assert _scrape(html='<html><body><div id="comp-x__nope" data-testid="richTextElement">hi</div></body></html>') == []
    scraper = CicadaClubScraper()
    scraper.fetch_page_js = lambda url, **kw: None
    assert scraper.scrape() == []
