"""
Offline test for the UCLA School of Theater, Film & TV scraper: an RSS feed of
productions plus a hero block of showtimes on each production page. Dates are
relative to today.
"""
from datetime import datetime, timedelta

import pytest

from src.scrapers.ucla_tft import UCLATheaterFilmTVScraper
from src.scrapers.theater_runs import now_la

FEED_URL = 'https://www.tft.ucla.edu/events/feed/'


def _fmt(dt):
    return f"{dt:%B} {dt.day}, {dt.year}"


def _clock(dt):
    return f"{dt.hour % 12 or 12}:{dt.minute:02d} {'AM' if dt.hour < 12 else 'PM'}"


def _feed(*items):
    body = ''.join(
        f"<item><title>{t}</title><link>{u}</link>"
        f"<description><![CDATA[<p>{blurb}</p><p>The post {t} appeared first</p>]]></description></item>"
        for t, u, blurb in items)
    return f'<?xml version="1.0"?><rss version="2.0"><channel><title>x</title>{body}</channel></rss>'


def _page(shows, hall='Freud Playhouse', free=False):
    rows = ''.join(
        f'<div class="event-hero__showtime"><div class="event-hero__showtime-info">'
        f'<span class="event-hero__showtime-date">{_fmt(d)}</span>'
        f'<span class="event-hero__showtime-time">{_clock(d)}</span></div></div>' for d in shows)
    meta = f'<div class="event-hero__meta-item"><span>{hall}</span></div>'
    if free:
        meta += '<div class="event-hero__meta-item"><span>Free</span></div>'
    return (f'<html><body><div class="event-hero"><h1>Show</h1>'
            f'<div class="event-hero__showtimes-list">{rows}</div>'
            f'<div class="event-hero__meta-row">{meta}</div></div></body></html>')


def _scrape(pages):
    scraper = UCLATheaterFilmTVScraper()
    scraper.fetch_page = lambda url, retry=3: pages.get(url)
    return scraper.scrape()


def _at(days, hour):
    return (now_la() + timedelta(days=days)).replace(hour=hour, minute=0, second=0, microsecond=0)


@pytest.mark.unit
def test_each_showtime_is_an_event_with_hall_and_unique_url():
    url = 'https://www.tft.ucla.edu/events/rent/'
    shows = [_at(10, 20), _at(11, 14), _at(11, 20)]
    events = _scrape({FEED_URL: _feed(('RENT', url, 'A rock musical.')), url: _page(shows)})
    assert [e.event_date for e in events] == shows
    assert len({e.url for e in events}) == 3
    e = events[0]
    assert e.title == 'RENT' and e.description == 'A rock musical.'
    assert e.venue_name == 'Freud Playhouse, UCLA'
    assert e.category == 'Theater' and e.region == 'westside' and not e.is_free
    assert e.url == f'{url}#{shows[0]:%Y-%m-%dT%H:%M}'


@pytest.mark.unit
def test_free_production_and_leftover_past_showtimes():
    url = 'https://www.tft.ucla.edu/events/workshop/'
    last_year = _at(-300, 20)
    events = _scrape({FEED_URL: _feed(('Workshop', url, 'x')),
                      url: _page([last_year, _at(5, 19)], hall='Macgowan 1340', free=True)})
    assert len(events) == 1 and events[0].is_free
    assert events[0].event_date.date() == _at(5, 19).date()


@pytest.mark.unit
def test_production_without_showtimes_and_unrecognised_page_are_skipped():
    url1, url2 = 'https://www.tft.ucla.edu/events/a/', 'https://www.tft.ucla.edu/events/b/'
    events = _scrape({FEED_URL: _feed(('A', url1, 'x'), ('B', url2, 'y')),
                      url1: _page([]), url2: '<html><body>nothing</body></html>'})
    assert events == []


@pytest.mark.unit
def test_bad_or_missing_feed():
    assert _scrape({}) == []
    assert _scrape({FEED_URL: 'not xml at all'}) == []
