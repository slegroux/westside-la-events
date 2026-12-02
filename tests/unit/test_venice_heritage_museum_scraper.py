"""
Unit tests for the Venice Heritage Museum scraper.

Offline: fetch_page is replaced with a trimmed copy of the Squarespace events
page (free-text blocks, year-less dates). Dates are generated relative to
today; the weekday is printed with each date, as the real page does.
"""
from datetime import datetime, timedelta

import pytest

from src.scrapers.venice_heritage_museum import VeniceHeritageMuseumScraper

URL = VeniceHeritageMuseumScraper.EVENTS_URL


def _day(offset, hour=15):
    return (datetime.now() + timedelta(days=offset)).replace(hour=hour, minute=0, second=0, microsecond=0)


def _line(day, times='3:00 pm–5:00 pm'):
    return f'{day:%A}, {day:%B} {day.day}, {times}'


def _block(title, date_line, extra=('Admission is free', 'Description text.')):
    paras = ''.join(f'<p>{p}</p>' for p in (date_line, *extra))
    return f'<div class="sqs-html-content"><h3>{title}</h3>{paras}</div>'


def _page(upcoming, past=''):
    return ('<html><body>'
            '<div class="sqs-html-content"><h2><strong>UPCOMING EVENTS</strong></h2></div>'
            + ''.join(upcoming)
            + '<div class="sqs-html-content"><h3><strong>PAST EVENTS</strong></h3></div>'
            + past + '</body></html>')


def _run(html):
    s = VeniceHeritageMuseumScraper()
    s.fetch_page = lambda url, retry=3: html
    return s.scrape()


@pytest.mark.unit
def test_parses_yearless_event(mock_geocoding_service):
    day = _day(10)
    [e] = _run(_page([_block('Reception for New Exhibitions', _line(day))]))

    assert e.title == 'Reception for New Exhibitions'
    assert e.event_date == day and e.end_date == day.replace(hour=17)
    assert e.is_free and e.price_note == ''
    assert e.description == 'Description text.'
    assert e.url == f'{URL}#{day:%Y-%m-%dT%H:%M}'
    assert (e.latitude, e.longitude) == (33.9898638, -118.473863)
    assert e.region == 'westside'


@pytest.mark.unit
def test_carelessly_cased_title_is_normalised(mock_geocoding_service):
    # The live markup; the site shows it uppercased via CSS.
    [e] = _run(_page([_block('reception for new EXHibitions', _line(_day(10)))]))
    assert e.title == 'Reception For New Exhibitions'


@pytest.mark.unit
def test_date_without_a_year_rolls_into_next_year(mock_geocoding_service):
    """A date earlier in the calendar than today is next year's, when it fits the weekday."""
    # ~ four months ahead is always unambiguous whichever year it lands in.
    day = _day(120)
    [e] = _run(_page([_block('Salon', _line(day))]))

    assert e.event_date.date() == day.date()


@pytest.mark.unit
def test_rejects_wrong_weekday_and_far_future(mock_geocoding_service):
    day = _day(10)
    wrong_weekday = f'{(day + timedelta(days=1)):%A}, {day:%B} {day.day}, 3:00 pm'
    far = _day(330)
    blocks = [
        _block('Typo Weekday', wrong_weekday),
        _block('Too Far Ahead', _line(far)),
        _block('Good One', _line(_day(12))),
    ]

    assert [e.title for e in _run(_page(blocks))] == ['Good One']


@pytest.mark.unit
def test_ignores_info_blocks_and_past_section(mock_geocoding_service):
    info = ('<div class="sqs-html-content"><h3>EVENT INFORMATION</h3>'
            '<p>Beginning in April 2024, the Salons: #19: Friday, February 27, 2026.</p></div>')
    past = _block('Made in Venice', 'November 20, 2026')
    past_dated = _block('Old Talk', _line(_day(20)))

    events = _run(_page([info, _block('Live Event', _line(_day(8)))], past=past + past_dated))

    assert [e.title for e in events] == ['Live Event']


@pytest.mark.unit
def test_time_is_optional_and_paid_events_are_not_free(mock_geocoding_service):
    day = _day(9, hour=0)
    [e] = _run(_page([_block('Evening Walk', f'{day:%A}, {day:%B} {day.day}', extra=('Tickets at the door.',))]))

    assert e.event_date == day and e.end_date is None and not e.is_free


@pytest.mark.unit
def test_empty_or_unrecognised_page_yields_nothing(mock_geocoding_service):
    assert _run('<html><body>nothing</body></html>') == []
    assert _run(_page([])) == []
    s = VeniceHeritageMuseumScraper()
    s.fetch_page = lambda url, retry=3: None
    assert s.scrape() == []
