"""
Unit tests for The Groundlings scraper.

Fully offline: fetch_page is replaced with a hand-built copy of the shows page.
The scraper must read only that page (ticketing is behind Imperva), expand a
weekly schedule only where the page states it in words, and nothing else.
Dates are generated relative to today.
"""
from datetime import date, datetime, timedelta

import pytest

from src.scrapers.groundlings import GroundlingsScraper


def _playing(title, date_text, slug):
    return (
        '<div class="show"><div class="show-info">'
        f'<h2 class="show-title"><a href="/shows/{slug}">{title}</a></h2>'
        f'<p class="date">{date_text}</p><p class="description">About {title}.</p>'
        '<div class="link"><a class="button" href="https://purchase.groundlings.com/overview/1">Find Tickets</a></div>'
        '</div></div>'
    )


def _other(title, lines, slug):
    return (
        '<div class="show"><div class="show-info">'
        f'<h3 class="show-title"><a href="/shows/{slug}">{title}</a></h3>'
        + '<br>'.join(lines) + '</div></div>'
    )


def _page(*blocks):
    return f'<html><body><div class="shows content">{"".join(blocks)}</div></body></html>'


def _run(html):
    scraper = GroundlingsScraper()
    fetched = []

    def fetch_page(url, retry=3):
        fetched.append(url)
        return html

    scraper.fetch_page = fetch_page
    events = scraper.scrape()
    assert fetched == [GroundlingsScraper.LISTING_URL]  # never touches ticketing
    return events


def _md(days):
    d = datetime.now() + timedelta(days=days)
    return d, f'{d:%b} {d.day}'


@pytest.mark.unit
def test_weekly_schedule_is_expanded_for_eight_weeks(mock_geocoding_service):
    events = _run(_page(_playing('The Crazy Uncle Joe Show', 'Wednesdays @ 8pm', 'joe')))

    assert 7 <= len(events) <= 8  # today's 8pm show is dropped once it has passed
    assert all(e.event_date.weekday() == 2 and e.event_date.hour == 20 for e in events)
    assert max(e.event_date for e in events) < datetime.now() + timedelta(days=GroundlingsScraper.WEEKS_AHEAD * 7)
    assert len({e.url for e in events}) == len(events)
    first = events[0]
    assert first.url == f'https://www.groundlings.com/shows/joe#{first.event_date:%Y-%m-%dT%H:%M}'
    assert first.category == 'Comedy'
    assert first.venue_name == 'The Groundlings Theatre'
    assert 'Schedule: Wednesdays @ 8pm' in first.description


@pytest.mark.unit
def test_opens_date_and_several_days_and_times(mock_geocoding_service):
    opens, opens_text = _md(10)
    text = f'Opens {opens_text}th | Friday &amp; Saturday @ 7:30pm &amp; 9:30pm'
    events = _run(_page(_playing('Weekend Revue', text, 'revue')))

    assert events and min(e.event_date for e in events).date() >= opens.date()
    assert {e.event_date.weekday() for e in events} == {4, 5}
    assert {(e.event_date.hour, e.event_date.minute) for e in events} == {(19, 30), (21, 30)}
    # 8 weeks from opening, two nights, two shows a night
    assert len(events) <= GroundlingsScraper.WEEKS_AHEAD * 4


@pytest.mark.unit
def test_dated_one_offs_and_doors_vs_show_time(mock_geocoding_service):
    d1, _ = _md(12)
    d2, _ = _md(20)
    page = _page(
        _playing('Holiday Lights Up', f'{d1:%B} {d1.day}th @ 7:30pm', 'lights'),
        _playing('New Year Show', f'{d2:%B} {d2.day}st: Doors open @ 9pm | Show @ 10pm', 'nye'),
    )
    events = {e.title: e for e in _run(page)}

    assert events['Holiday Lights Up'].event_date.date() == d1.date()
    assert events['Holiday Lights Up'].event_date.hour == 19
    assert events['New Year Show'].event_date.hour == 22  # the show, not the doors
    assert events['New Year Show'].event_date.date() == d2.date()


