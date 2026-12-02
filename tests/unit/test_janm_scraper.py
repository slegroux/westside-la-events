"""
Unit tests for the Japanese American National Museum scraper.

Offline: fetch_page returns hand-built Drupal event rows. Dates are relative to
today.
"""
import pytest

from src.scrapers.janm import JANMScraper
from tests.unit.museum_helpers import future, weekday_short


def _row(day_text, time_text, title, kind='Lectures & Discussions', slug='x'):
    time_p = f'<p>{time_text}</p>' if time_text else ''
    return (
        f'<li aria-label="event" class="event-cal__row" role="group">'
        f'<div class="events-block__home-img"><img class="lozad" data-src="/sites/{slug}.jpg"/>'
        f'<p class="events-block__home-event-type purple-highlight-text">{kind}</p></div>'
        f'<div class="events-block__home-dates"><p>{day_text}</p>{time_p}</div>'
        f'<h2 class="events-block__home-title"><a href="/events/2026-12-03/{slug}">{title}</a></h2></li>'
    )


def _run(*rows):
    scraper = JANMScraper()
    scraper.fetch_page = lambda url, retry=3: '<html><body><ul>' + ''.join(rows) + '</ul></body></html>'
    return scraper.scrape()


@pytest.mark.unit
def test_row_parse(mock_geocoding_service):
    day = future(6)
    (e,) = _run(_row(weekday_short(day), '7:00 PM - 9:00 PM', 'Writing Workshop', 'Workshops & Classes', 'writing'))
    assert e.title == 'Writing Workshop'
    assert e.event_date == day.replace(hour=19)
    assert e.url == 'https://www.janm.org/events/2026-12-03/writing'
    assert e.description == 'Workshops & Classes'
    assert e.image_url == 'https://www.janm.org/sites/writing.jpg'
    assert e.venue_name == 'Japanese American National Museum'
    assert e.region == 'beyond'


@pytest.mark.unit
def test_members_only_past_and_undated_rows_are_dropped(mock_geocoding_service):
    day = weekday_short(future(8))
    events = _run(
        _row(day, '2:00 PM - 4:00 PM', 'Open Talk', slug='open'),
        _row(day, '', 'Members Preview Days', 'Members Only', 'members'),
        _row(weekday_short(future(-3)), '2:00 PM', 'Old Talk', slug='old'),
        _row('Coming soon', '', 'Mystery', slug='mystery'),
    )
    assert [e.title for e in events] == ['Open Talk']


@pytest.mark.unit
def test_multi_day_row_without_time_keeps_its_range(mock_geocoding_service):
    first, last = future(12), future(16)
    text = f"{weekday_short(first).rsplit(',', 1)[0]} - {last:%A}, {last:%b} {last:%d}, {last.year}"
    (e,) = _run(_row(text, '', 'Festival Days', 'Special Events', 'fest'))
    assert e.event_date == first and e.end_date == last


@pytest.mark.unit
def test_empty_or_unrecognised_page_yields_nothing(mock_geocoding_service):
    scraper = JANMScraper()
    scraper.fetch_page = lambda url, retry=3: None
    assert scraper.scrape() == []
    assert _run() == []
    scraper.fetch_page = lambda url, retry=3: '<html><body>Access denied</body></html>'
    assert scraper.scrape() == []
