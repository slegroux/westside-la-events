"""
Unit tests for the Laband Art Gallery (LMU) scraper.

Fully offline: fetch_page is replaced with trimmed hand-built copies of the
exhibition and events pages. Dates are generated relative to today; the
year-less event dates ("Sat. Sep. 26") are built from real calendar dates so
the inferred year is checked against them, and the inference rule itself is
tested with a fixed "today".
"""
from datetime import date, datetime, timedelta

import pytest

from src.scrapers.laband_gallery import LabandGalleryScraper, parse_clock_range
from src.scrapers.weekly import la_now

BASE = 'https://cfa.lmu.edu/labandgallery'
CURRENT = f'{BASE}/exhibitions/current/'
FUTURE = f'{BASE}/exhibitions/future/'
EVENTS = f'{BASE}/events/'


def _card(title, heading_html, blurb='', href='', img='/media/x.jpg'):
    cta = f'<div class="feature__cta"><a class="button-3d " href="{href}">More Info</a></div>' if href else ''
    return f'''<div class="feature feature--alt">
<div class="feature__media-wrap"><div class="feature__media"><div class="feature__media__image">
<img src="{img}" alt="" /></div></div></div>
<div class="feature__content feature__content--centered">
<div class="feature__title">{title}\n</div>
<div class="feature__preheading">{blurb}</div>
<div class="feature__heading">{heading_html}</div>{cta}</div></div>'''


def _page(cards):
    return f'<html><body><div class="main__content">{cards}</div></body></html>'


def _event_card(title, when, clock='1–3 p.m.', href='https://cal.lmu.edu/event/x'):
    # The site writes "Sat. Sep. 26<br>1–3 p.m.<br>Laband Art Gallery", no year.
    heading = f'<b>{when:%a}. {when:%b}. {when.day}<br>\n{clock}<br>\nLaband Art Gallery</b>'
    if clock is None:
        heading = f'<b>{when:%a}. {when:%b}. {when.day}<br>\nLaband Art Gallery</b>'
    return _card(title, heading, blurb='Free and open.', href=href)


def _run(current='', future='', events=''):
    s = LabandGalleryScraper()
    pages = {CURRENT: current, FUTURE: future, EVENTS: events}
    fetched = []

    def fetch_page(url, retry=3):
        fetched.append(url)
        return pages.get(url)

    s.fetch_page = fetch_page
    return s.scrape(), fetched


def _in(days, hour=0):
    return (la_now() + timedelta(days=days)).replace(hour=hour, minute=0, second=0, microsecond=0)


@pytest.mark.unit
def test_events_get_the_year_and_the_clock_range(mock_geocoding_service):
    when = _in(10)
    events, fetched = _run(events=_page(
        _event_card('Artist-led Tour', when, '2–3 p.m.', 'https://cal.lmu.edu/event/tour ')))
    (e,) = events
    assert fetched == [CURRENT, FUTURE, EVENTS]
    assert e.title == 'Artist-led Tour at Laband Art Gallery'
    assert e.event_date == when.replace(hour=14)
    assert e.end_date == when.replace(hour=15)
    assert e.url == 'https://cal.lmu.edu/event/tour'
    assert e.description == 'Free and open.'
    assert e.category == 'Art' and e.is_free
    assert e.venue_name == 'Laband Art Gallery (LMU)'
    assert (e.latitude, e.longitude) == (LabandGalleryScraper.VENUE_LAT, LabandGalleryScraper.VENUE_LNG)
    assert e.region == 'westside'


@pytest.mark.unit
def test_past_events_are_not_rolled_into_next_year(mock_geocoding_service):
    # A finished event stays on the page for weeks: read as "next Sep 26"
    # it would reappear ten months from now, so it is dropped instead.
    events, _ = _run(events=_page(
        _event_card('Old Tour', _in(-30), href='https://cal.lmu.edu/event/old')
        + _event_card('Next Walkthrough', _in(4), href='https://cal.lmu.edu/event/next')))
    assert [e.title for e in events] == ['Next Walkthrough at Laband Art Gallery']