@pytest.mark.unit
def test_other_upcoming_lists_every_dated_line(mock_geocoding_service):
    a, a_text = _md(5)
    b, b_text = _md(6)
    page = _page(_other('Not Inappropriate Show', [f'{a_text} @ 4:00 pm', f'{b_text} @ 2:00 pm'], 'nis'))
    events = sorted(_run(page), key=lambda e: e.event_date)

    assert [(e.event_date.date(), e.event_date.hour) for e in events] == [
        (a.date(), 16), (b.date(), 14)]
    assert events[0].url.startswith('https://www.groundlings.com/shows/nis#')


@pytest.mark.unit
def test_show_without_stated_schedule_yields_nothing(mock_geocoding_service):
    page = _page(
        _playing('Mystery Show', 'Now playing', 'mystery'),
        _playing('Vague Show', 'Coming soon @ 8pm', 'vague'),  # a time but no weekday or date
    )
    assert _run(page) == []


@pytest.mark.unit
def test_past_dated_show_is_dropped(mock_geocoding_service):
    d = datetime.now() - timedelta(days=1)
    page = _page(_other('Old Show', [f'{d:%b} {d.day} @ 1:00 am'], 'old'))
    assert _run(page) == []


@pytest.mark.unit
def test_failed_or_empty_page(mock_geocoding_service):
    assert _run('<html><body></body></html>') == []
    scraper = GroundlingsScraper()
    scraper.fetch_page = lambda url, retry=3: None
    assert scraper.scrape() == []


TODAY = date(2026, 12, 2)  # a Wednesday


def _perf(text, title=''):
    return GroundlingsScraper().performances(text, TODAY, title)


@pytest.mark.unit
def test_holiday_show_with_only_an_opening_date_stops_at_the_end_of_the_year(mock_geocoding_service):
    text = 'Opens Dec 4th | Fridays & Saturdays @ 7:30pm'
    got = _perf(text, 'Groundlings Advent Calendar (Holiday Show)')
    assert got and got[0] == datetime(2026, 12, 4, 19, 30)
    assert max(got) == datetime(2026, 12, 26, 19, 30)  # Sat Dec 26 is the last before Dec 31
    # Not holiday-themed: the 8 weeks stand.
    assert max(_perf(text, 'Weekend Revue')) > datetime(2027, 1, 15)
    # Holiday-themed but no opening date stated: no cap invented.
    assert max(_perf('Fridays @ 8pm', 'Holiday Lights')) > datetime(2027, 1, 15)


@pytest.mark.unit
def test_each_days_at_times_pair_is_kept_apart(mock_geocoding_service):
    got = _perf('Thursdays @ 8pm, Sundays @ 7pm')
    assert {(d.weekday(), d.hour) for d in got} == {(3, 20), (6, 19)}


@pytest.mark.unit
def test_through_date_ends_the_run_and_no_show_dates_are_skipped(mock_geocoding_service):
    got = _perf('Fridays @ 8pm through Jan 9th')
    assert max(got) == datetime(2027, 1, 8, 20)
    got = _perf('Fridays @ 8pm (no show Dec 25th)')
    assert datetime(2026, 12, 25, 20) not in got and datetime(2026, 12, 18, 20) in got


@pytest.mark.unit
def test_weekly_slot_taken_by_a_dated_one_off_at_the_same_time_is_dropped(mock_geocoding_service):
    friday = datetime.now() + timedelta(days=(4 - datetime.now().weekday()) % 7 + 7)
    page = _page(
        _playing('Weekly Show', 'Fridays @ 8pm', 'weekly'),
        _playing('Holiday Edition', f'{friday:%B} {friday.day}th @ 8:00pm', 'edition'),
    )
    events = [e for e in _run(page) if e.event_date.date() == friday.date()]
    assert [e.title for e in events] == ['Holiday Edition']
