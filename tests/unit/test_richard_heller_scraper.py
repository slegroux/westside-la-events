"""
Unit tests for the Richard Heller Gallery scraper (Bergamot Station B5a).

Fully offline: fetch_page is monkeypatched to return hand-built copies of the
Squarespace /exhibitions page (text blocks, no events collection). Dates are
generated relative to today.
"""
from datetime import datetime, timedelta

import pytest

from src.scrapers.bergamot_squarespace import RichardHellerGalleryScraper


def _d(dt):
    return f"{dt.strftime('%B')} {dt.day}"


def _span(start, end):
    """The gallery's range text: year on the end date only."""
    return f"{_d(start)} - {_d(end)}, {end.year}"


def _show(artist, title, span, label=None, link=None, image='https://img.example/a.jpg'):
    label_p = f'<p class="sqsrte-large">{label}</p>' if label else ''
    link_html = (f'<a class="sqs-block-button-element" href="{link}">See more</a>'
                 if link else '')
    return (
        f'<div class="sqs-html-content">{label_p}'
        f'<h3>{artist}<br/><em>{title}</em></h3><p>{span}</p></div>'
        f'{link_html}'
        f'<div class="sqs-block-image"><img data-src="{image}"/></div>'
    )


def _page(*blocks):
    return f'<html><body><main>{"".join(blocks)}</main></body></html>'


def _run(html):
    scraper = RichardHellerGalleryScraper()
    scraper.fetch_page = lambda url, retry=3: html
    return scraper.scrape()


def _day(offset):
    return (datetime.now() + timedelta(days=offset)).replace(
        hour=0, minute=0, second=0, microsecond=0)


@pytest.mark.unit
def test_parses_current_and_upcoming_and_ignores_past(mock_geocoding_service):
    html = _page(
        _show('Joakim Ojanen', 'Last time I met you', _span(_day(-10), _day(20)),
              label='Current Exhibitions', link='/joakim-ojanen-last-time'),
        _show('Shawn Huckins', 'Scattered Sun', _span(_day(40), _day(80)),
              label='Upcoming Exhibitions'),
        '<div class="sqs-html-content"><p>Past Exhibitions</p></div>',
        f'<div class="sqs-html-content"><h3>Von Wolfe "Familiars"</h3>'
        f'<p>{_span(_day(-200), _day(-150))}</p></div>',
        '<a class="sqs-block-button-element" href="/von-wolfe-familiars">See more</a>',
    )

    events = _run(html)

    assert [e.title for e in events] == [
        'Joakim Ojanen: Last time I met you', 'Shawn Huckins: Scattered Sun']
    current, upcoming = events
    assert current.event_date == _day(-10) and current.end_date == _day(20)
    assert current.url == 'https://www.richardhellergallery.com/joakim-ojanen-last-time'
    assert current.image_url == 'https://img.example/a.jpg'
    assert current.venue_name == 'Richard Heller Gallery (Bergamot Station B5a)'
    assert current.category == 'Art'
    assert current.region == 'westside'
    assert abs(current.latitude - 34.0283043) < 1e-6
    # Gallery shows are free, worded as on the shared Bergamot listing.
    assert current.price is None and current.is_free and current.price_note == 'Free admission'
    # An upcoming show has no page yet: fragment URL keeps it unique.
    assert upcoming.url == 'https://www.richardhellergallery.com/exhibitions#shawn-huckins-scattered-sun'
    assert upcoming.event_date == _day(40)


@pytest.mark.unit
def test_closed_current_show_is_dropped(mock_geocoding_service):
    html = _page(
        _show('Old Artist', 'Over', _span(_day(-60), _day(-2)), label='Current Exhibitions'),
        _show('Live Artist', 'Running', _span(_day(-5), _day(0)), label='Current Exhibitions'),
    )
    events = _run(html)
    # A show closing today is still on view.
    assert [e.title for e in events] == ['Live Artist: Running']


@pytest.mark.unit
def test_show_spanning_new_year_rolls_start_back(mock_geocoding_service):
    """The start has no year: Dec start with a Jan end belongs to the year before."""
    html = _page(_show('A', 'B', 'December 5 - January 9, 2099', label='Upcoming Exhibitions'))
    [e] = _run(html)
    assert (e.event_date.year, e.event_date.month) == (2098, 12)
    assert (e.end_date.year, e.end_date.month) == (2099, 1)


@pytest.mark.unit
def test_undated_show_is_skipped_not_invented(mock_geocoding_service):
    html = _page(
        _show('No Dates', 'Soon', 'Coming soon', label='Upcoming Exhibitions'),
        _show('No Year', 'Soon', 'January 9 - February 13', label='Upcoming Exhibitions'),
    )
    assert _run(html) == []


@pytest.mark.unit
def test_empty_or_unrecognised_page(mock_geocoding_service):
    assert _run('') == []
    assert _run('<html><body><p>Under construction</p></body></html>') == []
