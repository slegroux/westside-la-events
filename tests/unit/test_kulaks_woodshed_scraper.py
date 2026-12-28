"""Unit tests for the Kulak's Woodshed scraper (text calendar, offline)."""
from datetime import timedelta

import pytest

from src.scrapers.kulaks_woodshed import KulaksWoodshedScraper
from src.scrapers.yearless import la_now


def _day(days):
    return (la_now() + timedelta(days=days)).replace(hour=0, minute=0, second=0, microsecond=0)


def _heading(when):
    return f"<strong>{when.strftime('%B')} {when.year}</strong>"


def _entry(when, *lines, weekday=None):
    return f"{weekday or when.strftime('%A')} {when.month}/{when.day}<br>" + '<br>'.join(lines)


def _page(*chunks):
    """One <p> of <br>-separated lines, like the venue's WordPress page."""
    return f'<html><body><p class="wp-block-paragraph">{"<br><br>".join(chunks)}</p></body></html>'


def _run(html):
    scraper = KulaksWoodshedScraper()
    scraper.fetch_page = lambda url, retry=3: html
    return scraper.scrape()


@pytest.mark.unit
def test_parses_show_with_time_range_and_details(mock_geocoding_service):
    when = _day(4)
    events = _run(_page(
        _heading(when),
        _entry(when, '8 &#8211; 10pm', 'VOVE Presents:', 'Bailey Drew', 'Ava Sassaman',
               '<a href="https://example.com/x">https://example.com/x</a>'),
    ))
    assert len(events) == 1
    e = events[0]
    assert e.title == 'VOVE Presents: Bailey Drew'
    assert e.description == 'Ava Sassaman'
    assert e.event_date == when.replace(hour=20) and e.end_date == when.replace(hour=22)
    assert e.event_date.tzinfo is None
    assert e.url == f"https://kulakswoodshed.com/calendar/#{when:%Y-%m-%d}T20:00"
    assert e.category == 'Music' and e.price is None and not e.is_free
    assert e.venue_name == "Kulak's Woodshed" and e.region == 'beyond'


@pytest.mark.unit
def test_open_mic_single_time_and_noise_lines_dropped(mock_geocoding_service):
    when = _day(3)
    events = _run(_page(
        _heading(when),
        _entry(when, '8pm', 'Singer/Songwriter Open Mic (sign up at 7pm)', 'For more details, please go to:',
               '<a href="https://kulakswoodshed.com/open-mic-and-booking-guide">https://kulakswoodshed.com/open-mic-and-booking-guide</a>'),
    ))
    assert len(events) == 1
    assert events[0].title == 'Singer/Songwriter Open Mic (sign up at 7pm)'
    assert events[0].description == '' and events[0].end_date is None
    assert events[0].event_date.hour == 20


@pytest.mark.unit
def test_available_and_hold_days_are_not_events(mock_geocoding_service):
    a, b, c = _day(2), _day(3), _day(4)
    # A new month gets its own heading, as on the venue's page (late December
    # runs these days into January).
    chunks, month = [], None
    for when, lines in ((a, ['available']), (b, ['(hold)', '8 &#8211; 10pm', 'Tentative Act']),
                        (c, ['8pm', 'Confirmed Act'])):
        if when.month != month:
            chunks.append(_heading(when))
            month = when.month
        chunks.append(_entry(when, *lines))
    events = _run(_page(*chunks))
    assert [e.title for e in events] == ['Confirmed Act']


@pytest.mark.unit
def test_month_heading_year_guards_against_archive_entries(mock_geocoding_service):
    when = _day(3)
    old = when.replace(year=when.year - 1)
    # An archived entry under an older heading whose month/day and weekday would
    # otherwise resolve to a future date is refused; so is one with a wrong weekday.
    wrong_weekday = 'Monday' if when.strftime('%A') != 'Monday' else 'Tuesday'
    events = _run(_page(
        _heading(old),
        _entry(when, '8pm', 'Archive Act'),
        _heading(when),
        _entry(when, '8pm', 'Typo Act', weekday=wrong_weekday),
        _entry(when, '9pm', 'Live Act'),
    ))
    assert [e.title for e in events] == ['Live Act']


@pytest.mark.unit
def test_past_days_are_dropped(mock_geocoding_service):
    past = _day(-3)
    events = _run(_page(_heading(past), _entry(past, '8pm', 'Old Act')))
    assert events == []


@pytest.mark.unit
def test_empty_or_unrecognised_page_yields_nothing(mock_geocoding_service):
    scraper = KulaksWoodshedScraper()
    scraper.fetch_page = lambda url, retry=3: None
    assert scraper.scrape() == []
    assert _run('<html><body><p class="wp-block-paragraph">Calendar coming soon</p></body></html>') == []
