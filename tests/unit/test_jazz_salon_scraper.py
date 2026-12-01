"""
Unit tests for The Jazz Salon scraper.

Fully offline: fetch_page is monkeypatched to return hand-built WordPress block
markup shaped like jazzsalon.org's lineup (date heading, photo, text blocks,
closing <hr>). Dates are generated relative to today.
"""
from datetime import datetime, timedelta

import pytest

from src.scrapers.jazz_salon import JazzSalonScraper
from src.scrapers.weekly import la_now


def _heading(dt, times='6:30 &#8211; 9:00 PM', weekday=None):
    """'SUNDAY, December 6, 2026 6:30 - 9:00 PM' as typed on the site."""
    day = (weekday or dt.strftime('%A')).upper()
    text = f"{day}, {dt.strftime('%B')} {dt.day}, {dt.year}"
    return f'<h3 class="wp-block-heading">{text} {times}</h3>'.replace(' </h3>', '</h3>')


def _entry(heading, *blocks, image=True):
    fig = '<figure class="wp-block-image"><img src="https://jazzsalon.org/wp-content/uploads/a.jpg"></figure>' if image else ''
    body = ''.join(f'<h3 class="wp-block-heading">{b}</h3>' if not b.startswith('<') else b for b in blocks)
    return f'{heading}{fig}{body}<hr class="wp-block-separator"/>'


def _page(*entries, minimum=True):
    intro = (
        '<h2>Welcome to the Sunday Night Jazz Salon</h2>'
        '<h3>SUNDAY nights at Vitello&#8217;s.</h3>'
        + ("<h3>Vitello&#8217;s charges a $35/person minimum for food/beverage. Enjoy.</h3>" if minimum else '')
    )
    return (
        f'<html><body><main>{intro}<h2>UPCOMING JAZZ SALON LINEUPS AT VITELLO&#8217;S!</h2>'
        + ''.join(entries)
        + '<h3><strong>The Velvet Martini Lounge Menu</strong></h3><figure><img src="m.jpg"></figure>'
        '</main></body></html>'
    )


def _run(html):
    scraper = JazzSalonScraper()
    scraper.fetch_page = lambda url, retry=3: html
    return scraper.scrape()


def _next_sunday(weeks=2):
    d = la_now() + timedelta(days=(6 - la_now().weekday()) % 7 + 7 * weeks)
    return d.replace(hour=0, minute=0, second=0, microsecond=0)


@pytest.mark.unit
def test_parses_entry_with_time_range(mock_geocoding_service):
    sunday = _next_sunday()
    html = _page(_entry(
        _heading(sunday),
        'Living Legend Pianist, Betty Bryant!',
        '<p>Betty will be backed by sax great, Rob Kyle.</p>',
    ))

    events = _run(html)

    assert len(events) == 1
    e = events[0]
    assert e.title == 'Jazz Salon: Living Legend Pianist, Betty Bryant'
    assert e.event_date == sunday.replace(hour=18, minute=30)
    assert e.end_date == sunday.replace(hour=21, minute=0)
    assert e.category == 'Music'
    assert e.region == 'beyond'
    assert e.venue_name == "Vitello's"
    assert e.latitude == JazzSalonScraper.VENUE_LAT
    assert e.price is None and e.price_note == ''
    assert e.url == f'https://jazzsalon.org/#{sunday:%Y-%m-%d}'
    assert e.image_url == 'https://jazzsalon.org/wp-content/uploads/a.jpg'
    assert 'Rob Kyle' in e.description
    assert '$35/person minimum' in e.description


@pytest.mark.unit
def test_time_range_split_into_its_own_block(mock_geocoding_service):
    """Some entries put the time in a second heading under the date."""
    sunday = _next_sunday()
    html = _page(_entry(
        _heading(sunday, times='') + '<h3>6:30 &#8211; 9:00 PM</h3>',
        'Grammy-winning pianist', '<p><strong>John Proulx!</strong></p>',
    ))

    events = _run(html)

    assert len(events) == 1
    assert events[0].event_date.hour == 18 and events[0].end_date.hour == 21
    assert events[0].title == 'Jazz Salon: Grammy-winning pianist - John Proulx'
    assert '6:30' not in events[0].description


@pytest.mark.unit
def test_dark_sunday_and_past_sunday_are_dropped(mock_geocoding_service):
    past = _next_sunday(weeks=-2)
    dark = _next_sunday(weeks=1)
    live = _next_sunday(weeks=2)
    html = _page(
        _entry(_heading(past), 'Someone, long ago!'),
        _entry(_heading(dark), 'Holiday Buyout.  The Jazz Salon will be dark tonight.', image=False),
        _entry(_heading(live), 'Live one!'),
    )

    events = _run(html)

    assert [e.event_date.date() for e in events] == [live.date()]


@pytest.mark.unit
def test_weekday_mismatch_and_missing_time_are_skipped(mock_geocoding_service):
    sunday = _next_sunday()
    html = _page(
        _entry(_heading(sunday, weekday='Saturday'), 'Wrong weekday!'),
        _entry(_heading(_next_sunday(3), times=''), 'No time stated!'),
        _entry(_heading(_next_sunday(4)), 'Good one!'),
    )

    events = _run(html)

    assert [e.title for e in events] == ['Jazz Salon: Good one']


@pytest.mark.unit
def test_entries_do_not_leak_into_menu_or_each_other(mock_geocoding_service):
    first, second = _next_sunday(2), _next_sunday(3)
    html = _page(_entry(_heading(first), 'Act one!'), _entry(_heading(second), 'Act two!'))

    events = _run(html)

    assert [e.title for e in events] == ['Jazz Salon: Act one', 'Jazz Salon: Act two']
    assert 'Velvet Martini Lounge Menu' not in events[1].description
    assert 'Act two' not in events[0].description


@pytest.mark.unit
def test_no_minimum_note_when_page_omits_it(mock_geocoding_service):
    html = _page(_entry(_heading(_next_sunday()), 'Act!'), minimum=False)
    assert '$35' not in _run(html)[0].description


@pytest.mark.unit
@pytest.mark.parametrize('html', [
    '<html><body><h2>Coming soon</h2></body></html>',
    _page(),
    None,
])
def test_empty_or_unrecognised_page_returns_nothing(mock_geocoding_service, html):
    assert _run(html) == []


@pytest.mark.unit
def test_dark_in_a_song_title_is_not_a_closed_night(mock_geocoding_service):
    """Regression: a bare 'dark' match dropped real shows such as 'Dark Eyes'."""
    sunday = _next_sunday()
    html = _page(_entry(
        _heading(sunday),
        'Dark Eyes: A Night of Russian Jazz!',
        '<p>A dark-toned sax meets the standards, including Dark Eyes.</p>',
    ))

    events = _run(html)

    assert [e.title for e in events] == ['Jazz Salon: Dark Eyes: A Night of Russian Jazz']