@pytest.mark.unit
def test_event_without_a_clock_time_or_date_is_skipped(mock_geocoding_service):
    undated = _card('Gallery Talk', '<b>Laband Art Gallery</b>', href='https://cal.lmu.edu/event/u')
    events, _ = _run(events=_page(
        _event_card('No Time', _in(5), clock=None, href='https://cal.lmu.edu/event/n') + undated))
    assert events == []


@pytest.mark.unit
def test_shows_from_current_and_future_pages(mock_geocoding_service):
    cur_start, cur_end = _in(-30), _in(5)
    fut_start, fut_end = _in(40), _in(100)
    cur = _card('Phyllis Green: Of My Own Making',
                f'<b>{cur_start:%b}. {cur_start.day} - {cur_end:%b}. {cur_end.day}, {cur_end.year}</b>',
                blurb='A survey.', href='/labandgallery/exhibitions/green/')
    fut = _card('Jessica Wimbley: Reiterations',
                f'<b> {fut_start:%B} {fut_start.day} - {fut_end:%B} {fut_end.day}, {fut_end.year} <b>',
                href='/labandgallery/exhibitions/wimbley/')
    events, fetched = _run(current=_page(cur), future=_page(fut))
    # Show pages are not fetched: receptions come from the events page.
    assert fetched == [CURRENT, FUTURE, EVENTS]
    current_show, future_show = events
    assert current_show.title == 'Phyllis Green: Of My Own Making'
    assert current_show.event_date.date() == cur_start.date()
    assert current_show.end_date.date() == cur_end.date()
    assert current_show.url == 'https://cfa.lmu.edu/labandgallery/exhibitions/green/'
    assert future_show.event_date.date() == fut_start.date()
    assert future_show.end_date.date() == fut_end.date()


@pytest.mark.unit
def test_finished_show_is_dropped(mock_geocoding_service):
    old = _card('Last Season', f'<b>{_in(-60):%B} {_in(-60).day} - {_in(-10):%B} {_in(-10).day}, {_in(-10).year}</b>',
                href='/labandgallery/exhibitions/old/')
    assert _run(current=_page(old))[0] == []


@pytest.mark.unit
def test_empty_or_unrecognised_pages_return_nothing(mock_geocoding_service):
    assert _run()[0] == []
    assert _run('<html><body>moved</body></html>', '<html></html>', _page(''))[0] == []


@pytest.mark.unit
def test_year_inference_window():
    s = LabandGalleryScraper()
    today = date(2026, 12, 1)
    assert s._infer_date(1, 28, today) == date(2027, 1, 28)
    assert s._infer_date(12, 1, today) == today
    assert s._infer_date(11, 30, today) == date(2026, 11, 30)   # yesterday still counts
    assert s._infer_date(11, 29, today) is None   # next Nov 29 is 12 months away
    assert s._infer_date(9, 26, today) is None    # last September, 10 months ahead
    assert s._infer_date(6, 1, today) == date(2027, 6, 1)       # edge of the 6-month window
    assert s._infer_date(6, 2, today) is None
    assert s._infer_date(2, 29, today) is None    # 2028 is beyond the window; never a bad date


@pytest.mark.unit
def test_clock_ranges():
    assert parse_clock_range(' 1–3 p.m. Laband') == ((13, 0), (15, 0))
    assert parse_clock_range('11 a.m.–1 p.m.') == ((11, 0), (13, 0))
    assert parse_clock_range('11-1 pm') == ((11, 0), (13, 0))   # starts in the morning
    assert parse_clock_range('10:30–11:30 a.m.') == ((10, 30), (11, 30))
    assert parse_clock_range('6 p.m.') == ((18, 0), None)
    assert parse_clock_range('12 p.m.') == ((12, 0), None)
    assert parse_clock_range('Laband Art Gallery') is None
