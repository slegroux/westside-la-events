"""
Unit tests for the Blue Note Los Angeles scraper.

Fully offline: fetch_page is replaced with a stub that serves hand-built month
grids (same markup as the live calendar_view pages, trimmed). Dates are
generated relative to today.
"""
import re
from datetime import datetime, timedelta

import pytest

from src.scrapers.blue_note_la import BlueNoteLAScraper
from src.scrapers.weekly import la_now

SLUG = 'https://www.bluenotejazz.com/la/tm-event/{}/'


def _show(slug, title, times=('7:00 PM', '9:30 PM'), room='Blue Note Los Angeles'):
    href = SLUG.format(slug)
    stamps = ' & '.join(f'<time>{t}</time>' for t in times)
    return (
        "<div class='day-wrap'>"
        f"<a class='img-wrap' href='{href}'><div class='the-image' data-src='https://img.example/{slug}.jpg'></div></a>"
        f"<h3><a href='{href}'>{title}</a></h3>"
        f"<div class='showtimes'><a href='{href}'>{stamps}</a><div class='venue'>{room}</div></div>"
        "</div>"
    )


def _month_page(shows_by_day):
    """A calendar table; shows_by_day maps day number -> list of show HTML."""
    cells = ''.join(
        f"<td class=''><div class='inner'><div class='day'>{day}</div>{''.join(shows)}</div></td>"
        for day, shows in shows_by_day.items()
    )
    return (
        '<html><body><div class="container calendar-wrap"><div class="mini_calendar ">'
        '<table><tr><th>Sun</th></tr>'
        f'<tr><td class="past">&nbsp;</td>{cells}</tr></table></div></div></body></html>'
    )


def _serve(scraper, shows):
    """shows: list of (date, show_html). Serves per-month pages by URL; returns fetched URLs."""
    by_month = {}
    for date, html in shows:
        by_month.setdefault((date.year, date.month), {}).setdefault(date.day, []).append(html)
    fetched = []

    def fetch_page(url, retry=3):
        fetched.append(url)
        m = re.search(r'month=(\d+)&yr=(\d+)', url)
        key = (int(m.group(2)), int(m.group(1)))
        return _month_page(by_month.get(key, {}))

    scraper.fetch_page = fetch_page
    return fetched


def _future(days=10):
    return (la_now() + timedelta(days=days)).replace(hour=0, minute=0, second=0, microsecond=0)


@pytest.mark.unit
def test_two_set_show_is_one_event_at_first_set(mock_geocoding_service):
    day = _future()
    scraper = BlueNoteLAScraper()
    _serve(scraper, [(day, _show('gretchen-parlato', 'Gretchen Parlato'))])

    events = scraper.scrape()

    assert len(events) == 1
    e = events[0]
    assert e.title == 'Gretchen Parlato'
    assert e.event_date == day.replace(hour=19)
    assert e.description == 'Sets at 7:00 PM & 9:30 PM.'
    assert e.url == SLUG.format('gretchen-parlato') + f'#{day:%Y-%m-%d}T19:00'
    assert e.image_url == 'https://img.example/gretchen-parlato.jpg'
    assert e.category == 'Music'
    assert e.price is None and e.price_note == ''
    assert e.venue_name == 'Blue Note Los Angeles'
    assert abs(e.latitude - 34.0979084) < 1e-6
    assert e.region == 'beyond'


@pytest.mark.unit
def test_residency_nights_get_distinct_urls(mock_geocoding_service):
    """One /tm-event/ URL reused nightly must not collapse into one event."""
    d1, d2 = _future(10), _future(11)
    scraper = BlueNoteLAScraper()
    _serve(scraper, [
        (d1, _show('glasper-residency', 'Robert Glasper: Holiday Residency')),
        (d2, _show('glasper-residency', 'Robert Glasper: Holiday Residency')),
    ])

    events = scraper.scrape()

    assert [e.event_date.date() for e in events] == [d1.date(), d2.date()]
    assert len({e.url for e in events}) == 2


@pytest.mark.unit
def test_late_set_and_second_room_on_same_day(mock_geocoding_service):
    day = _future()
    scraper = BlueNoteLAScraper()
    _serve(scraper, [
        (day, _show('headliner', 'Headliner')),
        (day, _show('late-night', 'Late Night', times=('11:30 PM',))),
        (day, _show('b-side-act', 'B-Side Act', times=('8:30 PM',), room='B-Side at Blue Note Los Angeles')),
    ])

    by_title = {e.title: e for e in scraper.scrape()}

    assert by_title['Late Night'].event_date == day.replace(hour=23, minute=30)
    assert by_title['Late Night'].description == 'Sets at 11:30 PM.'
    assert by_title['B-Side Act'].description == 'B-Side at Blue Note Los Angeles. Sets at 8:30 PM.'
    assert by_title['B-Side Act'].venue_name == 'Blue Note Los Angeles'


@pytest.mark.unit
def test_past_show_dropped_and_untimed_show_skipped(mock_geocoding_service):
    today = _future(0)
    scraper = BlueNoteLAScraper()
    _serve(scraper, [
        (today, _show('over', 'Already Over', times=('12:00 AM',))),
        (_future(), _show('tba', 'No Times Yet', times=())),
    ])

    assert scraper.scrape() == []


@pytest.mark.unit
def test_fetches_current_and_next_month_only(mock_geocoding_service):
    scraper = BlueNoteLAScraper()
    fetched = _serve(scraper, [(_future(), _show('x', 'X'))])

    scraper.scrape()

    now = la_now()
    nxt = now.replace(day=1) + timedelta(days=32)
    assert len(fetched) == 2
    assert f'month={now.month}&yr={now.year}' in fetched[0]
    assert f'month={nxt.month}&yr={nxt.year}' in fetched[1]


@pytest.mark.unit
def test_unrecognised_page_and_failed_fetch_return_nothing(mock_geocoding_service):
    scraper = BlueNoteLAScraper()
    scraper.fetch_page = lambda url, retry=3: '<html><body><p>Down for maintenance</p></body></html>'
    assert scraper.scrape() == []

    scraper = BlueNoteLAScraper()
    scraper.fetch_page = lambda url, retry=3: None
    assert scraper.scrape() == []
