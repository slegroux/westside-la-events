"""
Unit tests for The Lighthouse Cafe scraper.

Fully offline: fetch_page returns a hand-built copy of the home page's calendar
block. Dates are generated relative to today (a few days ahead, so the year and
weekday always agree) and written the way the venue writes them.
"""
from datetime import datetime, timedelta

import pytest

from src.scrapers.lighthouse_cafe import LighthouseCafeScraper
from src.scrapers.weekly import la_now


def _ordinal(n):
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def _label(dt):
    return f"{dt:%A %B} {_ordinal(dt.day)}"


def _day(days):
    return (la_now() + timedelta(days=days)).replace(
        hour=0, minute=0, second=0, microsecond=0)


def _page(*day_lines, heading=None):
    paras = ''.join(f'<p>{ln}</p>' for ln in day_lines)
    head = f'<h2>{heading}</h2>' if heading else ''
    return ('<html><body><div data-sqsp-block="text"><p>We have an amazing line-up!</p>'
            f'{head}{paras}</div></body></html>')


def _run(html):
    s = LighthouseCafeScraper()
    s.fetch_page = lambda url, retry=3: html
    return s.scrape()


@pytest.mark.unit
def test_keeps_only_jazz_items_of_a_mixed_day(mock_geocoding_service):
    d = _day(6)
    html = _page(
        f'{_label(d)}: Jazz Brunch w/ Justin Chart Trio 10am, Superfreak vs M-80s (70s vs 80s) 2pm '
        'tickets: <a href="https://x.eventbrite.com">https://x.eventbrite.com</a>, Wais (reggae) 6pm',
        heading=f'{d:%B %Y}',
    )
    (e,) = _run(html)
    assert e.title == 'Jazz Brunch w/ Justin Chart Trio'
    assert e.event_date == d.replace(hour=10)
    assert e.url == f'https://www.thelighthousecafe.net/#{d:%Y-%m-%d}T10:00'
    assert e.category == 'Music'
    assert e.region == 'beyond'
    assert (e.latitude, e.longitude) == (LighthouseCafeScraper.VENUE_LAT, LighthouseCafeScraper.VENUE_LNG)
    assert e.price is None and e.price_note == ''


@pytest.mark.unit
def test_two_days_get_distinct_urls_and_evening_time(mock_geocoding_service):
    d1, d2 = _day(5), _day(6)
    html = _page(
        f'{_label(d1)}: Wais (reggae) 4pm, Jazz Jam Session w/ Jacques Lesure 8:30pm',
        f'{_label(d2)}: Wais (reggae) 4pm, Jazz Jam Session w/ Jacques Lesure 8:30pm',
        heading=f'{d1:%B %Y}',
    )
    events = _run(html)
    assert [e.event_date for e in events] == [d1.replace(hour=20, minute=30), d2.replace(hour=20, minute=30)]
    assert len({e.url for e in events}) == 2


@pytest.mark.unit
def test_year_comes_from_heading_and_must_match_weekday(mock_geocoding_service):
    d = _day(5)
    wrong_weekday = _label(d + timedelta(days=1)).split()[0] + f' {d:%B} {_ordinal(d.day)}'
    html = _page(f'{wrong_weekday}: Jazz Jam Session 8pm', heading=f'{d:%B %Y}')
    assert _run(html) == []


@pytest.mark.unit
def test_drops_past_days_and_timeless_items(mock_geocoding_service):
    past, future = _day(-3), _day(4)
    html = _page(
        f'{_label(past)}: Jazz Jam Session w/ Jacques Lesure 8pm',
        f'{_label(future)}: Christmas Eve - Closed',
        f'{_label(future)}: Jazz Brunch Matt Greif 10am',
        heading=f'{future:%B %Y}',
    )
    # (a past date under the future heading may fail the weekday check or just be past)
    events = _run(html)
    assert [e.title for e in events] == ['Jazz Brunch Matt Greif']


@pytest.mark.unit
def test_no_jazz_or_unrecognised_page_returns_nothing(mock_geocoding_service):
    d = _day(5)
    assert _run(_page(f'{_label(d)}: Wais (reggae) 4pm, Salsa Night 8pm', heading=f'{d:%B %Y}')) == []
    assert _run('<html><body><p>Coming soon</p></body></html>') == []
    s = LighthouseCafeScraper()
    s.fetch_page = lambda url, retry=3: None
    assert s.scrape() == []


@pytest.mark.unit
def test_january_line_under_a_december_heading_belongs_to_next_year(mock_geocoding_service, monkeypatch):
    """Regression: a January line still under 'December 2026' resolved to 2026 and was lost."""
    from datetime import datetime as real_datetime
    monkeypatch.setattr('src.scrapers.lighthouse_cafe.la_now', lambda: real_datetime(2026, 12, 20, 12))
    html = _page(
        'Friday January 8th: Jazz Brunch Matt Greif 10am',
        'Thursday December 31st: Jazz Jam Session 8pm',
        heading='December 2026',
    )

    events = _run(html)

    assert sorted(e.event_date for e in events) == [
        real_datetime(2026, 12, 31, 20), real_datetime(2027, 1, 8, 10)]
