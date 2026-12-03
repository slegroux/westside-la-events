"""
Unit tests for The Grove scraper (server-rendered WordPress cards).

Offline: fetch_page is replaced with a hand-built page. Dates are relative to
today.
"""
from datetime import date, timedelta

import pytest

from src.scrapers.the_grove import TheGroveScraper, parse_date_line

TODAY = date.today()


def _fmt(d):
    return f'{d:%B} {d.day}'


def _card(title, date_text, time_text='', tags=('Family',), slug='x'):
    time_html = f'<span class="time">{time_text}</span>' if time_text else ''
    tag_html = ''.join(f'<li class="card-row__category">{t}</li>' for t in tags)
    return (
        '<div class="card-row__content"><div class="card-row__content-inner">'
        f'<ul class="card-row__categories">{tag_html}</ul>'
        f'<h3><a class="card-row__link" href="https://thegrovela.com/events/{slug}/">{title}</a></h3>'
        f'<p class="card-row__meta"><span class="date">{date_text}</span>{time_html}</p></div>'
        '<div class="card-row__thumbnail"><a class="card-row__link card-row__link--image">'
        '<div class="card-row__excerpt"><p>A fun thing for everyone…</p></div>'
        "<figure class=\"card-row__image\" style=\"background-image: url('https://img.example/a.png')\"></figure>"
        '</a></div></div>'
    )


def _run(*cards, html=None):
    s = TheGroveScraper()
    s.fetch_page = lambda url, retry=3: html if html is not None else f'<html>{"".join(cards)}</html>'
    return s.scrape()


@pytest.mark.parametrize('text,expected', [
    ('November 13-December 26, 2026', (date(2026, 11, 13), date(2026, 12, 26))),
    ('December 7-31, 2026', (date(2026, 12, 7), date(2026, 12, 31))),
    ('December 5, 2026', (date(2026, 12, 5), None)),
    ('August 24, 2026 - June 16, 2027', (date(2026, 8, 24), date(2027, 6, 16))),
    ('Dec 28, 2026-January 3, 2027', (date(2026, 12, 28), date(2027, 1, 3))),
])
@pytest.mark.unit
def test_parse_date_line_with_a_year(text, expected):
    assert parse_date_line(text, today=date(2026, 12, 2)) == expected


@pytest.mark.unit
def test_parse_date_line_without_a_year_takes_it_from_the_end_date():
    today = date(2026, 12, 2)
    # A run already under way: the start is this year, the end the next Dec 31.
    assert parse_date_line('November 17-December 31', today) == (date(2026, 11, 17), date(2026, 12, 31))
    # A run that crosses New Year.
    assert parse_date_line('December 20-January 4', today) == (date(2026, 12, 20), date(2027, 1, 4))
    assert parse_date_line('no date here', today) is None


@pytest.mark.unit
def test_single_day_with_a_clock_and_a_run():
    day, run_start, run_end = TODAY + timedelta(days=6), TODAY - timedelta(days=3), TODAY + timedelta(days=20)
    events = _run(
        _card('Santa Brunch', f'{_fmt(day)}, {day.year}', 'At 10am', slug='brunch'),
        _card('Winter Wonderland', f'{_fmt(day)}, {day.year}', 'From 2pm-6pm', slug='ww'),
        _card('Nightly Snowfall', f'{_fmt(run_start)}-{_fmt(run_end)}, {run_end.year} at 6PM & 8PM', slug='snow'),
    )
    by_title = {e.title: e for e in events}
    assert (by_title['Santa Brunch'].event_date.hour, by_title['Santa Brunch'].end_date) == (10, None)
    assert (by_title['Winter Wonderland'].event_date.hour, by_title['Winter Wonderland'].end_date.hour) == (14, 18)
    snow = by_title['Nightly Snowfall']
    assert snow.event_date.date() == run_start and snow.event_date.hour == 0
    assert snow.end_date.date() == run_end and snow.end_date.hour == 23
    assert snow.url == 'https://thegrovela.com/events/snow/'
    assert snow.region == 'westside' and snow.category == 'Family'
    assert snow.image_url == 'https://img.example/a.png'
    assert snow.description == 'A fun thing for everyone'


@pytest.mark.unit
def test_retail_notices_member_offers_long_runs_and_past_items_are_dropped():
    soon, later = TODAY + timedelta(days=4), TODAY + timedelta(days=30)
    events = _run(
        _card('Holiday Hours', f'{_fmt(soon)}-{_fmt(later)}, {later.year}', tags=('Holidays',), slug='hours'),
        _card('LACMA x Caruso Signature', f'{_fmt(TODAY)}, {TODAY.year} - June 16, {TODAY.year + 1}',
              tags=('Caruso Signature',), slug='lacma'),
        _card('Standing offer', f'{_fmt(TODAY)}, {TODAY.year} - {_fmt(TODAY)}, {TODAY.year + 1}', slug='offer'),
        _card('Old party', f'{_fmt(TODAY - timedelta(days=9))}, {TODAY.year}', 'At 7pm', slug='old'),
        _card('No date', 'Coming soon', slug='nodate'),
        _card('Real event', f'{_fmt(soon)}, {soon.year}', 'At 5pm', slug='real'),
    )
    assert [e.title for e in events] == ['Real event']


@pytest.mark.unit
def test_empty_and_unrecognised_pages_return_nothing():
    assert _run(html='<html><body>No events</body></html>') == []
    assert _run(html='') == []


@pytest.mark.unit
def test_store_brand_sessions_are_dropped_but_grove_kids_events_stay():
    day = TODAY + timedelta(days=4)
    events = _run(
        _card('Kids Club in Collaboration with Apple TV', f'{_fmt(day)}, {day.year}', 'At 10am', slug='kids-club'),
        _card('Sneaky Sasquatch at Apple', f'{_fmt(day)}, {day.year}', 'At 11am', slug='sasquatch'),
        _card('Santa Brunch for Kids', f'{_fmt(day)}, {day.year}', 'At 9am', slug='santa'),
    )
    assert [e.title for e in events] == ['Santa Brunch for Kids']
