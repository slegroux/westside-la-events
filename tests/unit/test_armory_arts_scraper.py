"""
Unit tests for the Armory Center for the Arts scraper.

Offline: fetch_page/prefetch_pages are replaced with small copies of the
listing (`.item-block` cards) and event pages (JSON-LD Event). Dates are
relative to today.
"""
import json
from datetime import datetime, timedelta

import pytest

from src.scrapers.armory_arts import ArmoryArtsScraper

BASE = 'https://armoryarts.org/calendar/events'


def _card(day, slug, title):
    return f'''
<div class="item-block"><div class="row">
  <div class="col-md-4"><div class="img-holder"><a href="/calendar/events/{slug}"><img src="/assets/{slug}.png" alt=""></a></div></div>
  <div class="col-md-8"><div class="inner">
    <span class="sub"><time datetime="{day:%Y-%m-%d}">{day:%b} {day.day}, {day.year}</time></span>
    <div class="title"><a href="/calendar/events/{slug}">{title}</a></div>
    <p>Listing blurb for {title}.</p>
  </div></div></div></div>'''


def _detail(start, end, price='0', description='Page description.'):
    def stamp(dt):  # the site's own non-ISO format: "Dec 12, 2026T11:00"
        return f'{dt:%b} {dt.day}, {dt.year}T{dt:%H:%M}'
    data = {'@context': 'http://schema.org', '@type': 'Event', 'name': 'x',
            'startDate': stamp(start), 'endDate': stamp(end), 'description': description,
            'offers': {'@type': 'Offer', 'price': price}}
    return f'<html><script type="application/ld+json">{json.dumps(data)}</script></html>'


def _run(listing, details=None):
    scraper = ArmoryArtsScraper()
    pages = {ArmoryArtsScraper.LISTING_URL: listing, **{f'{BASE}/{k}': v for k, v in (details or {}).items()}}
    scraper.fetch_page = lambda url, retry=3: pages.get(url)
    scraper.prefetch_pages = lambda urls, max_concurrent=5: None
    return scraper.scrape()


def _at(days, hour):
    return (datetime.now() + timedelta(days=days)).replace(hour=hour, minute=0, second=0, microsecond=0)


@pytest.mark.unit
def test_upcoming_event_uses_page_times_and_price(mock_geocoding_service):
    start = _at(9, 11)
    listing = '<main>' + _card(start.date(), 'shoebox', 'Shoebox Workshop') + '</main>'
    (e,) = _run(listing, {'shoebox': _detail(start, start + timedelta(hours=2))})
    assert e.title == 'Shoebox Workshop'
    assert e.event_date == start and e.end_date == start + timedelta(hours=2)
    assert e.description == 'Page description.'
    assert e.is_free and e.price is None
    assert e.url == f'{BASE}/shoebox'
    assert e.image_url == 'https://armoryarts.org/assets/shoebox.png'
    assert e.category == 'Art' and e.region == 'beyond'
    assert e.address == '145 N Raymond Ave, Pasadena, CA 91103'


@pytest.mark.unit
def test_past_cards_are_dropped_and_paid_price_kept(mock_geocoding_service):
    start = _at(4, 18)
    listing = '<main>' + _card(_at(-30, 9).date(), 'old', 'Old Show') + \
        _card(start.date(), 'paid', 'Paid Class') + '</main>'
    events = _run(listing, {'paid': _detail(start, start + timedelta(hours=1), price='25')})
    assert [e.title for e in events] == ['Paid Class']
    assert events[0].price == 25.0 and not events[0].is_free


@pytest.mark.unit
def test_event_page_failure_keeps_a_date_only_event(mock_geocoding_service):
    day = _at(6, 0).date()
    (e,) = _run('<main>' + _card(day, 'nopage', 'No Page Event') + '</main>')
    assert e.event_date == datetime(day.year, day.month, day.day)
    assert e.description == 'Listing blurb for No Page Event.'
    assert not e.is_free and e.price is None


@pytest.mark.unit
def test_empty_or_unrecognised_page_yields_nothing(mock_geocoding_service):
    assert _run('<html><body>Down for maintenance</body></html>') == []
    assert _run('<main>' + _card(_at(-3, 9).date(), 'o', 'Old') + '</main>') == []
    scraper = ArmoryArtsScraper()
    scraper.fetch_page = lambda url, retry=3: None
    assert scraper.scrape() == []
