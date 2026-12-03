"""
Unit tests for The Comedy Store scraper.

Fully offline: fetch_page and prefetch_pages are replaced with hand-built copies
of the daily calendar markup. Dates are generated relative to today.
"""
from datetime import datetime, timedelta

import pytest

from src.scrapers.comedy_store import ComedyStoreScraper


def _show(when, title='Fiona Cauley', room='Main Room', time_text=None, link_date=None,
          lineup=('Fiona Cauley',), show_id=4484):
    link_date = link_date or when
    time_text = time_text or when.strftime('%I:%M %p').lstrip('0')
    href = f'/calendar/show/{show_id}/{link_date:%Y-%m-%d}t200000-0800-{title.lower().replace(" ", "-")}'
    names = ''.join(
        f'<div class="lineup-item"><a href="https://thecomedystore.com/c/{n}">{n}</a></div>' for n in lineup
    )
    return (
        '<div class="show-item"><div class="show_image"><img src="//img.example/f.jpg"></div>'
        f'<h2 class="font-cooper show-title"><a href="{href}">{title}</a></h2>'
        f'<div class="me-5"><i class="fa-calendar"></i> {when:%A}, {when:%B} {when.day} '
        f'<span><i class="fa-clock"></i> {time_text}</span></div>'
        f'<h3 class="text-white text-uppercase"><span>MR</span> {room}</h3>'
        f'<div class="row">{names}</div></div>'
    )


def _run(pages, monkeypatch=None):
    """pages maps a day URL to its list of show-item markup strings."""
    scraper = ComedyStoreScraper()
    fetched = []
    scraper.prefetch_pages = lambda urls, max_concurrent=5: None

    def fetch_page(url, retry=3):
        fetched.append(url)
        return f'<html><body>{"".join(pages.get(url, []))}</body></html>'

    scraper.fetch_page = fetch_page
    events = scraper.scrape()
    return events, fetched


def _day_url(offset):
    return ComedyStoreScraper.DAY_URL.format(day=datetime.now().date() + timedelta(days=offset))


def _at(offset, hour=20, minute=0):
    d = datetime.now() + timedelta(days=offset)
    return d.replace(hour=hour, minute=minute, second=0, microsecond=0)


@pytest.mark.unit
def test_parses_show_and_caps_day_fetches(mock_geocoding_service):
    when = _at(2, 19, 30)
    events, fetched = _run({_day_url(2): [_show(when, lineup=('Whitney Cummings', 'Adam Ray'))]})

    assert len(fetched) == ComedyStoreScraper.DAYS_AHEAD
    assert len(events) == 1
    e = events[0]
    assert e.title == 'Fiona Cauley'
    assert e.event_date == when
    assert e.category == 'Comedy'
    assert e.region == 'beyond'
    assert e.venue_name == 'The Comedy Store'
    assert e.url.startswith('https://thecomedystore.com/calendar/show/4484/')
    assert e.image_url == 'https://img.example/f.jpg'
    assert 'Main Room' in e.description
    assert 'Lineup: Whitney Cummings, Adam Ray.' in e.description


@pytest.mark.unit
def test_displayed_time_is_used_not_link_time(mock_geocoding_service):
    when = _at(1, 21, 15)  # the link says 20:00, the page says 9:15 PM
    events, _ = _run({_day_url(1): [_show(when)]})
    assert events[0].event_date.hour == 21 and events[0].event_date.minute == 15


@pytest.mark.unit
def test_year_comes_from_link_across_new_year(mock_geocoding_service):
    when = _at(10)
    events, _ = _run({_day_url(10): [_show(when)]})
    assert events[0].event_date.year == when.year


@pytest.mark.unit
def test_date_disagreeing_with_link_is_skipped(mock_geocoding_service):
    when = _at(2)
    events, _ = _run({_day_url(2): [_show(when, link_date=when + timedelta(days=3))]})
    assert events == []


@pytest.mark.unit
def test_drops_past_show_and_dedupes_repeats(mock_geocoding_service):
    past = datetime.now().replace(hour=0, minute=1, second=0, microsecond=0)
    future = _at(1)
    pages = {
        _day_url(0): [_show(past, time_text='12:01 AM', show_id=1)],
        _day_url(1): [_show(future, show_id=2)],
        _day_url(2): [_show(future, show_id=2)],  # same show repeated on another day page
    }
    events, _ = _run(pages)
    assert len(events) == 1


@pytest.mark.unit
def test_empty_pages(mock_geocoding_service):
    events, _ = _run({})
    assert events == []
