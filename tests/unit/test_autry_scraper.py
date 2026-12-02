"""
Unit tests for the Autry scraper.

Offline: fetch_page serves hand-built calendar windows. Only rows that state
their own date and time are events; standing programs are dropped.
"""
from datetime import date, timedelta

import pytest

from src.scrapers.autry import AutryScraper
from tests.unit.museum_helpers import future, long_date


def _article(slug, title, date_text, category='Family Activities'):
    return (
        f'<li><article class="node-type--event"><div class="content">'
        f'<p class="event-category">{category}</p>'
        f'<h3 class="event-title"><a href="/events/x/{slug}">{title}</a></h3>'
        f'<div class="autry-field-date"><p>{date_text}</p></div></div>'
        f'<div class="media"><img src="/sites/{slug}.jpg"></div></article></li>'
    )


def _window(*articles):
    return (
        '<html><body><div class="view-content"><div><h3>Day</h3><ol>'
        + ''.join(articles) + '</ol></div></div></body></html>'
    )


def _run(pages):
    """Serve `pages` in order; returns (events, urls requested)."""
    scraper = AutryScraper()
    requested = []
    served = iter(pages)

    def fetch_page(url, retry=3):
        requested.append(url)
        return next(served, None)

    scraper.fetch_page = fetch_page
    return scraper.scrape(), requested


@pytest.mark.unit
def test_one_off_with_date_and_time(mock_geocoding_service):
    day = future(5)
    html = _window(_article('winter', 'Santa&rsquo;s Winter Wonderland',
                            f"{day:%A}, {long_date(day)}, 11 a.m.–4 p.m.", 'Holidays, Family Activities'))
    (e,), _ = _run([html])
    assert e.title == 'Santa’s Winter Wonderland'
    assert e.event_date == day.replace(hour=11) and e.end_date == day.replace(hour=16)
    assert e.url == f'https://theautry.org/events/x/winter#{day:%Y-%m-%d}'
    assert e.description == 'Holidays, Family Activities'
    assert e.venue_name == 'Autry Museum of the American West'
    assert e.region == 'beyond'


@pytest.mark.unit
def test_standing_programs_ranges_and_members_only_are_dropped(mock_geocoding_service):
    day = future(6)
    stamp = f"{day:%A}, {long_date(day)}, 10–11 a.m."
    html = _window(
        _article('play', 'Family Play Space', 'Tuesdays–Fridays 10 a.m.–1 p.m. Saturdays and Sundays 10 a.m.–4 p.m.'),
        _article('first-wed', 'Free First Wednesdays', 'First Wednesday of each month'),
        _article('toddlers', 'Toddler Tuesdays', 'Every Tuesday, 10:15–11:00 a.m.'),
        _article('run', 'All Eyes on LP', f"{long_date(day)} - {long_date(day + timedelta(days=30))}"),
        _article('school', 'Docent Tours for Schools', 'September 15, 2026 - May 28, 2027Tuesday - Friday'),
        _article('tour', 'Archive Tour', stamp, 'Member Events'),
        _article('talk', 'Public Talk', stamp, 'Live Performances, Member Events'),
        _article('past', 'Old Talk', f"{future(-4):%A}, {long_date(future(-4))}, 10–11 a.m."),
    )
    events, _ = _run([html])
    assert [e.title for e in events] == ['Public Talk']


@pytest.mark.unit
def test_reads_three_two_week_windows_and_no_more(mock_geocoding_service):
    pages = [_window(_article(f'e{i}', f'Event {i}', f"{future(5 + i):%A}, {long_date(future(5 + i))}, 1 p.m."))
             for i in range(5)]
    events, requested = _run(pages)
    today = date.today()
    assert requested == [
        'https://theautry.org/events/calendar',
        f'https://theautry.org/events/calendar/{today + timedelta(days=14):%Y-%m-%d}',
        f'https://theautry.org/events/calendar/{today + timedelta(days=28):%Y-%m-%d}',
    ]
    assert [e.title for e in events] == ['Event 0', 'Event 1', 'Event 2']


@pytest.mark.unit
def test_overlapping_windows_do_not_repeat_an_event(mock_geocoding_service):
    row = _article('dup', 'Repeated', f"{future(9):%A}, {long_date(future(9))}, 1 p.m.")
    events, _ = _run([_window(row), _window(row)])
    assert len(events) == 1


@pytest.mark.unit
def test_failed_or_unrecognised_pages_yield_nothing(mock_geocoding_service):
    assert _run([None, None, None])[0] == []
    assert _run(['<html><body>Access denied</body></html>'] * 3)[0] == []
