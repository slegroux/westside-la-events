"""
Unit tests for the Troubadour scraper.

Offline: fetch_page is replaced with hand-built copies of the AXS Showtime list
and detail pages. Dates are relative to today (LA time).
"""
from datetime import datetime, timedelta

import pytest

from src.scrapers.troubadour import TroubadourScraper
from src.scrapers.yearless import la_now


def _day(days):
    return (la_now() + timedelta(days=days)).replace(hour=0, minute=0, second=0, microsecond=0)


def _item(slug, title, when, tagline='', button='Buy Tickets'):
    date_text = when.strftime('%a. %b %d')  # "Fri. Dec 04", the site's format
    tag = f'<h4 class="tagline">{tagline}</h4>' if tagline else ''
    return f'''
    <div class="eventItem entry clearfix">
      <div class="thumb"><a href="https://www.troubadour.com/events/detail/{slug}"><img src="https://img.example/{slug}.jpg"/></a></div>
      <div class="info clearfix">
        <div class="date">{date_text}</div>
        <h3 class="title"><a href="https://www.troubadour.com/events/detail/{slug}">{title}</a></h3>{tag}
      </div>
      <div class="buttons"><a href="https://www.axs.com/e/{slug}" class="tickets onsalenow ">{button}</a></div>
    </div>'''


def _detail(start='7:00 PM', doors='7:00 PM'):
    starts = f'<li class="item sidebar_event_starts"><div class="label">Event Starts</div><span> {start}</span></li>' if start else ''
    doors_li = f'<li class="item sidebar_doors_open"><div class="label">Doors Open</div><span>{doors}</span></li>' if doors else ''
    return f'''<html><body><ul class="eventDetailList">{starts}
      {doors_li}</ul></body></html>'''


def _run(items, details=None):
    scraper = TroubadourScraper()
    fetched = []
    list_html = f'<html><body><div class="eventList">{"".join(items)}</div></body></html>'

    def fetch_page(url, retry=3):
        fetched.append(url)
        if url == TroubadourScraper.LISTING_URL:
            return list_html
        return (details or {}).get(url.rsplit('/', 1)[-1])

    scraper.fetch_page = fetch_page
    return scraper.scrape(), fetched


@pytest.mark.unit
def test_parses_show_with_time_from_detail_page(mock_geocoding_service):
    when = _day(5)
    events, fetched = _run(
        [_item('deap-vally-1', 'Deap Vally', when, tagline='The Midnight Cowgirls, Child Seat')],
        {'deap-vally-1': _detail('8:30 PM', '7:30 PM')},
    )
    assert len(events) == 1
    e = events[0]
    assert e.title == 'Deap Vally'
    assert e.event_date == when.replace(hour=20, minute=30) and e.event_date.tzinfo is None
    assert e.description == 'With The Midnight Cowgirls, Child Seat. Doors 7:30 PM'
    assert e.url == 'https://www.troubadour.com/events/detail/deap-vally-1'
    assert e.image_url == 'https://img.example/deap-vally-1.jpg'
    assert e.category == 'Music' and e.price is None and e.price_note == '' and not e.is_free
    assert e.venue_name == 'Troubadour'
    # West Hollywood, inside the coverage box: default region.
    assert e.region == 'westside'
    # Only the first list page is read, never the ajax pager.
    assert fetched[0] == TroubadourScraper.LISTING_URL
    assert not any('events_ajax' in u for u in fetched)


@pytest.mark.unit
def test_skips_private_sold_out_flag_and_missing_time(mock_geocoding_service):
    events, _ = _run(
        [
            _item('private-event', 'PRIVATE EVENT', _day(3)),
            _item('sold-1', 'Sold Show', _day(4), button='SOLD OUT'),
            _item('doorsonly-1', 'Doors Only Show', _day(5)),
            _item('notime-1', 'No Time Show', _day(5)),
            _item('gone-1', 'Detail Gone', _day(6)),
        ],
        {'sold-1': _detail(), 'doorsonly-1': _detail(start=None, doors='8:00 PM'),
         'notime-1': _detail(start=None, doors=None)},
    )
    assert [e.title for e in events] == ['Sold Show', 'Doors Only Show']
    assert events[0].price is None and events[0].price_note == 'Sold out'
    # No "Event Starts" line: the doors time is used.
    assert events[1].event_date.hour == 20


@pytest.mark.unit
def test_past_shows_are_dropped_and_year_rolls_over(mock_geocoding_service):
    events, _ = _run(
        [
            _item('old-1', 'Old Show', _day(-3)),
            _item('keep-1', 'Kept Show', _day(2)),
        ],
        {'old-1': _detail(), 'keep-1': _detail()},
    )
    # A date 3 days back is read as next year (>10 months away) and refused.
    assert [e.title for e in events] == ['Kept Show']


@pytest.mark.unit
def test_detail_fetches_are_capped(mock_geocoding_service):
    scraper_cap = TroubadourScraper.MAX_DETAIL_FETCHES
    items = [_item(f's{i}', f'Show {i}', _day(1 + i % 8)) for i in range(scraper_cap + 3)]
    details = {f's{i}': _detail() for i in range(scraper_cap + 3)}
    events, fetched = _run(items, details)
    assert len(fetched) == 1 + scraper_cap
    assert len(events) == scraper_cap


@pytest.mark.unit
def test_empty_or_unrecognised_page_yields_nothing(mock_geocoding_service):
    scraper = TroubadourScraper()
    scraper.fetch_page = lambda url, retry=3: None
    assert scraper.scrape() == []

    events, _ = _run([])
    assert events == []
