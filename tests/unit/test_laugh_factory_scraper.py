"""
Unit tests for the Laugh Factory Hollywood scraper.

Fully offline: fetch_page is replaced with hand-built copies of the Next.js
server HTML (article cards with a UTC <time> tag). Times are built from LA
local time with zoneinfo, so the tests do not depend on PST vs PDT.
"""
from datetime import datetime, timedelta, timezone
from urllib.parse import quote
from zoneinfo import ZoneInfo

import pytest

from src.scrapers.laugh_factory import LaughFactoryScraper

LA = ZoneInfo('America/Los_Angeles')


def _card(when, title='Monday All-Star Comedy 8:00PM', show_id='2004794844347',
          desc='Craig Robinson and more!'):
    utc = when.replace(tzinfo=LA).astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.000Z')
    proxied = '/_next/image?url=' + quote('https://img.evbuc.com/abc/original.jpg', safe='') + '&w=640&q=95'
    return (
        '<article class="cols-4 d-qfka_card d-qfka_placement-grid">'
        f'<div><time class="d-qfka_date" datetime="{utc}">some text</time>'
        f'<img alt="x" src="{proxied}"></div>'
        f'<div><h3 class="d-qfka_title">{title}</h3><p class="d-qfka_description">{desc}</p>'
        f'<a href="https://www.eventbrite.com/e/x-{show_id}">Get Tickets</a>'
        f'<a href="/clubs/hollywood/shows/{show_id}">More Info</a></div></article>'
    )


def _run(pages):
    """pages maps a page number to a list of card markup; others are empty."""
    scraper = LaughFactoryScraper()
    fetched = []

    def fetch_page(url, retry=3):
        fetched.append(url)
        n = int(url.split('page=')[1]) if 'page=' in url else 1
        return f'<html><body>{"".join(pages.get(n, []))}</body></html>'

    scraper.fetch_page = fetch_page
    return scraper.scrape(), fetched


def _at(days, hour=19, minute=30):
    d = datetime.now() + timedelta(days=days)
    return d.replace(hour=hour, minute=minute, second=0, microsecond=0)


@pytest.mark.unit
def test_parses_show(mock_geocoding_service):
    when = _at(3, 22, 0)
    events, _ = _run({1: [_card(when)]})

    assert len(events) == 1
    e = events[0]
    assert e.title == 'Monday All-Star Comedy'  # trailing time stripped
    assert e.event_date == when  # UTC tag converted back to LA local
    assert e.category == 'Comedy'
    assert e.region == 'beyond'
    assert e.venue_name == 'Laugh Factory Hollywood'
    assert e.url == 'https://www.laughfactory.com/clubs/hollywood/shows/2004794844347'
    assert e.description == 'Craig Robinson and more!'
    assert e.image_url == 'https://img.evbuc.com/abc/original.jpg'


@pytest.mark.unit
def test_pages_are_capped_and_stop_when_empty(mock_geocoding_service):
    pages = {n: [_card(_at(n), show_id=str(n))] for n in range(1, 10)}
    events, fetched = _run(pages)
    assert len(fetched) == LaughFactoryScraper.MAX_PAGES
    assert fetched[1].endswith('?page=2')
    assert len(events) == LaughFactoryScraper.MAX_PAGES

    events, fetched = _run({1: [_card(_at(1))]})
    assert len(fetched) == 2 and len(events) == 1  # page 2 had no cards


@pytest.mark.unit
def test_drops_past_show_and_card_without_time(mock_geocoding_service):
    past = datetime.now() - timedelta(hours=3)
    notime = _card(_at(2), show_id='9').replace('datetime=', 'data-x=')
    events, _ = _run({1: [_card(past, show_id='1'), notime]})
    assert events == []


@pytest.mark.unit
def test_empty_or_failed_page(mock_geocoding_service):
    assert _run({})[0] == []
    scraper = LaughFactoryScraper()
    scraper.fetch_page = lambda url, retry=3: None
    assert scraper.scrape() == []
